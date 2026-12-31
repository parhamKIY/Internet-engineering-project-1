#!/usr/bin/env python3
"""Command Center Concurrent UDP Emergency Instruction Sender (Sections 9.1-9.6, 10.2, 10.3).

Features:
  - Pure socket.SOCK_DGRAM with non-blocking select() loop managing multiple concurrent alerts.
  - Resolves hospital destinations via DNS (NEVER hardcoded IPs):
      hospital-a.emergency.test, node.hospital-b.emergency.test
  - Per-alert independent timeout, bounded retries, attempt counters, and final state.
  - Strict ACK correlation & validation (Section 9.5):
      * Rejects ACKs with unknown alert_id (INVALID_ACK_UNKNOWN_ALERT)
      * Rejects ACKs from wrong source IP or wrong receiver name (INVALID_ACK_WRONG_ENDPOINT)
      * Ignores duplicate ACKs after confirmation (DUPLICATE_ACK_IGNORED)
      * Correctly attributes delayed/out-of-order ACKs across concurrent in-flight alerts
      * Logs and tracks late valid ACKs arriving after retry exhaustion (LATE_ACK_AFTER_EXHAUSTION)
"""

from __future__ import annotations

import argparse
import json
import os
import select
import socket
import sqlite3
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from udp_protocol import (
    DEFAULT_UDP_PORT,
    MAX_DATAGRAM_SIZE,
    UdpProtocolError,
    decode_datagram,
    encode_datagram,
    make_instruction_msg,
    utc_now_iso,
)


def log_sender_event(log_path: str, event: str, **fields: Any) -> None:
    entry = {"ts": utc_now_iso(), "event": event}
    entry.update(fields)
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    try:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


@dataclass
class AlertTask:
    alert_id: str
    incident_id: str
    destination: str
    priority: str
    instruction: str
    port: int = DEFAULT_UDP_PORT
    timeout: float = 2.0
    max_retries: int = 3
    start_delay: float = 0.0

    # Runtime state
    dest_ip: Optional[str] = None
    status: str = "WAITING_START"  # WAITING_START | IN_FLIGHT | CONFIRMED | UNCONFIRMED | REJECTED_ERROR | DNS_FAILED
    attempts_sent: int = 0
    next_deadline: float = 0.0
    ack_duplicate: bool = False
    late_ack_received: bool = False
    duplicate_acks_ignored: int = 0
    invalid_acks_rejected: int = 0
    error_detail: Optional[str] = None
    ack_payload: Optional[Dict[str, Any]] = None
    events: List[str] = field(default_factory=list)


