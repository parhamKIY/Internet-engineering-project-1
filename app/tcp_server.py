#!/usr/bin/env python3
"""Multi-client pure-socket TCP Incident Management Server (Sections 6, 7, 8, 10).

Features:
  - Pure socket.SOCK_STREAM listener (no web/REST framework).
  - Concurrent multi-client handling via per-connection worker threads.
  - Independent per-connection FrameBuffer (4-byte length-prefixed UTF-8 JSON).
  - Atomic SQLite WAL persistence for incidents + processed_requests.
  - Controlled fault-injection hooks (drop-before-ack, delay-ack) for live TA demos.
  - Structured JSON-lines logging for every required Section 10.2 event.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import struct
import sys
import threading
import time
from typing import Any, Dict, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from protocol import (
    DEFAULT_TCP_PORT,
    MAX_MESSAGE_SIZE,
    FrameBuffer,
    FramingError,
    ProtocolError,
    encode_frame,
    make_error,
    parse_and_validate_request,
    utc_now_iso,
)
from storage import IncidentStore


# === [IE_P2 Sec 10.2] Structured JSON-Lines Event Logging ===
class StructuredLogger:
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


# === [IE_P2 Sec 10.3 & 11.4] Controlled Fault-Injection Triggers (drop-before-ack & delay-ack) ===
class FaultController:
    """File-based one-shot fault triggers under state_dir for deterministic TA demos."""

    def __init__(self, state_dir: str):
        self.state_dir = state_dir
        self._lock = threading.Lock()
        self.drop_marker = os.path.join(state_dir, "fault_drop_before_ack")
        self.delay_marker = os.path.join(state_dir, "fault_delay_ack")

    def consume_drop_before_ack(self) -> bool:
        with self._lock:
            if os.path.isfile(self.drop_marker):
                try:
                    os.remove(self.drop_marker)
                    return True
                except OSError:
                    return False
            return False

    def consume_delay_ack(self) -> float:
        with self._lock:
            if os.path.isfile(self.delay_marker):
                try:
                    with open(self.delay_marker, "r", encoding="utf-8") as fh:
                        raw = fh.read().strip()
                    os.remove(self.delay_marker)
                    return max(0.0, float(raw or "5.0"))
                except Exception:
                    return 0.0
            return 0.0
# === [/IE_P2 Sec 10.3 & 11.4] ===


class IncidentTcpServer:
    def __init__(
        self,
        bind_host: str,
        port: int,
        db_path: str,
        log_path: str,
        state_dir: str,
        server_name: str,
        client_timeout: float = 120.0,
    ):
        self.bind_host = bind_host
        self.port = port
        self.server_name = server_name
        self.client_timeout = client_timeout
        self.store = IncidentStore(db_path=db_path, server_host=server_name)
        self.logger = StructuredLogger(log_path)
        self.faults = FaultController(state_dir)
        self._stop_event = threading.Event()
        self._listen_sock: Optional[socket.socket] = None
        self._conn_seq = 0
        self._conn_seq_lock = threading.Lock()

    def _next_conn_id(self) -> int:
        with self._conn_seq_lock:
            self._conn_seq += 1
            return self._conn_seq

    def stop(self) -> None:
        self._stop_event.set()

    # === [IE_P2 Sec 6.1 & 7.1] Pure TCP Socket Listener & Multi-Client Concurrent Accept Loop ===
    def serve_forever(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.bind_host, self.port))
        sock.listen(64)
        sock.settimeout(1.0)
        self._listen_sock = sock

        self.logger.log(
            "SERVER_START",
            server=self.server_name,
            bind=f"{self.bind_host}:{self.port}",
            db_path=self.store.db_path,
            max_message_size=MAX_MESSAGE_SIZE,
            pid=os.getpid(),
        )

        try:
            while not self._stop_event.is_set():
                try:
                    conn, addr = sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if self._stop_event.is_set():
                        break
                    raise

                conn_id = self._next_conn_id()
                t = threading.Thread(
                    target=self._handle_client,
                    args=(conn, addr, conn_id),
                    name=f"tcp-conn-{conn_id}",
                    daemon=True,
                )
                t.start()
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self.store.close()
            self.logger.log("SERVER_STOP", server=self.server_name, pid=os.getpid())
    # === [/IE_P2 Sec 6.1 & 7.1] ===

    # === [IE_P2 Sec 7.4, 10.3 & 11.4] Hard TCP RST Simulation (Drop After Commit, Before App ACK) ===
    def _hard_reset_socket(self, conn: socket.socket) -> None:
        """Abort TCP connection immediately with RST (simulates sudden drop before ACK)."""
        try:
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass
    # === [/IE_P2 Sec 7.4, 10.3 & 11.4] ===

    # === [IE_P2 Sec 6.3 & 7.6] Operation Dispatch (SUBMIT / UPDATE / GET_STATUS / LIST) ===
    def _dispatch_request(
        self, raw_body: bytes, conn_id: int, peer: str
    ) -> tuple[Dict[str, Any], bool, bool]:
        """Validate and execute one complete framed request.

        Returns (response_dict, is_mutating_commit, is_duplicate).
        """
        try:
            op, req_id, payload = parse_and_validate_request(raw_body)
        except ProtocolError as exc:
            self.logger.log(
                "PROTOCOL_ERROR",
                conn_id=conn_id,
                peer=peer,
                request_id=exc.request_id,
                error_code=exc.code,
                detail=exc.message,
            )
            return make_error(exc.request_id, exc.code, exc.message, self.server_name), False, False

        self.logger.log(
            "REQ_RECV",
            conn_id=conn_id,
            peer=peer,
            operation=op,
            request_id=req_id,
            incident_id=payload.get("incident_id"),
        )

        try:
            if op == "SUBMIT":
                ack, is_dup = self.store.submit(req_id, payload)
                self.logger.log(
                    "DUPLICATE_DETECTED" if is_dup else "COMMITTED",
                    conn_id=conn_id,
                    peer=peer,
                    operation=op,
                    request_id=req_id,
                    incident_id=payload["incident_id"],
                    duplicate=is_dup,
                )
                return ack, (not is_dup), is_dup

            if op == "UPDATE":
                ack, is_dup = self.store.update_status(req_id, payload)
                self.logger.log(
                    "DUPLICATE_DETECTED" if is_dup else "COMMITTED",
                    conn_id=conn_id,
                    peer=peer,
                    operation=op,
                    request_id=req_id,
                    incident_id=payload["incident_id"],
                    new_status=payload["new_status"],
                    duplicate=is_dup,
                )
                return ack, (not is_dup), is_dup

            if op == "GET_STATUS":
                ack = self.store.get_status(req_id, payload["incident_id"])
                return ack, False, False

            # LIST
            ack = self.store.list_incidents(req_id, payload)
            return ack, False, False

        except ProtocolError as exc:
            self.logger.log(
                "PROTOCOL_ERROR",
                conn_id=conn_id,
                peer=peer,
                operation=op,
                request_id=exc.request_id or req_id,
                incident_id=payload.get("incident_id"),
                error_code=exc.code,
                detail=exc.message,
            )
            return make_error(exc.request_id or req_id, exc.code, exc.message, self.server_name), False, False
        except Exception as exc:
            self.logger.log(
                "INTERNAL_ERROR",
                conn_id=conn_id,
                peer=peer,
                operation=op,
                request_id=req_id,
                detail=str(exc),
            )
            return make_error(req_id, "INTERNAL_ERROR", "Internal server error", self.server_name), False, False
    # === [/IE_P2 Sec 6.3 & 7.6] ===

    # === [IE_P2 Sec 7.1, 7.2, 7.3, 7.4 & 10.1] Per-Client Independent Stream, Framing & App ACK Loop ===
    def _handle_client(self, conn: socket.socket, addr: tuple[str, int], conn_id: int) -> None:
        peer = f"{addr[0]}:{addr[1]}"
        conn.settimeout(self.client_timeout)
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        fbuf = FrameBuffer(max_size=MAX_MESSAGE_SIZE)

        self.logger.log("CONNECT", conn_id=conn_id, peer=peer)
        hard_closed = False

        try:
            while not self._stop_event.is_set():
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    self.logger.log(
                        "SOCKET_TIMEOUT",
                        conn_id=conn_id,
                        peer=peer,
                        pending_bytes=fbuf.pending_len(),
                    )
                    break
                except OSError as exc:
                    self.logger.log("CONN_ERROR", conn_id=conn_id, peer=peer, detail=str(exc))
                    break

                if not chunk:
                    if fbuf.has_pending_bytes():
                        self.logger.log(
                            "INCOMPLETE_FRAME_ON_EOF",
                            conn_id=conn_id,
                            peer=peer,
                            discarded_bytes=fbuf.pending_len(),
                        )
                    break

                fbuf.feed(chunk)
                try:
                    frames = fbuf.extract_frames()
                except FramingError as exc:
                    self.logger.log(
                        "FRAMING_ERROR",
                        conn_id=conn_id,
                        peer=peer,
                        error_code=exc.code,
                        detail=exc.message,
                    )
                    try:
                        err = make_error(None, exc.code, exc.message, self.server_name)
                        conn.sendall(encode_frame(err))
                    except OSError:
                        pass
                    # Framing boundary lost -> controlled close of ONLY this connection
                    break

                for raw_body in frames:
                    resp, newly_committed, is_dup = self._dispatch_request(raw_body, conn_id, peer)

                    # Controlled Fault Hook (Section 10.3 / Scenario 4):
                    # Drop TCP connection AFTER atomic SQLite commit and BEFORE sending App ACK!
                    if newly_committed and self.faults.consume_drop_before_ack():
                        self.logger.log(
                            "FAULT_DROP_BEFORE_ACK",
                            conn_id=conn_id,
                            peer=peer,
                            request_id=resp.get("request_id"),
                            operation=resp.get("operation"),
                            note="Committed to SQLite; closing TCP with RST before sending Application ACK",
                        )
                        self._hard_reset_socket(conn)
                        hard_closed = True
                        break

                    # Optional delay-ack fault hook
                    if newly_committed:
                        delay_s = self.faults.consume_delay_ack()
                        if delay_s > 0:
                            self.logger.log(
                                "FAULT_DELAY_ACK",
                                conn_id=conn_id,
                                peer=peer,
                                request_id=resp.get("request_id"),
                                delay_seconds=delay_s,
                            )
                            time.sleep(delay_s)

                    try:
                        conn.sendall(encode_frame(resp))
                        self.logger.log(
                            "ACK_SENT" if resp.get("type") == "ACK" else "ERROR_SENT",
                            conn_id=conn_id,
                            peer=peer,
                            request_id=resp.get("request_id"),
                            operation=resp.get("operation"),
                            error_code=resp.get("error_code"),
                            duplicate=is_dup,
                        )
                    except OSError as exc:
                        self.logger.log(
                            "SEND_ERROR",
                            conn_id=conn_id,
                            peer=peer,
                            request_id=resp.get("request_id"),
                            detail=str(exc),
                        )
                        hard_closed = True
                        break

                if hard_closed:
                    break
        finally:
            if not hard_closed:
                try:
                    conn.close()
                except OSError:
                    pass
            self.logger.log("DISCONNECT", conn_id=conn_id, peer=peer, hard_reset=hard_closed)
    # === [/IE_P2 Sec 7.1, 7.2, 7.3, 7.4 & 10.1] ===


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="TCP Emergency Incident Management Server")
    p.add_argument("--bind", default="0.0.0.0", help="Bind IP address (default: 0.0.0.0)")
    p.add_argument("--port", type=int, default=DEFAULT_TCP_PORT, help=f"TCP port (default: {DEFAULT_TCP_PORT})")
    p.add_argument("--db", default="/lab/app/state/incidents.db", help="SQLite database file path")
    p.add_argument("--log", default="/lab/app/logs/tcp_server.log", help="Structured server log path")
    p.add_argument("--state-dir", default="/lab/app/state", help="State/fault-trigger directory")
    p.add_argument("--name", default=socket.gethostname(), help="Server identifier reported in ACK/ERROR")
    p.add_argument("--client-timeout", type=float, default=120.0, help="Idle client socket timeout (seconds)")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    srv = IncidentTcpServer(
        bind_host=args.bind,
        port=args.port,
        db_path=args.db,
        log_path=args.log,
        state_dir=args.state_dir,
        server_name=args.name,
        client_timeout=args.client_timeout,
    )

    def _on_signal(signum: int, _frame: Any) -> None:
        srv.logger.log("SIGNAL_RECEIVED", signal=signum)
        srv.stop()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    srv.serve_forever()


if __name__ == "__main__":
    main()
