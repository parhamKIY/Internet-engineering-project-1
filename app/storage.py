"""Atomic SQLite persistent storage for incidents and processed request deduplication.

Covers Sections 6.2, 7.6, and 8 of IE_P2.pdf:
  - Both `incidents` and `processed_requests` live in one SQLite database (WAL + synchronous=FULL).
  - Every SUBMIT / UPDATE executes inside one atomic `BEGIN IMMEDIATE` transaction protected
    by an in-process threading lock so concurrent duplicate requests execute at most once.
  - Strict state machine: RECEIVED -> IN_PROGRESS -> RESOLVED (no skips, no rollbacks).
  - Full Section 7.6 matrix:
      1. New valid request -> commit incident + processed_requests atomically.
      2. Same request_id + same payload -> return stored original ACK with duplicate=True.
      3. Same request_id + different payload -> ERROR(REQUEST_ID_CONFLICT).
      4. Concurrent duplicate requests -> serialized, executed once, 2nd returns duplicate=True.
      5. SUBMIT existing incident_id with new request_id -> ERROR(DUPLICATE_INCIDENT_ID).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

from protocol import (
    ALLOWED_TRANSITIONS,
    ProtocolError,
    canonical_payload_hash,
    make_ack,
    utc_now_iso,
)


class IncidentStore:
    def __init__(self, db_path: str, server_host: str):
        self.db_path = db_path
        self.server_host = server_host
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._conn = sqlite3.connect(
            db_path,
            isolation_level=None,  # Explicit BEGIN IMMEDIATE / COMMIT / ROLLBACK
            check_same_thread=False,
            timeout=15.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    # === [IE_P2 Sec 8.1 & 8.2] Persistent Crash-Safe SQLite Schema (WAL + synchronous=FULL) ===
    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=FULL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    incident_id TEXT PRIMARY KEY,
                    origin      TEXT NOT NULL,
                    category    TEXT NOT NULL,
                    priority    TEXT NOT NULL,
                    description TEXT NOT NULL,
                    status      TEXT NOT NULL,
                    note        TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS processed_requests (
                    request_id    TEXT PRIMARY KEY,
                    operation     TEXT NOT NULL,
                    payload_hash  TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at    TEXT NOT NULL
                );
                """
            )
            cur.close()
    # === [/IE_P2 Sec 8.1 & 8.2] ===

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row_to_incident(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "incident_id": row["incident_id"],
            "origin": row["origin"],
            "category": row["category"],
            "priority": row["priority"],
            "description": row["description"],
            "status": row["status"],
            "note": row["note"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # === [IE_P2 Sec 7.6] Duplicate Detection & Request-ID Conflict Guard (Idempotency) ===
    def _check_existing_request(
        self, cur: sqlite3.Cursor, request_id: str, payload_hash: str
    ) -> Optional[Dict[str, Any]]:
        """Check processed_requests inside an active transaction.

        Returns cached ACK dict (with duplicate=True) if identical retry,
        raises ProtocolError(REQUEST_ID_CONFLICT) if same request_id with different payload,
        or returns None if request_id is brand new.
        """
        row = cur.execute(
            "SELECT operation, payload_hash, response_json FROM processed_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            return None
        if row["payload_hash"] != payload_hash:
            raise ProtocolError(
                "REQUEST_ID_CONFLICT",
                f"request_id {request_id!r} was already used for a different request payload",
                request_id,
            )
        cached = json.loads(row["response_json"])
        cached["duplicate"] = True
        cached["server_host"] = self.server_host
        return cached
    # === [/IE_P2 Sec 7.6] ===

    # === [IE_P2 Sec 6.2, 6.4, 7.1, 7.6 & 8.1] Atomic SUBMIT Transaction (incidents + processed_requests) ===
    def submit(self, request_id: str, payload: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        """Submit a new incident atomically. Returns (ack_dict, is_duplicate)."""
        p_hash = canonical_payload_hash("SUBMIT", payload)
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("BEGIN IMMEDIATE;")
            try:
                cached = self._check_existing_request(cur, request_id, p_hash)
                if cached is not None:
                    cur.execute("COMMIT;")
                    return cached, True

                existing_inc = cur.execute(
                    "SELECT incident_id, status FROM incidents WHERE incident_id = ?",
                    (payload["incident_id"],),
                ).fetchone()
                if existing_inc is not None:
                    raise ProtocolError(
                        "DUPLICATE_INCIDENT_ID",
                        f"Incident {payload['incident_id']!r} already exists (status={existing_inc['status']})",
                        request_id,
                    )

                now = utc_now_iso()
                incident = {
                    "incident_id": payload["incident_id"],
                    "origin": payload["origin"],
                    "category": payload["category"],
                    "priority": payload["priority"],
                    "description": payload["description"],
                    "status": "RECEIVED",
                    "note": "",
                    "created_at": now,
                    "updated_at": now,
                }
                ack = make_ack(
                    request_id=request_id,
                    operation="SUBMIT",
                    message=f"Incident {incident['incident_id']} registered with status RECEIVED",
                    data={"incident": incident},
                    server_host=self.server_host,
                    duplicate=False,
                )

                cur.execute(
                    """
                    INSERT INTO incidents
                        (incident_id, origin, category, priority, description, status, note, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        incident["incident_id"],
                        incident["origin"],
                        incident["category"],
                        incident["priority"],
                        incident["description"],
                        incident["status"],
                        incident["note"],
                        incident["created_at"],
                        incident["updated_at"],
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO processed_requests
                        (request_id, operation, payload_hash, response_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        request_id,
                        "SUBMIT",
                        p_hash,
                        json.dumps(ack, ensure_ascii=False, separators=(",", ":")),
                        now,
                    ),
                )
                cur.execute("COMMIT;")
                return ack, False
            except Exception:
                cur.execute("ROLLBACK;")
                raise
            finally:
                cur.close()
    # === [/IE_P2 Sec 6.2, 6.4, 7.1, 7.6 & 8.1] ===

    # === [IE_P2 Sec 6.2, 7.6 & 8.1] Atomic UPDATE State Transition (RECEIVED -> IN_PROGRESS -> RESOLVED) ===
    def update_status(self, request_id: str, payload: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        """Update an incident's status atomically following RECEIVED -> IN_PROGRESS -> RESOLVED."""
        p_hash = canonical_payload_hash("UPDATE", payload)
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("BEGIN IMMEDIATE;")
            try:
                cached = self._check_existing_request(cur, request_id, p_hash)
                if cached is not None:
                    cur.execute("COMMIT;")
                    return cached, True

                row = cur.execute(
                    "SELECT * FROM incidents WHERE incident_id = ?",
                    (payload["incident_id"],),
                ).fetchone()
                if row is None:
                    raise ProtocolError(
                        "NOT_FOUND",
                        f"Incident {payload['incident_id']!r} does not exist",
                        request_id,
                    )

                current_status = row["status"]
                new_status = payload["new_status"]
                expected_next = ALLOWED_TRANSITIONS.get(current_status)
                if expected_next != new_status:
                    raise ProtocolError(
                        "INVALID_TRANSITION",
                        f"Cannot transition incident {payload['incident_id']!r} from {current_status} to {new_status}",
                        request_id,
                    )

                now = utc_now_iso()
                note = payload.get("note") or row["note"]
                cur.execute(
                    "UPDATE incidents SET status = ?, note = ?, updated_at = ? WHERE incident_id = ?",
                    (new_status, note, now, payload["incident_id"]),
                )
                updated_row = cur.execute(
                    "SELECT * FROM incidents WHERE incident_id = ?",
                    (payload["incident_id"],),
                ).fetchone()
                incident = self._row_to_incident(updated_row)

                ack = make_ack(
                    request_id=request_id,
                    operation="UPDATE",
                    message=f"Incident {incident['incident_id']} transitioned {current_status} -> {new_status}",
                    data={
                        "incident": incident,
                        "previous_status": current_status,
                        "new_status": new_status,
                    },
                    server_host=self.server_host,
                    duplicate=False,
                )
                cur.execute(
                    """
                    INSERT INTO processed_requests
                        (request_id, operation, payload_hash, response_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        request_id,
                        "UPDATE",
                        p_hash,
                        json.dumps(ack, ensure_ascii=False, separators=(",", ":")),
                        now,
                    ),
                )
                cur.execute("COMMIT;")
                return ack, False
            except Exception:
                cur.execute("ROLLBACK;")
                raise
            finally:
                cur.close()
    # === [/IE_P2 Sec 6.2, 7.6 & 8.1] ===

    # === [IE_P2 Sec 6.3] Read Operations (GET_STATUS & LIST) ===
    def get_status(self, request_id: str, incident_id: str) -> Dict[str, Any]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                row = cur.execute(
                    "SELECT * FROM incidents WHERE incident_id = ?",
                    (incident_id,),
                ).fetchone()
            finally:
                cur.close()
        if row is None:
            raise ProtocolError("NOT_FOUND", f"Incident {incident_id!r} not found", request_id)
        incident = self._row_to_incident(row)
        return make_ack(
            request_id=request_id,
            operation="GET_STATUS",
            message=f"Incident {incident_id} status is {incident['status']}",
            data={"incident": incident},
            server_host=self.server_host,
            duplicate=False,
        )

    def list_incidents(self, request_id: str, filters: Dict[str, Any]) -> Dict[str, Any]:
        clauses: List[str] = []
        params: List[Any] = []
        if "origin" in filters:
            clauses.append("origin = ?")
            params.append(filters["origin"])
        if "status" in filters:
            clauses.append("status = ?")
            params.append(filters["status"])
        sql = "SELECT * FROM incidents"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at ASC, incident_id ASC"

        with self._lock:
            cur = self._conn.cursor()
            try:
                rows = cur.execute(sql, params).fetchall()
            finally:
                cur.close()
        incidents = [self._row_to_incident(r) for r in rows]
        return make_ack(
            request_id=request_id,
            operation="LIST",
            message=f"Returned {len(incidents)} incident(s)",
            data={"incidents": incidents, "count": len(incidents)},
            server_host=self.server_host,
            duplicate=False,
        )
    # === [/IE_P2 Sec 6.3] ===