# === [IE_P2 Sec 17.3 & 17.4] Bonus: Persistent UDP Sender State Store (Restart & Migration Resume) ===
class SenderAlertStore:
    """SQLite persistent state for dispatched UDP alerts (Bonus 17.3 & 17.4).

    Tracks every alert's identity, payload, and confirmation status across sender
    restarts and controlled service migration to Hospital B so UNCONFIRMED alerts
    can be safely resumed with their original alert_id without re-execution on
    the hospital receiver.
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._conn = sqlite3.connect(db_path, isolation_level=None, timeout=15.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=FULL;")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sent_alerts (
                alert_id      TEXT PRIMARY KEY,
                incident_id   TEXT NOT NULL,
                destination   TEXT NOT NULL,
                port          INTEGER NOT NULL,
                priority      TEXT NOT NULL,
                instruction   TEXT NOT NULL,
                status        TEXT NOT NULL,
                attempts_sent INTEGER NOT NULL DEFAULT 0,
                ack_duplicate INTEGER NOT NULL DEFAULT 0,
                last_error    TEXT NOT NULL DEFAULT '',
                created_at    TEXT NOT NULL,
                updated_at    TEXT NOT NULL
            );
            """
        )

    def close(self) -> None:
        self._conn.close()

    def upsert(self, task: AlertTask) -> None:
        now = utc_now_iso()
        self._conn.execute(
            """
            INSERT INTO sent_alerts
                (alert_id, incident_id, destination, port, priority, instruction,
                 status, attempts_sent, ack_duplicate, last_error, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(alert_id) DO UPDATE SET
                status = excluded.status,
                attempts_sent = sent_alerts.attempts_sent + CASE WHEN excluded.attempts_sent > sent_alerts.attempts_sent THEN excluded.attempts_sent - sent_alerts.attempts_sent ELSE 0 END,
                ack_duplicate = excluded.ack_duplicate,
                last_error = excluded.last_error,
                updated_at = excluded.updated_at
            """,
            (
                task.alert_id,
                task.incident_id,
                task.destination.lower(),
                task.port,
                task.priority.upper(),
                task.instruction,
                task.status,
                task.attempts_sent,
                1 if task.ack_duplicate else 0,
                task.error_detail or "",
                now,
                now,
            ),
        )

    def save_final(self, task: AlertTask) -> None:
        now = utc_now_iso()
        self._conn.execute(
            """
            UPDATE sent_alerts
            SET status = ?, attempts_sent = ?, ack_duplicate = ?, last_error = ?, updated_at = ?
            WHERE alert_id = ?
            """,
            (
                task.status,
                task.attempts_sent,
                1 if task.ack_duplicate else 0,
                task.error_detail or "",
                now,
                task.alert_id,
            ),
        )

    def list_alerts(self, only_pending: bool = True, alert_id: Optional[str] = None) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM sent_alerts"
        clauses: List[str] = []
        params: List[Any] = []
        if only_pending:
            clauses.append("status IN ('WAITING_START', 'IN_FLIGHT', 'UNCONFIRMED', 'DNS_FAILED')")
        if alert_id:
            clauses.append("alert_id = ?")
            params.append(alert_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at ASC"
        return [dict(r) for r in self._conn.execute(sql, params).fetchall()]
# === [/IE_P2 Sec 17.3 & 17.4] ===


class ConcurrentUdpSender:
    def __init__(
        self,
        bind_port: int = 0,
        log_path: str = "/lab/app/logs/udp_sender.log",
        post_linger: float = 0.0,
        db_path: Optional[str] = None,
    ):
        self.bind_port = bind_port
        self.log_path = log_path
        self.post_linger = max(0.0, post_linger)
        self.db_path = db_path
        self.sender_host = socket.gethostname()
        self.invalid_unknown_acks: List[Dict[str, Any]] = []

    # === [IE_P2 Sec 5.5] DNS-Only Destination Resolution (no hardcoded hospital IPs) ===
    def _resolve(self, host: str, port: int) -> str:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
        return infos[0][4][0]
    # === [/IE_P2 Sec 5.5] ===

    # === [IE_P2 Sec 9.3, 9.6 & 10.1] Non-Blocking select() Loop for Concurrent Alerts & Bounded Retries ===
    def run_tasks(self, tasks: List[AlertTask]) -> Dict[str, Any]:
        store: Optional[SenderAlertStore] = SenderAlertStore(self.db_path) if self.db_path else None
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", self.bind_port))
        sock.setblocking(False)
        local_port = sock.getsockname()[1]

        if store is not None:
            for t in tasks:
                store.upsert(t)

        log_sender_event(
            self.log_path,
            "UDP_SENDER_BATCH_START",
            sender_host=self.sender_host,
            local_port=local_port,
            alert_count=len(tasks),
            alert_ids=[t.alert_id for t in tasks],
        )

        by_id: Dict[str, AlertTask] = {t.alert_id: t for t in tasks}
        t0 = time.monotonic()

        # Resolve DNS for every alert task upfront (fresh DNS lookup, zero hardcoded IPs)
        for task in tasks:
            task.destination = task.destination.lower()
            try:
                task.dest_ip = self._resolve(task.destination, task.port)
                log_sender_event(
                    self.log_path,
                    "DNS_RESOLVED",
                    alert_id=task.alert_id,
                    destination=task.destination,
                    resolved_ip=task.dest_ip,
                )
                task.next_deadline = t0 + max(0.0, task.start_delay)
            except socket.gaierror as exc:
                task.status = "DNS_FAILED"
                task.error_detail = f"DNS resolution failed for {task.destination}: {exc}"
                task.events.append("DNS_FAILED")
                log_sender_event(
                    self.log_path,
                    "DNS_ERROR",
                    alert_id=task.alert_id,
                    destination=task.destination,
                    detail=str(exc),
                )

        linger_until: Optional[float] = None

        try:
            while True:
                now = time.monotonic()

                # 1) Drive transmissions & timeouts for all active tasks
                any_active = False
                next_wake = now + 0.25

                for task in tasks:
                    if task.status == "WAITING_START":
                        any_active = True
                        if now >= task.next_deadline:
                            self._send_attempt(sock, task, now)
                        next_wake = min(next_wake, task.next_deadline)
                    elif task.status == "IN_FLIGHT":
                        if now >= task.next_deadline:
                            task.events.append(f"TIMEOUT_ATTEMPT_{task.attempts_sent}")
                            log_sender_event(
                                self.log_path,
                                "TIMEOUT",
                                alert_id=task.alert_id,
                                destination=task.destination,
                                attempt=task.attempts_sent,
                                max_retries=task.max_retries,
                            )
                            if task.attempts_sent < task.max_retries:
                                self._send_attempt(sock, task, now)
                                any_active = True
                                next_wake = min(next_wake, task.next_deadline)
                            else:
                                task.status = "UNCONFIRMED"
                                task.error_detail = (
                                    f"No valid ACK after {task.attempts_sent} attempts "
                                    "(delivery to hospital is UNCONFIRMED, not proven failed)"
                                )
                                task.events.append("EXHAUSTED_UNCONFIRMED")
                                log_sender_event(
                                    self.log_path,
                                    "OUTCOME_UNCONFIRMED",
                                    alert_id=task.alert_id,
                                    destination=task.destination,
                                    attempts=task.attempts_sent,
                                )
                        else:
                            any_active = True
                            next_wake = min(next_wake, task.next_deadline)

                if not any_active:
                    if self.post_linger > 0:
                        if linger_until is None:
                            linger_until = now + self.post_linger
                        if now >= linger_until:
                            break
                        next_wake = min(next_wake, linger_until)
                    else:
                        break

                wait_s = max(0.01, min(0.2, next_wake - time.monotonic()))
                readable, _, _ = select.select([sock], [], [], wait_s)
                if readable:
                    while True:
                        try:
                            raw, addr = sock.recvfrom(MAX_DATAGRAM_SIZE)
                        except BlockingIOError:
                            break
                        except OSError:
                            break
                        self._process_incoming(raw, addr, by_id)
        finally:
            sock.close()
            if store is not None:
                for t in tasks:
                    store.save_final(t)
                store.close()

        summary = {
            "sender_host": self.sender_host,
            "local_port": local_port,
            "invalid_unknown_acks": self.invalid_unknown_acks,
            "results": [
                {
                    "alert_id": t.alert_id,
                    "incident_id": t.incident_id,
                    "destination": t.destination,
                    "resolved_ip": t.dest_ip,
                    "priority": t.priority,
                    "status": t.status,
                    "attempts_sent": t.attempts_sent,
                    "ack_duplicate": t.ack_duplicate,
                    "late_ack_received": t.late_ack_received,
                    "duplicate_acks_ignored": t.duplicate_acks_ignored,
                    "invalid_acks_rejected": t.invalid_acks_rejected,
                    "error_detail": t.error_detail,
                    "ack": t.ack_payload,
                    "events": t.events,
                }
                for t in tasks
            ],
        }
        log_sender_event(
            self.log_path,
            "UDP_SENDER_BATCH_DONE",
            summary={t.alert_id: t.status for t in tasks},
            invalid_unknown_count=len(self.invalid_unknown_acks),
        )
        return summary
    # === [/IE_P2 Sec 9.3, 9.6 & 10.1] ===

    # === [IE_P2 Sec 9.1 & 9.3] Single Attempt Transmission Preserving alert_id ===
    def _send_attempt(self, sock: socket.socket, task: AlertTask, now: float) -> None:
        task.attempts_sent += 1
        task.status = "IN_FLIGHT"
        msg = make_instruction_msg(
            alert_id=task.alert_id,
            incident_id=task.incident_id,
            destination=task.destination,
            priority=task.priority,
            instruction=task.instruction,
            sender_host=self.sender_host,
            attempt=task.attempts_sent,
        )
        raw = encode_datagram(msg)
        try:
            sock.sendto(raw, (task.dest_ip, task.port))
            ev = "SEND_ATTEMPT_1" if task.attempts_sent == 1 else f"RETRY_ATTEMPT_{task.attempts_sent}"
            task.events.append(ev)
            log_sender_event(
                self.log_path,
                "INSTRUCTION_SENT" if task.attempts_sent == 1 else "INSTRUCTION_RETRIED",
                alert_id=task.alert_id,
                incident_id=task.incident_id,
                destination=task.destination,
                resolved_ip=task.dest_ip,
                port=task.port,
                attempt=task.attempts_sent,
                max_retries=task.max_retries,
            )
        except OSError as exc:
            task.events.append(f"SEND_ERROR_ATTEMPT_{task.attempts_sent}")
            log_sender_event(
                self.log_path,
                "SEND_ERROR",
                alert_id=task.alert_id,
                attempt=task.attempts_sent,
                detail=str(exc),
            )
        task.next_deadline = now + task.timeout
    # === [/IE_P2 Sec 9.1 & 9.3] ===

    # === [IE_P2 Sec 9.5 & 11.9] 3-Layer ACK Validation (ID, Endpoint/IP, Duplicate & Late ACK) ===
    def _process_incoming(self, raw: bytes, addr: tuple[str, int], by_id: Dict[str, AlertTask]) -> None:
        from_ip, from_port = addr
        peer = f"{from_ip}:{from_port}"
        try:
            msg = decode_datagram(raw)
        except UdpProtocolError as exc:
            self.invalid_unknown_acks.append({"peer": peer, "reason": "INVALID_JSON", "detail": exc.message})
            log_sender_event(self.log_path, "INVALID_ACK_JSON", peer=peer, detail=exc.message)
            return

        mtype = str(msg.get("type") or "").upper()
        aid = msg.get("alert_id")
        if mtype not in ("INSTRUCTION_ACK", "INSTRUCTION_ERROR") or not isinstance(aid, str):
            self.invalid_unknown_acks.append({"peer": peer, "reason": "INVALID_TYPE", "msg": msg})
            log_sender_event(self.log_path, "INVALID_ACK_FORMAT", peer=peer, mtype=mtype, alert_id=aid)
            return

        task = by_id.get(aid)
        if task is None:
            self.invalid_unknown_acks.append({"peer": peer, "reason": "UNKNOWN_ALERT_ID", "alert_id": aid})
            log_sender_event(self.log_path, "INVALID_ACK_UNKNOWN_ALERT", peer=peer, alert_id=aid)
            return

        # Strict endpoint & receiver identity verification (Section 9.5)
        claimed_receiver = str(msg.get("receiver") or "").lower()
        if from_ip != task.dest_ip or claimed_receiver != task.destination:
            task.invalid_acks_rejected += 1
            task.events.append(f"REJECTED_WRONG_ENDPOINT({from_ip}/{claimed_receiver})")
            log_sender_event(
                self.log_path,
                "INVALID_ACK_WRONG_ENDPOINT",
                peer=peer,
                alert_id=aid,
                expected_ip=task.dest_ip,
                actual_ip=from_ip,
                expected_receiver=task.destination,
                actual_receiver=claimed_receiver,
            )
            return

        if mtype == "INSTRUCTION_ERROR":
            if task.status == "IN_FLIGHT":
                task.status = "REJECTED_ERROR"
                task.error_detail = f"{msg.get('error_code')}: {msg.get('message')}"
                task.ack_payload = msg
                task.events.append(f"RECEIVER_ERROR({msg.get('error_code')})")
                log_sender_event(
                    self.log_path,
                    "DEFINITE_RECEIVER_ERROR",
                    peer=peer,
                    alert_id=aid,
                    error_code=msg.get("error_code"),
                    detail=msg.get("message"),
                )
            return

        # Valid INSTRUCTION_ACK from expected endpoint
        if task.status == "CONFIRMED":
            task.duplicate_acks_ignored += 1
            task.events.append("DUPLICATE_ACK_IGNORED")
            log_sender_event(self.log_path, "DUPLICATE_ACK_IGNORED", peer=peer, alert_id=aid)
            return

        if task.status == "UNCONFIRMED":
            # Late ACK arriving AFTER bounded retry window expired (Section 9.5)
            task.late_ack_received = True
            task.ack_payload = msg
            task.events.append("LATE_ACK_AFTER_EXHAUSTION")
            log_sender_event(
                self.log_path,
                "LATE_ACK_AFTER_EXHAUSTION",
                peer=peer,
                alert_id=aid,
                note="Bounded retries already expired (UNCONFIRMED); late valid ACK logged without re-sending",
            )
            return

        if task.status == "IN_FLIGHT":
            task.status = "CONFIRMED"
            task.ack_duplicate = bool(msg.get("duplicate", False))
            task.ack_payload = msg
            task.events.append("ACK_CONFIRMED_DUP" if task.ack_duplicate else "ACK_CONFIRMED")
            log_sender_event(
                self.log_path,
                "ACK_CONFIRMED",
                peer=peer,
                alert_id=aid,
                destination=task.destination,
                attempts=task.attempts_sent,
                duplicate=task.ack_duplicate,
            )
    # === [/IE_P2 Sec 9.5 & 11.9] ===


def print_summary(summary: Dict[str, Any], as_json: bool) -> int:
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"UDP Sender ({summary['sender_host']}:{summary['local_port']}):")
        for r in summary["results"]:
            dup_tag = " [RECEIVER_DEDUP]" if r["ack_duplicate"] else ""
            late_tag = " [LATE_ACK_ARRIVED]" if r["late_ack_received"] else ""
            print(
                f"  [{r['status']}{dup_tag}{late_tag}] alert={r['alert_id']} inc={r['incident_id']} "
                f"dest={r['destination']} ({r['resolved_ip']}) attempts={r['attempts_sent']} "
                f"bad_acks_rejected={r['invalid_acks_rejected']} dup_acks_ignored={r['duplicate_acks_ignored']}"
            )
            if r["error_detail"]:
                print(f"    detail: {r['error_detail']}")
        if summary["invalid_unknown_acks"]:
            print(f"  Unknown/invalid ACKs rejected: {len(summary['invalid_unknown_acks'])}")
    all_ok = all(r["status"] == "CONFIRMED" for r in summary["results"])
    return 0 if all_ok else 3


