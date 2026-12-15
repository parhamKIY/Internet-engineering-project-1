"""Automated live verification of Project 2 Phase 4 (Sections 11.16, 12, 13.1-13.3, 17.3) on GNS3 VM.

Covers:
  - Scenario 12 (12.1-12.3): Controlled migration WebServer -> HTTPclientB, DNS TTL transition,
    state preservation, new writes, pre-migration request_id replay, UDP from backup host.
  - Scenario 13.2: Migration + stale DNS cache (old IP failure -> TTL expiry -> auto-recovery).
  - Scenario 16 + 13.1: TCP commit without App ACK + R1-R3 link failure -> pre-convergence
    bounded failure -> RIPv2 convergence (R1-R2-R3) -> idempotent retry with same request_id.
  - Scenario 13.3: Concurrent UDP batch (Hospital A + B) + dropped first ACK + R1-R3 failure ->
    Hospital B unaffected, Hospital A bounded UNCONFIRMED -> controlled restart with same
    alert_id after convergence -> deduplicated ACK (exec_count=1).
  - Bonus 17.3: UDP receiver restart persistence (udp_receiver.db).
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import time

from lab_env import resolve_lab_env
from migrate_service import transfer_db

GNS3_VM, PROJECT_ID = resolve_lab_env()
ROOT = pathlib.Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "logs" / "phase4_migration_combined.log"
CAP_DIR = ROOT / "captures"

C_WEB = f"GNS3.WebServer.{PROJECT_ID}"
C_H1 = f"GNS3.HTTPclient.{PROJECT_ID}"
C_H2 = f"GNS3.HTTPclientB.{PROJECT_ID}"
C_R1 = f"GNS3.R1.{PROJECT_ID}"
C_R2 = f"GNS3.R2.{PROJECT_ID}"
C_R3 = f"GNS3.R3.{PROJECT_ID}"

LOG_LINES: list[str] = []


def emit(line: str = "") -> None:
    print(line, flush=True)
    LOG_LINES.append(line)


def ssh_cmd(cmd: str, check: bool = False, timeout: float = 35.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ssh", "-n", "-o", "BatchMode=yes", GNS3_VM, cmd],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=check,
    )


def dexec(container: str, sh_cmd: str, check: bool = False, timeout: float = 35.0) -> subprocess.CompletedProcess:
    return ssh_cmd(f"docker exec {container} sh -c {json.dumps(sh_cmd)}", check=check, timeout=timeout)


def dexec_json(container: str, sh_cmd: str) -> tuple[int, dict]:
    res = dexec(container, sh_cmd)
    out = res.stdout.strip()
    try:
        data = json.loads(out)
    except Exception as exc:
        raise AssertionError(
            f"Expected JSON from `{sh_cmd}` on {container}, rc={res.returncode}: {out!r} / err={res.stderr!r}"
        ) from exc
    return res.returncode, data


def start_tcpdump(container: str, remote_pcap: str, filter_expr: str) -> subprocess.Popen:
    dexec(container, f"rm -f {remote_pcap}")
    return subprocess.Popen(
        [
            "ssh", "-n", "-o", "BatchMode=yes", GNS3_VM,
            f"docker exec {container} tcpdump -Z root -i eth0 -U -w {remote_pcap} {filter_expr}",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_and_pull_pcap(container: str, proc: subprocess.Popen, remote_pcap: str, local_pcap: pathlib.Path) -> None:
    dexec(container, "pkill -INT tcpdump 2>/dev/null || true")
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    CAP_DIR.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["ssh", "-n", "-o", "BatchMode=yes", GNS3_VM, f"docker exec {container} cat {remote_pcap}"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=20,
        check=True,
    )
    local_pcap.write_bytes(res.stdout)
    summary = dexec(container, f"tcpdump -nn -r {remote_pcap} 2>/dev/null | head -n 25").stdout.strip()
    emit(f"  Saved capture -> {local_pcap} ({local_pcap.stat().st_size} bytes)")
    for ln in summary.splitlines()[:12]:
        emit(f"    {ln}")


def set_r1_r3_link(up: bool) -> None:
    state = "up" if up else "down"
    dexec(C_R1, f"ip link set eth0 {state}", check=True)
    dexec(C_R3, f"ip link set eth0 {state}", check=True)


def wait_route_via(router: str, dst_ip: str, expected_substring: str, timeout: float = 120.0) -> str:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        last = dexec(router, f"ip route get {dst_ip}").stdout.strip()
        if expected_substring in last:
            return last
        time.sleep(2.0)
    raise TimeoutError(f"Route on {router} to {dst_ip} did not include {expected_substring!r} in {timeout}s; last={last!r}")


def main() -> None:
    emit("===================================================================")
    emit("PHASE 4 — MIGRATION, RIPv2 FAILOVER & COMBINED SCENARIOS VERIFICATION")
    emit("===================================================================")

    try:
        # Clean baseline: links up, primary DNS + primary TCP on WebServer, UDP up on hospitals
        set_r1_r3_link(True)
        dexec(C_WEB, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh switch-to-primary >/dev/null 2>&1 || true")
        dexec(C_H2, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh stop >/dev/null 2>&1 || true")
        dexec(C_H1, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh flush >/dev/null 2>&1 || true")
        dexec(C_WEB, "/lab/app/tcp-ctl.sh reset-db && /lab/app/tcp-ctl.sh start")
        dexec(C_H1, "/lab/app/udp-ctl.sh reset-db && /lab/app/udp-ctl.sh start")
        dexec(C_H2, "/lab/app/udp-ctl.sh reset-db && /lab/app/udp-ctl.sh start")
        wait_route_via(C_R1, "10.40.0.58", "via 10.40.0.70", timeout=60.0)

        # ---------------------------------------------------------------------
        # PART A: SCENARIO 12 + COMBINED SCENARIO 13.2 (Migration + Stale DNS)
        # ---------------------------------------------------------------------
        emit("\n[SCENARIO 12 & 13.2] Controlled Service Migration + Stale DNS Cache")
        cap_mig = start_tcpdump(C_H1, "/tmp/s12_migration.pcap", "port 53 or tcp port 9100 or udp port 9200")
        time.sleep(0.8)

        # Register baseline incidents + advance INC-MIG-1 to IN_PROGRESS
        rc_m1, dm1 = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-1 --origin hospital-a '
            '--category POWER_OUTAGE --priority HIGH --description "Pre-migration power issue" '
            '--request-id req-mig-1 --json',
        )
        rc_m2, _ = dexec_json(
            C_H2,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-2 --origin hospital-b '
            '--category SUPPLY --priority MEDIUM --description "Pre-migration supply shortage" '
            '--request-id req-mig-2 --json',
        )
        rc_mu, _ = dexec_json(
            C_WEB,
            'python3 /lab/app/tcp_admin.py update --incident-id INC-MIG-1 --status IN_PROGRESS '
            '--note "Assigned before migration" --request-id req-mig-upd-1 --json',
        )
        assert rc_m1 == 0 and rc_m2 == 0 and rc_mu == 0
        emit(f"  Registered INC-MIG-1 (IN_PROGRESS) and INC-MIG-2 (RECEIVED) on {dm1['response']['server_host']}")

        # Scenario 13.2 setup: commit INC-MIG-LOST-ACK on WebServer without sending App ACK
        dexec(C_WEB, "/lab/app/tcp-ctl.sh arm-drop-before-ack")
        rc_lost, d_lost = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-LOST-ACK --origin hospital-a '
            '--category CARDIAC --priority CRITICAL --description "Committed pre-migration without App ACK" '
            '--request-id req-mig-lost --retries 1 --json',
        )
        assert rc_lost == 3 and d_lost["outcome"] == "UNCERTAIN"
        emit("  Scenario 13.2 setup: INC-MIG-LOST-ACK committed on WebServer, TCP RST before App ACK -> client UNCERTAIN")

        # Refresh Resolver cache RIGHT BEFORE migration so full 30s CNAME TTL is active during stale-cache test
        dexec(C_H1, "/lab/dns/dns-ctl.sh flush >/dev/null")
        warm_pre = dexec(C_H1, "dig +short @10.40.0.4 dispatch.emergency.test").stdout.strip().replace("\n", " -> ")
        emit(f"  Pre-migration Resolver answer (fresh 30s TTL): {warm_pre}")
        assert "10.40.0.58" in warm_pre

        # Execute controlled migration: stop WebServer -> checkpoint & transfer DB -> start HTTPclientB -> switch DNS
        dexec(C_WEB, "/lab/app/tcp-ctl.sh stop")
        transfer_db(C_WEB, C_H2)
        dexec(C_H2, "/lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh status")
        dexec(C_WEB, "/lab/dns/dns-ctl.sh switch-to-backup")

        # While old CNAME (30s TTL) is STILL cached in Resolver:
        auth_now = dexec(C_H1, "dig +short @10.40.0.58 dispatch.emergency.test +norecurse").stdout.strip().replace("\n", " -> ")
        child_auth = dexec(C_H1, "dig +short @10.40.0.36 backup.hospital-b.emergency.test +norecurse").stdout.strip().replace("\n", " -> ")
        resv_stale = dexec(C_H1, "dig +short @10.40.0.4 dispatch.emergency.test").stdout.strip().replace("\n", " -> ")
        emit(f"  Immediately after DNS switch:")
        emit(f"    Parent Auth (@10.40.0.58) : {auth_now}")
        emit(f"    Child Auth  (@10.40.0.36) : {child_auth}")
        emit(f"    Resolver stale (@10.40.0.4): {resv_stale}")
        assert "backup.hospital-b.emergency.test." in auth_now
        assert "10.40.0.36" in child_auth and "10.40.0.58" in resv_stale

        rc_stale, d_stale = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-LOST-ACK --origin hospital-a '
            '--category CARDIAC --priority CRITICAL --description "Committed pre-migration without App ACK" '
            '--request-id req-mig-lost --retries 1 --json',
        )
        assert rc_stale == 3 and d_stale["meta"]["resolved_ip"] == "10.40.0.58"
        emit(f"  Client retry during stale cache -> resolved 10.40.0.58 -> {d_stale['outcome']} ({d_stale['meta']['last_error']})")

        # Wait for 30s CNAME TTL to expire naturally
        emit("  Waiting 32s for 30s dispatch.emergency.test CNAME TTL to expire...")
        time.sleep(32)
        resv_fresh = dexec(C_H1, "dig +short @10.40.0.4 dispatch.emergency.test").stdout.strip().replace("\n", " -> ")
        emit(f"    Resolver after TTL expiry (@10.40.0.4): {resv_fresh}")
        assert "10.40.0.36" in resv_fresh

        # Retry SAME req-mig-lost with SAME --host dispatch.emergency.test -> hits HTTPclientB & returns duplicate=True!
        rc_rec, d_rec = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-LOST-ACK --origin hospital-a '
            '--category CARDIAC --priority CRITICAL --description "Committed pre-migration without App ACK" '
            '--request-id req-mig-lost --retries 2 --json',
        )
        assert rc_rec == 0 and d_rec["response"]["duplicate"] is True and d_rec["response"]["server_host"] == "HTTPclientB"
        emit(
            f"  Post-TTL retry of req-mig-lost -> ip={d_rec['meta']['resolved_ip']} "
            f"server={d_rec['response']['server_host']} duplicate={d_rec['response']['duplicate']}"
        )

        # Section 12.3 checks on backup server
        rc_ls, d_ls = dexec_json(C_H1, "python3 /lab/app/tcp_client.py list --json")
        ids = {inc["incident_id"]: inc["status"] for inc in d_ls["response"]["data"]["incidents"]}
        assert ids.get("INC-MIG-1") == "IN_PROGRESS" and ids.get("INC-MIG-2") == "RECEIVED" and ids.get("INC-MIG-LOST-ACK") == "RECEIVED"

        rc_new, d_new = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-NEW --origin hospital-a '
            '--category TRAUMA --priority HIGH --description "Post-migration new report" '
            '--request-id req-mig-new --json',
        )
        rc_upd, d_upd = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_admin.py update --incident-id INC-MIG-1 --status RESOLVED '
            '--note "Resolved on backup" --request-id req-mig-upd-2 --json',
        )
        rc_old_rep, d_old_rep = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-MIG-1 --origin hospital-a '
            '--category POWER_OUTAGE --priority HIGH --description "Pre-migration power issue" '
            '--request-id req-mig-1 --json',
        )
        assert rc_new == 0 and d_new["response"]["server_host"] == "HTTPclientB"
        assert rc_upd == 0 and d_upd["response"]["data"]["incident"]["status"] == "RESOLVED"
        assert rc_old_rep == 0 and d_old_rep["response"]["duplicate"] is True

        # New UDP instruction from backup location (HTTPclientB) -> hospital-a.emergency.test
        rc_udp_mig, d_udp_mig = dexec_json(
            C_H2,
            'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
            '--alert-id ALT-MIG-1 --incident-id INC-MIG-NEW --priority CRITICAL '
            '--instruction "Issued from backup Command Center at Hospital B" --json',
        )
        assert rc_udp_mig == 0 and d_udp_mig["results"][0]["status"] == "CONFIRMED"
        emit("  Section 12.3 checks PASSED (pre-migration data, new submit, status update, old req replay, UDP from backup).")

        time.sleep(0.4)
        stop_and_pull_pcap(C_H1, cap_mig, "/tmp/s12_migration.pcap", CAP_DIR / "scenario12_13_2_migration.pcap")

        # Restore primary Command Center on WebServer before RIPv2 failover tests
        dexec(C_H2, "/lab/app/tcp-ctl.sh stop")
        dexec(C_WEB, "/lab/app/tcp-ctl.sh start")
        dexec(C_WEB, "/lab/dns/dns-ctl.sh switch-to-primary")
        dexec(C_H1, "/lab/dns/dns-ctl.sh flush >/dev/null")
        # Ensure Resolver caches 10.40.0.58 cleanly
        assert "10.40.0.58" in dexec(C_H1, "dig +short @10.40.0.4 dispatch.emergency.test").stdout

        # ---------------------------------------------------------------------
        # PART B: SCENARIO 16 + COMBINED SCENARIO 13.1 (TCP + R1-R3 Link Down)
        # ---------------------------------------------------------------------
        emit("\n[SCENARIO 16 & 13.1] TCP Commit Without ACK + R1-R3 Link Failure + RIPv2 Convergence")
        cap_rip = start_tcpdump(C_R2, "/tmp/s16_rip_failover.pcap", "tcp port 9100 or udp port 9200 or udp port 520")
        time.sleep(0.8)

        base_route = dexec(C_R1, "ip route get 10.40.0.58").stdout.strip()
        emit(f"  Baseline R1 route to Command Center: {base_route}")

        dexec(C_WEB, "/lab/app/tcp-ctl.sh arm-drop-before-ack")
        rc_131, d_131 = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-S13-1 --origin hospital-a '
            '--category FIRE --priority CRITICAL --description "Scenario 13.1 link failure test" '
            '--request-id req-s13-1 --retries 1 --json',
        )
        assert rc_131 == 3 and d_131["outcome"] == "UNCERTAIN"

        # Disable direct R1-R3 link
        set_r1_r3_link(False)
        emit("  Disabled direct R1-R3 link (R1:eth0 & R3:eth0 DOWN).")

        # Pre-convergence retry attempt -> must NOT falsely succeed and must respect bounded timeout
        rc_pre, d_pre = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-S13-1 --origin hospital-a '
            '--category FIRE --priority CRITICAL --description "Scenario 13.1 link failure test" '
            '--request-id req-s13-1 --retries 1 --timeout 1.5 --json',
        )
        assert rc_pre == 3 and d_pre["outcome"] == "UNCERTAIN"
        emit(f"  Pre-convergence attempt -> {d_pre['outcome']} ({d_pre['meta']['last_error']})")

        # Wait for RIPv2 convergence via R1 -> R2 -> R3
        alt_r1 = wait_route_via(C_R1, "10.40.0.58", "via 10.40.0.66", timeout=120.0)
        alt_r3 = wait_route_via(C_R3, "10.40.0.4", "via 10.40.0.73", timeout=120.0)
        emit(f"  RIPv2 converged! R1->CC: {alt_r1} | R3->HospA: {alt_r3}")

        # Retry SAME request_id via alternate path (no IP change!) -> CONFIRMED duplicate=True
        rc_post, d_post = dexec_json(
            C_H1,
            'python3 /lab/app/tcp_client.py submit --incident-id INC-S13-1 --origin hospital-a '
            '--category FIRE --priority CRITICAL --description "Scenario 13.1 link failure test" '
            '--request-id req-s13-1 --retries 2 --json',
        )
        assert rc_post == 0 and d_post["response"]["duplicate"] is True
        emit(f"  Post-convergence retry (via R1-R2-R3) -> CONFIRMED duplicate={d_post['response']['duplicate']}")

        # Restore R1-R3 and confirm direct path returns
        set_r1_r3_link(True)
        restored_r1 = wait_route_via(C_R1, "10.40.0.58", "via 10.40.0.70", timeout=90.0)
        wait_route_via(C_R3, "10.40.0.4", "via 10.40.0.69", timeout=90.0)
        emit(f"  Restored R1-R3 link -> direct path preferred again: {restored_r1}")

        # ---------------------------------------------------------------------
        # PART C: COMBINED SCENARIO 13.3 (UDP Drop First ACK + R1-R3 Link Failure)
        # ---------------------------------------------------------------------
        emit("\n[SCENARIO 13.3] Concurrent UDP + Dropped First ACK + R1-R3 Link Failure")
        dexec(C_H1, "/lab/app/udp-ctl.sh arm-drop-first-ack")
        batch_133 = [
            {
                "alert_id": "ALT-S13-3A",
                "incident_id": "INC-S13-1",
                "destination": "hospital-a.emergency.test",
                "priority": "CRITICAL",
                "instruction": "UDP alert to Hospital A across link failure",
                "timeout": 2.5,
                "retries": 2,
            },
            {
                "alert_id": "ALT-S13-3B",
                "incident_id": "INC-MIG-2",
                "destination": "node.hospital-b.emergency.test",
                "priority": "HIGH",
                "instruction": "UDP alert to Hospital B unaffected by R1-R3 failure",
                "timeout": 2.5,
                "retries": 2,
            },
        ]
        p_133 = subprocess.Popen(
            [
                "ssh", "-n", "-o", "BatchMode=yes", GNS3_VM,
                f"docker exec {C_WEB} python3 /lab/app/udp_sender.py batch --json --alerts-json {json.dumps(json.dumps(batch_133))}",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        # Wait until Hospital A has processed attempt 1 (dropped ACK) before cutting R1-R3
        for _ in range(20):
            seen = dexec(
                C_H1,
                "sqlite3 /lab/app/state/udp_receiver.db \"SELECT execution_count FROM received_alerts WHERE alert_id='ALT-S13-3A';\"",
            ).stdout.strip()
            if seen == "1":
                break
            time.sleep(0.25)
        set_r1_r3_link(False)
        emit("  Confirmed ALT-S13-3A executed once (ACK dropped); disabled R1-R3 while awaiting retry ACK...")

        out_133, err_133 = p_133.communicate(timeout=20)
        d_133 = json.loads(out_133)
        r133 = {r["alert_id"]: r for r in d_133["results"]}
        assert r133["ALT-S13-3B"]["status"] == "CONFIRMED" and r133["ALT-S13-3B"]["attempts_sent"] == 1
        assert r133["ALT-S13-3A"]["status"] == "UNCONFIRMED" and r133["ALT-S13-3A"]["attempts_sent"] == 2
        emit(f"  Batch result: ALT-S13-3B={r133['ALT-S13-3B']['status']} (1 attempt), ALT-S13-3A={r133['ALT-S13-3A']['status']} (bounded 2 attempts)")

        # Wait for RIPv2 convergence, then controlled restart with SAME alert_id ALT-S13-3A
        wait_route_via(C_R1, "10.40.0.58", "via 10.40.0.66", timeout=120.0)
        wait_route_via(C_R3, "10.40.0.4", "via 10.40.0.73", timeout=120.0)
        rc_re133, d_re133 = dexec_json(
            C_WEB,
            'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
            '--alert-id ALT-S13-3A --incident-id INC-S13-1 --priority CRITICAL '
            '--instruction "UDP alert to Hospital A across link failure" --json',
        )
        r_re = d_re133["results"][0]
        assert rc_re133 == 0 and r_re["status"] == "CONFIRMED" and r_re["ack_duplicate"] is True
        exec_row = dexec(
            C_H1,
            "sqlite3 /lab/app/state/udp_receiver.db \"SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-S13-3A';\"",
        ).stdout.strip()
        assert exec_row.startswith("1|")
        emit(f"  Controlled restart of ALT-S13-3A via R1-R2-R3 -> CONFIRMED duplicate=True (DB exec|dups={exec_row})")

        set_r1_r3_link(True)
        wait_route_via(C_R1, "10.40.0.58", "via 10.40.0.70", timeout=90.0)

        time.sleep(0.4)
        stop_and_pull_pcap(C_R2, cap_rip, "/tmp/s16_rip_failover.pcap", CAP_DIR / "scenario16_13_1_13_3_rip_failover.pcap")

        # ---------------------------------------------------------------------
        # PART D: BONUS 17.3 CHECK (UDP Receiver Persistence Across Restart)
        # ---------------------------------------------------------------------
        emit("\n[BONUS 17.3] UDP Receiver Restart Persistence (udp_receiver.db)")
        dexec(C_H1, "/lab/app/udp-ctl.sh restart")
        rc_b173, d_b173 = dexec_json(
            C_WEB,
            'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
            '--alert-id ALT-S13-3A --incident-id INC-S13-1 --priority CRITICAL '
            '--instruction "UDP alert to Hospital A across link failure" --json',
        )
        assert rc_b173 == 0 and d_b173["results"][0]["ack_duplicate"] is True
        emit("  After UDP Receiver restart -> replay ALT-S13-3A returned duplicate=True without re-execution!")

        emit("\nALL PHASE 4 SCENARIOS (12, 13.1, 13.2, 13.3, 16 + BONUS 17.3) PASSED!")
    finally:
        # Always restore clean baseline
        try:
            set_r1_r3_link(True)
        except Exception:
            pass
        try:
            dexec(C_WEB, "/lab/dns/dns-ctl.sh switch-to-primary >/dev/null 2>&1 || true")
            dexec(C_H2, "/lab/app/tcp-ctl.sh stop >/dev/null 2>&1 || true")
            dexec(C_WEB, "/lab/app/tcp-ctl.sh start >/dev/null 2>&1 || true")
            dexec(C_H1, "/lab/dns/dns-ctl.sh flush >/dev/null 2>&1 || true")
        except Exception:
            pass

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")
    print(f"\nSaved full log -> {LOG_PATH}")


if __name__ == "__main__":
    main()
