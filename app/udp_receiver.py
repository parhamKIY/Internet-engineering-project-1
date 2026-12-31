#!/usr/bin/env python3
"""Hospital UDP Emergency Instruction Receiver (Sections 9.1, 9.2, 9.4, 10.2, 10.3).

Features:
  - Pure socket.SOCK_DGRAM listener on port 9200 (independent from TCP!).
  - Deduplication backed by persistent SQLite (/lab/app/state/udp_receiver.db):
      * New valid alert_id -> executes simulated instruction ONCE (exec_count=1), replies INSTRUCTION_ACK.
      * Repeated alert_id with identical payload -> does NOT re-execute (exec_count stays 1),
        resends INSTRUCTION_ACK (duplicate=True).
      * Repeated alert_id with DIFFERENT payload -> rejects with INSTRUCTION_ERROR(ALERT_ID_CONFLICT).
  - Controlled one-shot fault triggers under /lab/app/state/ (Section 10.3):
      * udp_fault_drop_first_inst : ignore first incoming INSTRUCTION (Scenario 7)
      * udp_fault_drop_first_ack  : process instruction once, suppress first ACK (Scenario 8)
      * udp_fault_delay_ack       : delay ACK transmission by N seconds (Scenario 9 / late ACK)
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from udp_protocol import (
    DEFAULT_UDP_PORT,
    MAX_DATAGRAM_SIZE,
    UdpProtocolError,
    decode_datagram,
    encode_datagram,
    instruction_hash,
    make_instruction_ack,
    make_instruction_error,
    utc_now_iso,
    validate_instruction,
)


# === [IE_P2 Sec 10.2] Structured JSON-Lines Logging for UDP Receiver ===
class UdpLogger:
    def __init__(self, log_path: str):
        self.log_path = log_path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)

    def log(self, event: str, **fields: Any) -> None:
        entry = {"ts": utc_now_iso(), "event": event}
        entry.update(fields)
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                fh.flush()
            print(line, flush=True)
# === [/IE_P2 Sec 10.2] ===


# === [IE_P2 Sec 9.4 & 17.3] Persistent SQLite Deduplication & Exactly-Once Execution Store ===
class AlertDedupStore:
    """SQLite-backed deduplication + execution counter store (survives restarts cleanly)."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=FULL;")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS received_alerts (
                    alert_id        TEXT PRIMARY KEY,
                    incident_id     TEXT NOT NULL,
                    destination     TEXT NOT NULL,
                    priority        TEXT NOT NULL,
                    instruction     TEXT NOT NULL,
                    payload_hash    TEXT NOT NULL,
                    execution_count INTEGER NOT NULL DEFAULT 1,
                    duplicate_hits  INTEGER NOT NULL DEFAULT 0,
                    first_seen_at   TEXT NOT NULL,
                    last_seen_at    TEXT NOT NULL
                );
                """
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def record_or_check(self, norm: Dict[str, Any]) -> Tuple[str, int]:
        """Atomically check alert_id.

        Returns (status, execution_count):
          - ("NEW", 1)           -> newly inserted and executed once
          - ("DUPLICATE", 1)     -> exact duplicate; execution_count untouched, duplicate_hits++
          - ("CONFLICT", 1)      -> same alert_id with different content; rejected
        """
        aid = norm["alert_id"]
        phash = instruction_hash(norm)
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("BEGIN IMMEDIATE;")
            try:
                row = cur.execute(
                    "SELECT payload_hash, execution_count FROM received_alerts WHERE alert_id = ?",
                    (aid,),
                ).fetchone()
                if row is None:
                    cur.execute(
                        """
                        INSERT INTO received_alerts
                            (alert_id, incident_id, destination, priority, instruction,
                             payload_hash, execution_count, duplicate_hits, first_seen_at, last_seen_at)
                        VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?)
                        """,
                        (
                            aid,
                            norm["incident_id"],
                            norm["destination"],
                            norm["priority"],
                            norm["instruction"],
                            phash,
                            now,
                            now,
                        ),
                    )
                    cur.execute("COMMIT;")
                    return "NEW", 1

                if row["payload_hash"] != phash:
                    cur.execute("ROLLBACK;")
                    return "CONFLICT", int(row["execution_count"])

                cur.execute(
                    "UPDATE received_alerts SET duplicate_hits = duplicate_hits + 1, last_seen_at = ? WHERE alert_id = ?",
                    (now, aid),
                )
                cur.execute("COMMIT;")
                return "DUPLICATE", int(row["execution_count"])
            except Exception:
                cur.execute("ROLLBACK;")
                raise
            finally:
                cur.close()
# === [/IE_P2 Sec 9.4 & 17.3] ===


# === [IE_P2 Sec 10.3, 11.7, 11.8 & 11.9] Controlled One-Shot UDP Receiver Fault Triggers ===
class UdpFaultHooks:
    def __init__(self, state_dir: str):
        self._lock = threading.Lock()
        self.drop_inst_file = os.path.join(state_dir, "udp_fault_drop_first_inst")
        self.drop_ack_file = os.path.join(state_dir, "udp_fault_drop_first_ack")
        self.delay_ack_file = os.path.join(state_dir, "udp_fault_delay_ack")

    def consume_drop_first_instruction(self) -> bool:
        with self._lock:
            if os.path.isfile(self.drop_inst_file):
                try:
                    os.remove(self.drop_inst_file)
                    return True
                except OSError:
                    return False
            return False

    def consume_drop_first_ack(self) -> bool:
        with self._lock:
            if os.path.isfile(self.drop_ack_file):
                try:
                    os.remove(self.drop_ack_file)
                    return True
                except OSError:
                    return False
            return False

    def consume_delay_ack(self) -> float:
        with self._lock:
            if os.path.isfile(self.delay_ack_file):
                try:
                    with open(self.delay_ack_file, "r", encoding="utf-8") as fh:
                        raw = fh.read().strip()
                    os.remove(self.delay_ack_file)
                    return max(0.0, float(raw or "2.5"))
                except Exception:
                    return 0.0
            return 0.0
# === [/IE_P2 Sec 10.3, 11.7, 11.8 & 11.9] ===


class UdpInstructionReceiver:
    def __init__(
        self,
        bind_host: str,
        port: int,
        receiver_name: str,
        db_path: str,
        log_path: str,
        state_dir: str,
    ):
        self.bind_host = bind_host
        self.port = port
        self.receiver_name = receiver_name.lower()
        self.receiver_host = socket.gethostname()
        self.store = AlertDedupStore(db_path)
        self.logger = UdpLogger(log_path)
        self.faults = UdpFaultHooks(state_dir)
        self._stop_event = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._send_lock = threading.Lock()

    def stop(self) -> None:
        self._stop_event.set()

    def _send_json(self, obj: Dict[str, Any], addr: Tuple[str, int]) -> None:
        raw = encode_datagram(obj)
        with self._send_lock:
            if self._sock is not None:
                self._sock.sendto(raw, addr)

    def _send_delayed_ack(self, ack_obj: Dict[str, Any], addr: Tuple[str, int], delay_s: float) -> None:
        time.sleep(delay_s)
        if self._stop_event.is_set():
            return
        try:
            self._send_json(ack_obj, addr)
            self.logger.log(
                "DELAYED_ACK_SENT",
                alert_id=ack_obj.get("alert_id"),
                receiver=self.receiver_name,
                to=f"{addr[0]}:{addr[1]}",
                delay_seconds=delay_s,
            )
        except OSError as exc:
            self.logger.log("SEND_ERROR", alert_id=ack_obj.get("alert_id"), detail=str(exc))

    # === [IE_P2 Sec 9.1] Independent Pure-Socket UDP Listener (SOCK_DGRAM :9200) ===
    def serve_forever(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.bind_host, self.port))
        sock.settimeout(1.0)
        self._sock = sock

        self.logger.log(
            "UDP_RECEIVER_START",
            receiver=self.receiver_name,
            host=self.receiver_host,
            bind=f"{self.bind_host}:{self.port}",
            db_path=self.store.db_path,
            pid=os.getpid(),
        )

        try:
            while not self._stop_event.is_set():
                try:
                    data, addr = sock.recvfrom(MAX_DATAGRAM_SIZE)
                except socket.timeout:
                    continue
                except OSError:
                    if self._stop_event.is_set():
                        break
                    raise
                self._handle_datagram(data, addr)
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self.store.close()
            self.logger.log("UDP_RECEIVER_STOP", receiver=self.receiver_name, pid=os.getpid())
    # === [/IE_P2 Sec 9.1] ===

    # === [IE_P2 Sec 9.2, 9.4 & 10.3] Datagram Validation, Deduplication, Fault Hooks & ACK Reply ===
    def _handle_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        peer = f"{addr[0]}:{addr[1]}"
        try:
            msg = decode_datagram(data)
            alert_id, norm = validate_instruction(msg)
        except UdpProtocolError as exc:
            self.logger.log(
                "INVALID_DATAGRAM",
                peer=peer,
                alert_id=exc.alert_id,
                error_code=exc.code,
                detail=exc.message,
            )
            err = make_instruction_error(exc.alert_id, self.receiver_name, self.receiver_host, exc.code, exc.message)
            try:
                self._send_json(err, addr)
            except OSError:
                pass
            return

        attempt = msg.get("attempt", 1)
        self.logger.log(
            "INSTRUCTION_RECV",
            peer=peer,
            alert_id=alert_id,
            incident_id=norm["incident_id"],
            destination=norm["destination"],
            priority=norm["priority"],
            attempt=attempt,
        )

        # Verify destination matches this hospital receiver (reject misrouted alerts)
        if norm["destination"] != self.receiver_name:
            detail = f"Instruction destination {norm['destination']!r} does not match receiver {self.receiver_name!r}"
            self.logger.log("WRONG_DESTINATION", peer=peer, alert_id=alert_id, detail=detail)
            err = make_instruction_error(alert_id, self.receiver_name, self.receiver_host, "WRONG_DESTINATION", detail)
            self._send_json(err, addr)
            return

        # Controlled Fault Hook 1 (Section 10.3 / Scenario 7): Ignore first incoming instruction
        if self.faults.consume_drop_first_instruction():
            self.logger.log(
                "FAULT_DROP_FIRST_INSTRUCTION",
                peer=peer,
                alert_id=alert_id,
                attempt=attempt,
                note="Simulated app-level drop of first instruction (not processed, no ACK sent)",
            )
            return

        status, exec_count = self.store.record_or_check(norm)

        if status == "CONFLICT":
            detail = f"alert_id {alert_id!r} already processed with different instruction payload"
            self.logger.log("ALERT_ID_CONFLICT", peer=peer, alert_id=alert_id, detail=detail)
            err = make_instruction_error(alert_id, self.receiver_name, self.receiver_host, "ALERT_ID_CONFLICT", detail)
            self._send_json(err, addr)
            return

        is_dup = status == "DUPLICATE"
        if is_dup:
            self.logger.log(
                "DUPLICATE_INSTRUCTION_DETECTED",
                peer=peer,
                alert_id=alert_id,
                incident_id=norm["incident_id"],
                attempt=attempt,
                execution_count=exec_count,
                note="Already processed; resending INSTRUCTION_ACK without re-executing",
            )
        else:
            self.logger.log(
                "INSTRUCTION_EXECUTED",
                peer=peer,
                alert_id=alert_id,
                incident_id=norm["incident_id"],
                priority=norm["priority"],
                instruction=norm["instruction"],
                attempt=attempt,
                execution_count=exec_count,
            )

        ack = make_instruction_ack(
            alert_id=alert_id,
            incident_id=norm["incident_id"],
            receiver=self.receiver_name,
            receiver_host=self.receiver_host,
            duplicate=is_dup,
        )

        # Controlled Fault Hook 2 (Section 10.3 / Scenario 8): Process once, suppress first ACK
        if not is_dup and self.faults.consume_drop_first_ack():
            self.logger.log(
                "FAULT_DROP_FIRST_ACK",
                peer=peer,
                alert_id=alert_id,
                attempt=attempt,
                execution_count=exec_count,
                note="Instruction processed once, suppressing first INSTRUCTION_ACK",
            )
            return

        # Controlled Fault Hook 3 (Section 10.3 / Scenario 9 & Late ACK): Delay ACK transmission
        delay_s = self.faults.consume_delay_ack()
        if delay_s > 0:
            self.logger.log(
                "FAULT_DELAY_ACK_SCHEDULED",
                peer=peer,
                alert_id=alert_id,
                attempt=attempt,
                delay_seconds=delay_s,
            )
            t = threading.Thread(
                target=self._send_delayed_ack,
                args=(ack, addr, delay_s),
                daemon=True,
            )
            t.start()
            return

        self._send_json(ack, addr)
        self.logger.log(
            "ACK_SENT",
            peer=peer,
            alert_id=alert_id,
            duplicate=is_dup,
            attempt=attempt,
        )
    # === [/IE_P2 Sec 9.2, 9.4 & 10.3] ===


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hospital UDP Emergency Instruction Receiver")
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--port", type=int, default=DEFAULT_UDP_PORT)
    p.add_argument("--receiver-name", required=True, help="Logical DNS name of this hospital receiver")
    p.add_argument("--db", default="/lab/app/state/udp_receiver.db")
    p.add_argument("--log", default="/lab/app/logs/udp_receiver.log")
    p.add_argument("--state-dir", default="/lab/app/state")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    srv = UdpInstructionReceiver(
        bind_host=args.bind,
        port=args.port,
        receiver_name=args.receiver_name,
        db_path=args.db,
        log_path=args.log,
        state_dir=args.state_dir,
    )

    def _on_sig(signum: int, _frame: Any) -> None:
        srv.logger.log("SIGNAL_RECEIVED", signal=signum)
        srv.stop()

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)
    srv.serve_forever()


if __name__ == "__main__":
    main()