def main() -> None:
    p = argparse.ArgumentParser(description="Command Center Concurrent UDP Emergency Instruction Sender")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_one = sub.add_parser("send", help="Send one emergency instruction via UDP with bounded retries")
    p_one.add_argument("--dest", required=True, help="Destination DNS name (e.g. hospital-a.emergency.test)")
    p_one.add_argument("--alert-id", default=None)
    p_one.add_argument("--incident-id", required=True)
    p_one.add_argument("--priority", default="CRITICAL", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"])
    p_one.add_argument("--instruction", required=True)
    p_one.add_argument("--port", type=int, default=DEFAULT_UDP_PORT)
    p_one.add_argument("--timeout", type=float, default=2.0)
    p_one.add_argument("--retries", type=int, default=3)
    p_one.add_argument("--bind-port", type=int, default=0)
    p_one.add_argument("--post-linger", type=float, default=0.0)
    p_one.add_argument("--db", default="/lab/app/state/udp_sender.db")
    p_one.add_argument("--log", default="/lab/app/logs/udp_sender.log")
    p_one.add_argument("--json", action="store_true")

    p_batch = sub.add_parser("batch", help="Send multiple concurrent UDP instructions (JSON list)")
    p_batch.add_argument("--alerts-json", required=True, help="JSON list of alert dicts")
    p_batch.add_argument("--port", type=int, default=DEFAULT_UDP_PORT)
    p_batch.add_argument("--timeout", type=float, default=2.0)
    p_batch.add_argument("--retries", type=int, default=3)
    p_batch.add_argument("--bind-port", type=int, default=0)
    p_batch.add_argument("--post-linger", type=float, default=0.0)
    p_batch.add_argument("--db", default="/lab/app/state/udp_sender.db")
    p_batch.add_argument("--log", default="/lab/app/logs/udp_sender.log")
    p_batch.add_argument("--json", action="store_true")

    p_pend = sub.add_parser("pending", help="List persisted UNCONFIRMED/IN_FLIGHT (or --all) alerts from SQLite")
    p_pend.add_argument("--db", default="/lab/app/state/udp_sender.db")
    p_pend.add_argument("--all", action="store_true")
    p_pend.add_argument("--json", action="store_true")

    p_res = sub.add_parser("resume", help="Resume persisted UNCONFIRMED/IN_FLIGHT alerts preserving alert_id (Bonus 17.3/17.4)")
    p_res.add_argument("--alert-id", default=None, help="Resume only a specific alert_id (default: all pending)")
    p_res.add_argument("--timeout", type=float, default=2.0)
    p_res.add_argument("--retries", type=int, default=3)
    p_res.add_argument("--bind-port", type=int, default=0)
    p_res.add_argument("--post-linger", type=float, default=0.0)
    p_res.add_argument("--db", default="/lab/app/state/udp_sender.db")
    p_res.add_argument("--log", default="/lab/app/logs/udp_sender.log")
    p_res.add_argument("--json", action="store_true")

    args = p.parse_args()
    tasks: List[AlertTask] = []

    if args.cmd == "pending":
        store = SenderAlertStore(args.db)
        rows = store.list_alerts(only_pending=not args.all)
        store.close()
        if args.json:
            print(json.dumps({"count": len(rows), "alerts": rows}, ensure_ascii=False, indent=2))
        else:
            if not rows:
                print("No persisted pending UDP alerts.")
            for r in rows:
                print(
                    f"  - {r['alert_id']} | {r['status']:11s} | {r['destination']}:{r['port']} | "
                    f"inc={r['incident_id']} | attempts={r['attempts_sent']} | {r['instruction']}"
                )
        sys.exit(0)

    if args.cmd == "resume":
        store = SenderAlertStore(args.db)
        rows = store.list_alerts(only_pending=True, alert_id=args.alert_id)
        store.close()
        if not rows:
            out = {"sender_host": socket.gethostname(), "local_port": 0, "invalid_unknown_acks": [], "results": []}
            if args.json:
                print(json.dumps(out, ensure_ascii=False, indent=2))
            else:
                print("No UNCONFIRMED/IN_FLIGHT UDP alerts to resume.")
            sys.exit(0)
        for r in rows:
            tasks.append(
                AlertTask(
                    alert_id=r["alert_id"],
                    incident_id=r["incident_id"],
                    destination=r["destination"],
                    priority=r["priority"],
                    instruction=r["instruction"],
                    port=int(r["port"]),
                    timeout=args.timeout,
                    max_retries=args.retries,
                )
            )
    elif args.cmd == "send":
        aid = args.alert_id or f"ALT-{uuid.uuid4().hex[:8]}"
        tasks.append(
            AlertTask(
                alert_id=aid,
                incident_id=args.incident_id,
                destination=args.dest,
                priority=args.priority,
                instruction=args.instruction,
                port=args.port,
                timeout=args.timeout,
                max_retries=args.retries,
            )
        )
    else:
        raw_list = json.loads(args.alerts_json)
        for item in raw_list:
            tasks.append(
                AlertTask(
                    alert_id=item["alert_id"],
                    incident_id=item["incident_id"],
                    destination=item["destination"],
                    priority=item.get("priority", "HIGH"),
                    instruction=item["instruction"],
                    port=int(item.get("port", args.port)),
                    timeout=float(item.get("timeout", args.timeout)),
                    max_retries=int(item.get("retries", args.retries)),
                    start_delay=float(item.get("start_delay", 0.0)),
                )
            )

    sender = ConcurrentUdpSender(
        bind_port=args.bind_port,
        log_path=args.log,
        post_linger=args.post_linger,
        db_path=args.db,
    )
    summary = sender.run_tasks(tasks)
    sys.exit(print_summary(summary, args.json))


if __name__ == "__main__":
    main()
