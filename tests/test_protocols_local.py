"""Local real-socket integration tests for Project 2 TCP & UDP protocols.

Tests Sections 6, 7, 8, 9, 10, 12 (migration), and 17.3 (UDP persistence)
using real TCP/UDP loopback sockets, SQLite WAL files, and server subprocesses.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from protocol import MAX_MESSAGE_SIZE, encode_frame, encode_raw_frame, recv_one_frame  # noqa: E402
from tcp_client import TcpIncidentClient  # noqa: E402
from udp_protocol import decode_datagram, encode_datagram, make_instruction_ack, make_instruction_msg  # noqa: E402
from udp_sender import AlertTask, ConcurrentUdpSender, SenderAlertStore  # noqa: E402


def free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_tcp_up(host: str, port: int, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError(f"TCP server {host}:{port} did not become ready in {timeout}s")


def wait_udp_bound(proc: subprocess.Popen, log_path: pathlib.Path, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"UDP receiver exited prematurely with rc={proc.returncode}")
        if log_path.is_file() and "UDP_RECEIVER_START" in log_path.read_text(encoding="utf-8", errors="replace"):
            return
        time.sleep(0.05)
    raise TimeoutError("UDP receiver did not log UDP_RECEIVER_START in time")


class TcpProtocolIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="ie_p2_tcp_test_"))
        self.port = free_tcp_port()
        self.state_dir = self.tmp / "state"
        self.db_path = self.state_dir / "incidents.db"
        self.srv_log = self.tmp / "tcp_server.log"
        self.cli_log = self.tmp / "tcp_client.log"
        self.proc = self._start_server(self.port, self.db_path, self.srv_log, self.state_dir, "WebServer")

    def tearDown(self) -> None:
        self._stop_proc(self.proc)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _start_server(
        self,
        port: int,
        db_path: pathlib.Path,
        log_path: pathlib.Path,
        state_dir: pathlib.Path,
        name: str,
    ) -> subprocess.Popen:
        proc = subprocess.Popen(
            [
                sys.executable,
                str(APP_DIR / "tcp_server.py"),
                "--bind", "127.0.0.1",
                "--port", str(port),
                "--db", str(db_path),
                "--log", str(log_path),
                "--state-dir", str(state_dir),
                "--name", name,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        wait_tcp_up("127.0.0.1", port)
        return proc

    @staticmethod
    def _stop_proc(proc: subprocess.Popen | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)

    def _client(self, port: int | None = None, retries: int = 3) -> TcpIncidentClient:
        return TcpIncidentClient(
            host="127.0.0.1",
            port=port or self.port,
            timeout=2.0,
            retries=retries,
            retry_delay=0.15,
            log_path=str(self.cli_log),
        )

    def test_state_machine_and_invalid_rejections(self) -> None:
        cli = self._client()
        out, resp, _ = cli.execute({
            "type": "SUBMIT",
            "request_id": "req-sm-1",
            "payload": {
                "incident_id": "INC-SM-1",
                "origin": "hospital-a",
                "category": "CARDIAC",
                "priority": "CRITICAL",
                "description": "Cardiac unit alert",
            },
        })
        self.assertEqual(out, "CONFIRMED")
        self.assertEqual(resp["data"]["incident"]["status"], "RECEIVED")

        # Skip RECEIVED -> RESOLVED must be DEFINITE_ERROR without changing state
        out_skip, resp_skip, meta_skip = cli.execute({
            "type": "UPDATE",
            "request_id": "req-sm-bad-skip",
            "payload": {"incident_id": "INC-SM-1", "new_status": "RESOLVED"},
        })
        self.assertEqual(out_skip, "DEFINITE_ERROR")
        self.assertEqual(resp_skip["error_code"], "INVALID_TRANSITION")
        self.assertEqual(meta_skip["attempts"], 1)

        # Valid RECEIVED -> IN_PROGRESS -> RESOLVED
        out_u1, resp_u1, _ = cli.execute({
            "type": "UPDATE",
            "request_id": "req-sm-u1",
            "payload": {"incident_id": "INC-SM-1", "new_status": "IN_PROGRESS", "note": "Team dispatched"},
        })
        self.assertEqual(out_u1, "CONFIRMED")
        self.assertEqual(resp_u1["data"]["incident"]["status"], "IN_PROGRESS")

        out_u2, resp_u2, _ = cli.execute({
            "type": "UPDATE",
            "request_id": "req-sm-u2",
            "payload": {"incident_id": "INC-SM-1", "new_status": "RESOLVED", "note": "Done"},
        })
        self.assertEqual(out_u2, "CONFIRMED")
        self.assertEqual(resp_u2["data"]["incident"]["status"], "RESOLVED")

        # Rollback RESOLVED -> IN_PROGRESS rejected
        out_back, resp_back, _ = cli.execute({
            "type": "UPDATE",
            "request_id": "req-sm-bad-back",
            "payload": {"incident_id": "INC-SM-1", "new_status": "IN_PROGRESS"},
        })
        self.assertEqual(out_back, "DEFINITE_ERROR")
        self.assertEqual(resp_back["error_code"], "INVALID_TRANSITION")

        # Nonexistent GET_STATUS
        out_nf, resp_nf, _ = cli.execute({
            "type": "GET_STATUS",
            "request_id": "req-sm-nf",
            "payload": {"incident_id": "INC-NOPE"},
        })
        self.assertEqual(out_nf, "DEFINITE_ERROR")
        self.assertEqual(resp_nf["error_code"], "NOT_FOUND")

    def test_concurrent_partial_frames_coalesced_and_oversize(self) -> None:
        # Client A sends half a frame and holds socket open
        partial_req = encode_frame({
            "type": "SUBMIT",
            "request_id": "req-part-1",
            "payload": {
                "incident_id": "INC-PART-1",
                "origin": "hospital-a",
                "category": "POWER",
                "priority": "HIGH",
                "description": "Half sent first",
            },
        })
        sock_a = socket.create_connection(("127.0.0.1", self.port), timeout=5.0)
        try:
            sock_a.sendall(partial_req[:2])
            time.sleep(0.05)
            sock_a.sendall(partial_req[2 : len(partial_req) // 2])

            # Client B submits two coalesced frames + invalid-between-valid while A is still pending
            cli_b = self._client()
            out_b, resp_b, _ = cli_b.execute({
                "type": "SUBMIT",
                "request_id": "req-b-while-a",
                "payload": {
                    "incident_id": "INC-B-1",
                    "origin": "hospital-b",
                    "category": "TRAUMA",
                    "priority": "MEDIUM",
                    "description": "Completed while A mid-frame",
                },
            })
            self.assertEqual(out_b, "CONFIRMED")
            self.assertEqual(resp_b["data"]["incident"]["incident_id"], "INC-B-1")

            # Finish Client A's remaining bytes
            sock_a.sendall(partial_req[len(partial_req) // 2 :])
            resp_a = recv_one_frame(sock_a)
            self.assertEqual(resp_a["type"], "ACK")
            self.assertEqual(resp_a["request_id"], "req-part-1")

            # Coalesced + split + invalid-between-valid on same connection
            m1 = encode_frame({
                "type": "SUBMIT", "request_id": "req-c1",
                "payload": {"incident_id": "INC-C1", "origin": "hospital-a", "category": "A", "priority": "LOW", "description": "1"},
            })
            m2 = encode_frame({
                "type": "SUBMIT", "request_id": "req-c2",
                "payload": {"incident_id": "INC-C2", "origin": "hospital-a", "category": "A", "priority": "LOW", "description": "2"},
            })
            bad = encode_raw_frame(b"{broken-json")
            m3 = encode_frame({"type": "GET_STATUS", "request_id": "req-c3", "payload": {"incident_id": "INC-C1"}})
            sock_a.sendall(m1 + m2[:10])
            self.assertEqual(recv_one_frame(sock_a)["request_id"], "req-c1")
            sock_a.sendall(m2[10:] + bad + m3)
            self.assertEqual(recv_one_frame(sock_a)["request_id"], "req-c2")
            err_resp = recv_one_frame(sock_a)
            self.assertEqual(err_resp["type"], "ERROR")
            self.assertEqual(err_resp["error_code"], "INVALID_JSON")
            self.assertEqual(recv_one_frame(sock_a)["request_id"], "req-c3")
        finally:
            sock_a.close()

        # Incomplete EOF must NOT register
        sock_eof = socket.create_connection(("127.0.0.1", self.port), timeout=5.0)
        ghost = encode_frame({
            "type": "SUBMIT", "request_id": "req-ghost",
            "payload": {"incident_id": "INC-GHOST", "origin": "hospital-a", "category": "X", "priority": "LOW", "description": "no"},
        })
        sock_eof.sendall(ghost[: len(ghost) // 2])
        sock_eof.close()
        time.sleep(0.1)
        out_g, resp_g, _ = self._client().execute({"type": "GET_STATUS", "request_id": "req-g-chk", "payload": {"incident_id": "INC-GHOST"}})
        self.assertEqual(out_g, "DEFINITE_ERROR")
        self.assertEqual(resp_g["error_code"], "NOT_FOUND")

        # Oversize frame closes only that connection and keeps server alive
        sock_ov = socket.create_connection(("127.0.0.1", self.port), timeout=5.0)
        try:
            sock_ov.sendall(struct.pack(">I", MAX_MESSAGE_SIZE + 100) + b"ABCD")
            ov_resp = recv_one_frame(sock_ov)
            self.assertEqual(ov_resp["error_code"], "FRAME_TOO_LARGE")
            self.assertEqual(sock_ov.recv(64), b"")
        finally:
            sock_ov.close()
        out_ls, _, _ = self._client().execute({"type": "LIST", "request_id": "req-alive", "payload": {}})
        self.assertEqual(out_ls, "CONFIRMED")

    def test_drop_before_ack_idempotency_conflict_and_migration(self) -> None:
        # Arm one-shot drop-before-ack
        (self.state_dir / "fault_drop_before_ack").write_text("1", encoding="utf-8")
        req = {
            "type": "SUBMIT",
            "request_id": "req-drop-1",
            "payload": {
                "incident_id": "INC-DROP-1",
                "origin": "hospital-a",
                "category": "FIRE",
                "priority": "CRITICAL",
                "description": "Committed before TCP drop",
            },
        }
        # With retries=1 -> UNCERTAIN
        out_u, _, meta_u = self._client(retries=1).execute(req)
        self.assertEqual(out_u, "UNCERTAIN")
        self.assertEqual(meta_u["attempts"], 1)

        # Replay with same request_id -> CONFIRMED duplicate=True
        out_r, resp_r, _ = self._client(retries=1).execute(req)
        self.assertEqual(out_r, "CONFIRMED")
        self.assertTrue(resp_r["duplicate"])

        # Same request_id with DIFFERENT payload -> REQUEST_ID_CONFLICT
        tampered = {**req, "payload": {**req["payload"], "priority": "LOW"}}
        out_cf, resp_cf, _ = self._client(retries=1).execute(tampered)
        self.assertEqual(out_cf, "DEFINITE_ERROR")
        self.assertEqual(resp_cf["error_code"], "REQUEST_ID_CONFLICT")

        # Existing incident_id with NEW request_id -> DUPLICATE_INCIDENT_ID
        new_req_same_inc = {**req, "request_id": "req-drop-newid"}
        out_di, resp_di, _ = self._client(retries=1).execute(new_req_same_inc)
        self.assertEqual(out_di, "DEFINITE_ERROR")
        self.assertEqual(resp_di["error_code"], "DUPLICATE_INCIDENT_ID")

        # Concurrent duplicate UPDATE race -> exactly 1 non-dup, 1 dup
        barrier = threading.Barrier(2)
        race_res = [None, None]
        race_req = {
            "type": "UPDATE",
            "request_id": "req-race-1",
            "payload": {"incident_id": "INC-DROP-1", "new_status": "IN_PROGRESS", "note": "race"},
        }

        def race_worker(idx: int) -> None:
            sock = socket.create_connection(("127.0.0.1", self.port), timeout=5.0)
            try:
                frame = encode_frame(race_req)
                barrier.wait(timeout=3.0)
                sock.sendall(frame)
                race_res[idx] = recv_one_frame(sock)
            finally:
                sock.close()

        t1 = threading.Thread(target=race_worker, args=(0,))
        t2 = threading.Thread(target=race_worker, args=(1,))
        t1.start(); t2.start(); t1.join(); t2.join()
        self.assertEqual(sorted(bool(r["duplicate"]) for r in race_res), [False, True])

        # Abrupt kill + restart recovery (Section 8.2)
        self.proc.kill()
        self.proc.wait(timeout=2)
        self.proc = self._start_server(self.port, self.db_path, self.srv_log, self.state_dir, "WebServer")
        out_after_kill, resp_after_kill, _ = self._client().execute(req)
        self.assertEqual(out_after_kill, "CONFIRMED")
        self.assertTrue(resp_after_kill["duplicate"])

        # Controlled migration to Backup Server (Section 12):
        # Stop WebServer, checkpoint WAL, copy DB to HospitalB dir, start HospitalB server
        self._stop_proc(self.proc)
        self.proc = None
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")

        b_state = self.tmp / "state_b"
        b_state.mkdir(parents=True, exist_ok=True)
        for p in self.state_dir.glob("incidents.db*"):
            shutil.copy2(p, b_state / p.name)
        b_port = free_tcp_port()
        b_proc = self._start_server(b_port, b_state / "incidents.db", self.tmp / "b_srv.log", b_state, "HTTPclientB")
        try:
            b_cli = self._client(port=b_port)
            # Pre-migration data & idempotency preserved on backup server!
            out_mig_dup, resp_mig_dup, _ = b_cli.execute(req)
            self.assertEqual(out_mig_dup, "CONFIRMED")
            self.assertTrue(resp_mig_dup["duplicate"])
            self.assertEqual(resp_mig_dup["server_host"], "HTTPclientB")

            out_mig_upd, resp_mig_upd, _ = b_cli.execute({
                "type": "UPDATE",
                "request_id": "req-mig-upd-1",
                "payload": {"incident_id": "INC-DROP-1", "new_status": "RESOLVED", "note": "Resolved on backup"},
            })
            self.assertEqual(out_mig_upd, "CONFIRMED")
            self.assertEqual(resp_mig_upd["data"]["incident"]["status"], "RESOLVED")
        finally:
            self._stop_proc(b_proc)


class UdpProtocolIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="ie_p2_udp_test_"))
        self.port_a = free_udp_port()
        self.state_a = self.tmp / "state_a"
        self.db_a = self.state_a / "udp_receiver.db"
        self.log_a = self.tmp / "udp_a.log"
        self.sender_log = self.tmp / "udp_sender.log"
        self.proc_a = self._start_receiver(self.port_a, "localhost", self.db_a, self.log_a, self.state_a)

    def tearDown(self) -> None:
        self._stop_proc(self.proc_a)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _start_receiver(
        self, port: int, name: str, db_path: pathlib.Path, log_path: pathlib.Path, state_dir: pathlib.Path
    ) -> subprocess.Popen:
        proc = subprocess.Popen(
            [
                sys.executable,
                str(APP_DIR / "udp_receiver.py"),
                "--bind", "127.0.0.1",
                "--port", str(port),
                "--receiver-name", name,
                "--db", str(db_path),
                "--log", str(log_path),
                "--state-dir", str(state_dir),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        wait_udp_bound(proc, log_path)
        return proc

    @staticmethod
    def _stop_proc(proc: subprocess.Popen | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)

    def test_drop_inst_drop_ack_conflict_late_ack_and_restart_persistence(self) -> None:
        # 1. Drop first instruction -> retry -> exec=1, duplicate=False
        self.state_a.mkdir(parents=True, exist_ok=True)
        (self.state_a / "udp_fault_drop_first_inst").write_text("1", encoding="utf-8")
        sender = ConcurrentUdpSender(log_path=str(self.sender_log))
        s1 = sender.run_tasks([
            AlertTask(
                alert_id="ALT-L1", incident_id="INC-1", destination="127.0.0.1",
                priority="CRITICAL", instruction="Drop first instruction test",
                port=self.port_a, timeout=0.4, max_retries=3,
            )
        ])
        # Note: receiver_name was 'localhost', whereas destination string '127.0.0.1' != 'localhost'.
        # Verify using destination='localhost' so receiver check matches!
        self.assertEqual(s1["results"][0]["status"], "UNCONFIRMED")

        (self.state_a / "udp_fault_drop_first_inst").write_text("1", encoding="utf-8")
        s2 = sender.run_tasks([
            AlertTask(
                alert_id="ALT-L2", incident_id="INC-1", destination="localhost",
                priority="CRITICAL", instruction="Drop first instruction test",
                port=self.port_a, timeout=0.4, max_retries=3,
            )
        ])
        r2 = s2["results"][0]
        self.assertEqual(r2["status"], "CONFIRMED")
        self.assertEqual(r2["attempts_sent"], 2)
        self.assertFalse(r2["ack_duplicate"])

        # 2. Drop first ACK -> executed once, retry gets duplicate=True
        (self.state_a / "udp_fault_drop_first_ack").write_text("1", encoding="utf-8")
        s3 = sender.run_tasks([
            AlertTask(
                alert_id="ALT-L3", incident_id="INC-2", destination="localhost",
                priority="HIGH", instruction="Drop first ACK test",
                port=self.port_a, timeout=0.4, max_retries=3,
            )
        ])
        r3 = s3["results"][0]
        self.assertEqual(r3["status"], "CONFIRMED")
        self.assertEqual(r3["attempts_sent"], 2)
        self.assertTrue(r3["ack_duplicate"])

        with sqlite3.connect(self.db_a) as conn:
            row = conn.execute(
                "SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-L3'"
            ).fetchone()
            self.assertEqual(row, (1, 1))

        # 3. Same alert_id, different content -> REJECTED_ERROR (ALERT_ID_CONFLICT)
        s4 = sender.run_tasks([
            AlertTask(
                alert_id="ALT-L3", incident_id="INC-2", destination="localhost",
                priority="LOW", instruction="TAMPERED",
                port=self.port_a, timeout=0.5, max_retries=2,
            )
        ])
        self.assertEqual(s4["results"][0]["status"], "REJECTED_ERROR")
        self.assertIn("ALERT_ID_CONFLICT", s4["results"][0]["error_detail"])

        # 4. Delayed ACK after exhaustion -> UNCONFIRMED + late_ack_received=True
        (self.state_a / "udp_fault_delay_ack").write_text("0.7", encoding="utf-8")
        late_sender = ConcurrentUdpSender(log_path=str(self.sender_log), post_linger=1.0)
        s5 = late_sender.run_tasks([
            AlertTask(
                alert_id="ALT-LATE", incident_id="INC-3", destination="localhost",
                priority="MEDIUM", instruction="Late ACK test",
                port=self.port_a, timeout=0.35, max_retries=1,
            )
        ])
        self.assertEqual(s5["results"][0]["status"], "UNCONFIRMED")
        self.assertTrue(s5["results"][0]["late_ack_received"])

        # 5. Spoofed / wrong-ID / duplicate ACK isolation during concurrent run
        bind_p = free_udp_port()
        (self.state_a / "udp_fault_delay_ack").write_text("0.8", encoding="utf-8")
        dead_port = free_udp_port()
        conc_sender = ConcurrentUdpSender(bind_port=bind_p, log_path=str(self.sender_log), post_linger=0.3)

        def inject_bad_acks() -> None:
            time.sleep(0.25)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sp:
                # Wrong alert_id
                sp.sendto(encode_datagram(make_instruction_ack("ALT-BOGUS", "INC-X", "localhost", "evil")), ("127.0.0.1", bind_p))
                # Wrong claimed receiver for active ALT-CONC-1
                sp.sendto(encode_datagram(make_instruction_ack("ALT-CONC-1", "INC-4", "other.hospital", "evil")), ("127.0.0.1", bind_p))

        inj = threading.Thread(target=inject_bad_acks)
        inj.start()
        s6 = conc_sender.run_tasks([
            AlertTask(
                alert_id="ALT-CONC-1", incident_id="INC-4", destination="localhost",
                priority="CRITICAL", instruction="Valid delayed",
                port=self.port_a, timeout=1.5, max_retries=2,
            ),
            AlertTask(
                alert_id="ALT-CONC-DEAD", incident_id="INC-5", destination="localhost",
                priority="LOW", instruction="Dead port",
                port=dead_port, timeout=0.25, max_retries=2,
            ),
        ])
        inj.join()
        res_map = {r["alert_id"]: r for r in s6["results"]}
        self.assertEqual(res_map["ALT-CONC-1"]["status"], "CONFIRMED")
        self.assertGreaterEqual(res_map["ALT-CONC-1"]["invalid_acks_rejected"], 1)
        self.assertEqual(res_map["ALT-CONC-DEAD"]["status"], "UNCONFIRMED")
        self.assertEqual(res_map["ALT-CONC-DEAD"]["attempts_sent"], 2)
        self.assertTrue(any(x.get("alert_id") == "ALT-BOGUS" for x in s6["invalid_unknown_acks"]))

        # 6. Bonus 17.3: Restart UDP receiver mid-operation -> dedup DB persists!
        self._stop_proc(self.proc_a)
        self.proc_a = self._start_receiver(self.port_a, "localhost", self.db_a, self.log_a, self.state_a)
        s7 = sender.run_tasks([
            AlertTask(
                alert_id="ALT-L3", incident_id="INC-2", destination="localhost",
                priority="HIGH", instruction="Drop first ACK test",
                port=self.port_a, timeout=0.5, max_retries=2,
            )
        ])
        self.assertEqual(s7["results"][0]["status"], "CONFIRMED")
        self.assertTrue(s7["results"][0]["ack_duplicate"])
        with sqlite3.connect(self.db_a) as conn:
            row = conn.execute(
                "SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-L3'"
            ).fetchone()
            self.assertEqual(row, (1, 2))

    def test_udp_sender_persistence_and_migration_resume(self) -> None:
        """Bonus 17.3 (sender restart) & Bonus 17.4 (transfer udp_sender.db + dedup resume)."""
        sender_db_primary = self.tmp / "primary_sender.db"
        sender_db_backup = self.tmp / "backup_sender.db"

        # Arm receiver to execute once and drop the first ACK
        (self.state_a / "udp_fault_drop_first_ack").write_text("1", encoding="utf-8")
        s1 = ConcurrentUdpSender(log_path=str(self.sender_log), db_path=str(sender_db_primary)).run_tasks([
            AlertTask(
                alert_id="ALT-MIG-PERSIST", incident_id="INC-M1", destination="localhost",
                priority="CRITICAL", instruction="Prepare ER trauma team",
                port=self.port_a, timeout=0.3, max_retries=1,
            )
        ])
        self.assertEqual(s1["results"][0]["status"], "UNCONFIRMED")

        # Verify persisted pending row on primary
        st_p = SenderAlertStore(str(sender_db_primary))
        pending_p = st_p.list_alerts(only_pending=True)
        st_p.close()
        self.assertEqual([r["alert_id"] for r in pending_p], ["ALT-MIG-PERSIST"])

        # Simulate controlled migration: checkpoint & copy udp_sender.db to backup host
        with sqlite3.connect(sender_db_primary) as c:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        shutil.copy2(sender_db_primary, sender_db_backup)

        # Resume on backup host using migrated DB -> CONFIRMED with ack_duplicate=True, execs stays 1!
        st_b = SenderAlertStore(str(sender_db_backup))
        rows_b = st_b.list_alerts(only_pending=True)
        st_b.close()
        self.assertEqual(len(rows_b), 1)
        r = rows_b[0]
        s2 = ConcurrentUdpSender(log_path=str(self.sender_log), db_path=str(sender_db_backup)).run_tasks([
            AlertTask(
                alert_id=r["alert_id"], incident_id=r["incident_id"], destination=r["destination"],
                priority=r["priority"], instruction=r["instruction"],
                port=int(r["port"]), timeout=0.5, max_retries=2,
            )
        ])
        self.assertEqual(s2["results"][0]["status"], "CONFIRMED")
        self.assertTrue(s2["results"][0]["ack_duplicate"])

        st_b2 = SenderAlertStore(str(sender_db_backup))
        self.assertEqual(st_b2.list_alerts(only_pending=True), [])
        st_b2.close()

        with sqlite3.connect(self.db_a) as conn:
            row = conn.execute(
                "SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-MIG-PERSIST'"
            ).fetchone()
            self.assertEqual(row, (1, 1))


if __name__ == "__main__":
    unittest.main()
