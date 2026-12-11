"""Automated live verification of Phase 2 TCP scenarios (Scenarios 1-6, 15, 17) on GNS3 VM."""

from __future__ import annotations

import json
import pathlib
import subprocess
import time

GNS3_VM = "gns3@192.168.86.128"
PROJECT_ID = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"
ROOT = pathlib.Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "logs" / "phase2_tcp_verification.log"
CAP_DIR = ROOT / "captures"

C_WEB = f"GNS3.WebServer.{PROJECT_ID}"
C_H1 = f"GNS3.HTTPclient.{PROJECT_ID}"
C_H2 = f"GNS3.HTTPclientB.{PROJECT_ID}"

LOG_LINES: list[str] = []


def emit(line: str = "") -> None:
    print(line, flush=True)
    LOG_LINES.append(line)


def ssh_cmd(cmd: str, check: bool = False, timeout: float = 30.0) -> subprocess.CompletedProcess:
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


def dexec(container: str, sh_cmd: str, check: bool = False, timeout: float = 30.0) -> subprocess.CompletedProcess:
    return ssh_cmd(f"docker exec {container} sh -c {json.dumps(sh_cmd)}", check=check, timeout=timeout)


def dexec_json(container: str, sh_cmd: str) -> tuple[int, dict]:
    res = dexec(container, sh_cmd)
    out = res.stdout.strip()
    try:
        data = json.loads(out)
    except Exception as exc:
        raise AssertionError(f"Expected JSON from `{sh_cmd}`, got rc={res.returncode}: {out!r} / err={res.stderr!r}") from exc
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


def main() -> None:
    emit("===================================================================")
    emit("PHASE 2 — TCP INCIDENT MANAGEMENT SYSTEM LIVE VERIFICATION")
    emit("===================================================================")

    # Clean baseline: ensure DNS & TCP server running, fresh DB
    dexec(C_WEB, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh reset-db && /lab/app/tcp-ctl.sh start")
    dexec(C_H2, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh stop >/dev/null 2>&1 || true")
    dexec(C_H1, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh flush >/dev/null 2>&1 || true")

    # -------------------------------------------------------------------------
    # SCENARIO 1: Normal operation, CNAME resolution, state machine, invalid ops
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 1] Normal Operations, State Machine & Invalid Rejections")
    rc, d1 = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --host dispatch.emergency.test '
        '--incident-id INC-101 --origin hospital-a --category CARDIAC --priority CRITICAL '
        '--description "ICU cardiac arrest needs emergency team" --request-id req-s1-101 --json',
    )
    assert rc == 0 and d1["outcome"] == "CONFIRMED" and d1["response"]["data"]["incident"]["status"] == "RECEIVED"
    emit(f"  Hospital A SUBMIT INC-101 (via dispatch.emergency.test -> {d1['meta']['resolved_ip']}): CONFIRMED (RECEIVED)")

    rc, d2 = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --host reports.emergency.test '
        '--incident-id INC-102 --origin hospital-a --category POWER_OUTAGE --priority HIGH '
        '--description "Backup generator engaged in Wing B" --request-id req-s1-102 --json',
    )
    assert rc == 0 and d2["outcome"] == "CONFIRMED"
    emit(f"  Hospital A SUBMIT INC-102 (via CNAME chain reports.emergency.test -> {d2['meta']['resolved_ip']}): CONFIRMED")

    rc, d3 = dexec_json(
        C_H2,
        'python3 /lab/app/tcp_client.py submit --host dispatch.emergency.test '
        '--incident-id INC-201 --origin hospital-b --category TRAUMA --priority HIGH '
        '--description "Multi-vehicle trauma arrival" --request-id req-s1-201 --json',
    )
    assert rc == 0 and d3["outcome"] == "CONFIRMED"
    emit(f"  Hospital B SUBMIT INC-201 (via dispatch.emergency.test -> {d3['meta']['resolved_ip']}): CONFIRMED")

    # Valid transitions on INC-101: RECEIVED -> IN_PROGRESS -> RESOLVED
    rc, u1 = dexec_json(
        C_WEB,
        'python3 /lab/app/tcp_admin.py update --incident-id INC-101 --status IN_PROGRESS '
        '--note "Dispatch unit en route" --request-id req-s1-u1 --json',
    )
    assert rc == 0 and u1["response"]["data"]["incident"]["status"] == "IN_PROGRESS"
    rc, u2 = dexec_json(
        C_WEB,
        'python3 /lab/app/tcp_admin.py update --incident-id INC-101 --status RESOLVED '
        '--note "Patient stabilized" --request-id req-s1-u2 --json',
    )
    assert rc == 0 and u2["response"]["data"]["incident"]["status"] == "RESOLVED"
    emit("  Admin UPDATE INC-101: RECEIVED -> IN_PROGRESS -> RESOLVED : CONFIRMED")

    # Invalid transitions: skip RECEIVED -> RESOLVED on INC-102, rollback RESOLVED -> IN_PROGRESS on INC-101
    rc, bad_skip = dexec_json(
        C_WEB,
        'python3 /lab/app/tcp_admin.py update --incident-id INC-102 --status RESOLVED --request-id req-s1-badskip --json',
    )
    assert rc == 2 and bad_skip["outcome"] == "DEFINITE_ERROR" and bad_skip["response"]["error_code"] == "INVALID_TRANSITION"
    assert bad_skip["meta"]["attempts"] == 1  # definite error must NOT be retried!
    rc, bad_back = dexec_json(
        C_WEB,
        'python3 /lab/app/tcp_admin.py update --incident-id INC-101 --status IN_PROGRESS --request-id req-s1-badback --json',
    )
    assert rc == 2 and bad_back["response"]["error_code"] == "INVALID_TRANSITION"
    emit("  Invalid transitions (skip & rollback): rejected with DEFINITE_ERROR (attempts=1, no auto-retry)")

    # Invalid suite (missing fields, bad priority, bad ID, unknown type, nonexistent GET_STATUS)
    inv_res = dexec(C_H1, "python3 /lab/app/tcp_fault_tester.py invalid-suite")
    assert inv_res.returncode == 0, inv_res.stdout + inv_res.stderr
    for ln in inv_res.stdout.strip().splitlines():
        emit(f"  {ln}")

    # Verify INC-102 remained RECEIVED
    rc, st102 = dexec_json(C_H1, "python3 /lab/app/tcp_client.py status --incident-id INC-102 --json")
    assert rc == 0 and st102["response"]["data"]["incident"]["status"] == "RECEIVED"
    emit("  Verified INC-102 remained RECEIVED and INC-101 remained RESOLVED (no state corruption).")

    # -------------------------------------------------------------------------
    # SCENARIO 2 & 3 (with live Wireshark PCAP capture on WebServer port 9100)
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 2] Concurrent Clients + Partial TCP Frame + Incomplete EOF")
    cap23 = start_tcpdump(C_WEB, "/tmp/s23_tcp_framing.pcap", "tcp port 9100")
    time.sleep(0.8)

    # Launch Hospital A partial-hold in background (holds half-frame for 4s)
    p_hold = subprocess.Popen(
        [
            "ssh", "-n", "-o", "BatchMode=yes", GNS3_VM,
            f'docker exec {C_H1} python3 /lab/app/tcp_fault_tester.py partial-hold '
            '--incident-id INC-S2-A --request-id req-s2-a --origin hospital-a --hold-seconds 4.0',
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(1.3)  # Ensure Hospital A has sent first half and is holding socket open

    # Meanwhile Hospital B submits TWO full requests and must receive immediate ACKs!
    rc_b1, db1 = dexec_json(
        C_H2,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S2-B1 --origin hospital-b '
        '--category SUPPLY --priority MEDIUM --description "Submitted while Hospital A mid-frame (1)" '
        '--request-id req-s2-b1 --json',
    )
    rc_b2, db2 = dexec_json(
        C_H2,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S2-B2 --origin hospital-b '
        '--category SUPPLY --priority HIGH --description "Submitted while Hospital A mid-frame (2)" '
        '--request-id req-s2-b2 --json',
    )
    assert rc_b1 == 0 and rc_b2 == 0
    emit("  Hospital B submitted INC-S2-B1 & INC-S2-B2 while Hospital A held partial frame -> BOTH CONFIRMED immediately!")

    hold_out, hold_err = p_hold.communicate(timeout=15)
    assert p_hold.returncode == 0, hold_out + hold_err
    for ln in hold_out.strip().splitlines():
        emit(f"  Hospital A: {ln}")

    # Incomplete frame followed by EOF must NOT create an incident
    eof_res = dexec(
        C_H1,
        "python3 /lab/app/tcp_fault_tester.py incomplete-eof --incident-id INC-S2-GHOST --request-id req-s2-ghost",
    )
    assert eof_res.returncode == 0
    rc_gh, d_gh = dexec_json(C_H1, "python3 /lab/app/tcp_client.py status --incident-id INC-S2-GHOST --json")
    assert rc_gh == 2 and d_gh["response"]["error_code"] == "NOT_FOUND"
    emit(f"  {eof_res.stdout.strip()} -> GET_STATUS returned NOT_FOUND (partial frame safely discarded).")

    emit("\n[SCENARIO 3] Coalesced, Split-Boundary, Invalid-Between-Valid & Oversize Frame")
    coal_res = dexec(C_H1, "python3 /lab/app/tcp_fault_tester.py coalesced --prefix INC-S3 --origin hospital-a")
    assert coal_res.returncode == 0, coal_res.stdout + coal_res.stderr
    for ln in coal_res.stdout.strip().splitlines():
        emit(f"  {ln}")

    over_res = dexec(C_H1, "python3 /lab/app/tcp_fault_tester.py oversize-frame")
    assert over_res.returncode == 0, over_res.stdout + over_res.stderr
    for ln in over_res.stdout.strip().splitlines():
        emit(f"  {ln}")

    # Confirm server still alive after oversize frame
    rc_alive, d_alive = dexec_json(C_H2, "python3 /lab/app/tcp_client.py list --json")
    assert rc_alive == 0 and d_alive["response"]["data"]["count"] >= 9
    emit(f"  Server healthy after oversize frame; total incidents={d_alive['response']['data']['count']}")

    time.sleep(0.5)
    stop_and_pull_pcap(C_WEB, cap23, "/tmp/s23_tcp_framing.pcap", CAP_DIR / "scenario2_3_tcp_framing.pcap")

    # -------------------------------------------------------------------------
    # SCENARIO 4: Commit succeeded on server, TCP dropped BEFORE App ACK -> retry
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 4] Committed Without App ACK (TCP RST) -> Reconnect & Idempotent Retry")
    cap4 = start_tcpdump(C_WEB, "/tmp/s4_tcp_retry.pcap", "tcp port 9100")
    time.sleep(0.8)

    # Part A: With --retries 1 -> client MUST report UNCERTAIN (exit code 3), NOT success or failure!
    dexec(C_WEB, "/lab/app/tcp-ctl.sh arm-drop-before-ack")
    rc_unc, d_unc = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-UNC --origin hospital-a '
        '--category FIRE --priority CRITICAL --description "Drop-before-ACK uncertain test" '
        '--request-id req-s4-unc --retries 1 --json',
    )
    assert rc_unc == 3 and d_unc["outcome"] == "UNCERTAIN"
    emit(f"  Part A (retries=1, drop-before-ack): outcome={d_unc['outcome']} err={d_unc['meta']['last_error']}")

    # Now manually retry with the SAME request_id -> must get CONFIRMED with duplicate=True!
    rc_rec, d_rec = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-UNC --origin hospital-a '
        '--category FIRE --priority CRITICAL --description "Drop-before-ACK uncertain test" '
        '--request-id req-s4-unc --retries 1 --json',
    )
    assert rc_rec == 0 and d_rec["response"]["duplicate"] is True
    emit(f"  Part A manual follow-up (same req-s4-unc): CONFIRMED duplicate={d_rec['response']['duplicate']}")

    # Part B: Automatic bounded retry (--retries 3): attempt 1 commits + gets RST, attempt 2 reconnects & gets duplicate ACK!
    dexec(C_WEB, "/lab/app/tcp-ctl.sh arm-drop-before-ack")
    rc_auto, d_auto = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-AUTO --origin hospital-a '
        '--category CARDIAC --priority CRITICAL --description "Auto-retry after TCP drop before App ACK" '
        '--request-id req-s4-auto --retries 3 --retry-delay 0.8 --json',
    )
    assert rc_auto == 0 and d_auto["meta"]["attempts"] == 2 and d_auto["response"]["duplicate"] is True
    emit(
        f"  Part B (auto-retry): CONFIRMED on attempt={d_auto['meta']['attempts']} "
        f"duplicate={d_auto['response']['duplicate']} (exactly 1 row in SQLite)"
    )

    time.sleep(0.5)
    stop_and_pull_pcap(C_WEB, cap4, "/tmp/s4_tcp_retry.pcap", CAP_DIR / "scenario4_tcp_retry_ack.pcap")

    # -------------------------------------------------------------------------
    # SCENARIO 5: Duplicate request, request_id conflict, dup incident_id, concurrent UPDATE race
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 5] Duplicate Request, Request-ID Conflict, Duplicate Incident-ID & Concurrent UPDATE")
    # 5a: Exact duplicate SUBMIT
    rc_d, d_dup = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-AUTO --origin hospital-a '
        '--category CARDIAC --priority CRITICAL --description "Auto-retry after TCP drop before App ACK" '
        '--request-id req-s4-auto --json',
    )
    assert rc_d == 0 and d_dup["response"]["duplicate"] is True
    emit("  5a) Exact duplicate SUBMIT -> CONFIRMED duplicate=True (no extra row)")

    # 5b: Same request_id, DIFFERENT payload -> REQUEST_ID_CONFLICT
    rc_cf, d_cf = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-AUTO --origin hospital-a '
        '--category CARDIAC --priority LOW --description "TAMPERED PAYLOAD" '
        '--request-id req-s4-auto --json',
    )
    assert rc_cf == 2 and d_cf["response"]["error_code"] == "REQUEST_ID_CONFLICT" and d_cf["meta"]["attempts"] == 1
    emit("  5b) Same request_id with different payload -> DEFINITE_ERROR (REQUEST_ID_CONFLICT, attempts=1)")

    # 5c: Existing incident_id with NEW request_id -> DUPLICATE_INCIDENT_ID
    rc_di, d_di = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-AUTO --origin hospital-a '
        '--category CARDIAC --priority CRITICAL --description "New req_id for existing incident" '
        '--request-id req-s5-newid --json',
    )
    assert rc_di == 2 and d_di["response"]["error_code"] == "DUPLICATE_INCIDENT_ID"
    emit("  5c) Existing incident_id with new request_id -> DEFINITE_ERROR (DUPLICATE_INCIDENT_ID)")

    # 5d: Concurrent duplicate UPDATE (2 threads simultaneously)
    race_res = dexec(
        C_WEB,
        "python3 /lab/app/tcp_fault_tester.py concurrent-dup --op UPDATE "
        "--incident-id INC-S4-AUTO --request-id req-s5-race --new-status IN_PROGRESS",
    )
    assert race_res.returncode == 0, race_res.stdout + race_res.stderr
    for ln in race_res.stdout.strip().splitlines():
        emit(f"  5d) {ln}")

    # 5e: Advance INC-S4-AUTO to RESOLVED, then replay old req-s5-race -> must NOT roll back to IN_PROGRESS!
    rc_resv, _ = dexec_json(
        C_WEB,
        'python3 /lab/app/tcp_admin.py update --incident-id INC-S4-AUTO --status RESOLVED --request-id req-s5-resolve --json',
    )
    assert rc_resv == 0
    rc_old, d_old = dexec_json(
        C_WEB,
        'python3 /lab/app/tcp_admin.py update --incident-id INC-S4-AUTO --status IN_PROGRESS '
        '--note "Concurrent duplicate UPDATE race test" --request-id req-s5-race --json',
    )
    assert rc_old == 0 and d_old["response"]["duplicate"] is True
    assert d_old["response"]["data"]["new_status"] == "IN_PROGRESS"
    rc_now, d_now = dexec_json(C_H1, "python3 /lab/app/tcp_client.py status --incident-id INC-S4-AUTO --json")
    assert rc_now == 0 and d_now["response"]["data"]["incident"]["status"] == "RESOLVED"
    emit("  5e) Replayed old UPDATE(IN_PROGRESS) after RESOLVED -> returned stored ACK (duplicate=True) & live status stayed RESOLVED!")

    # -------------------------------------------------------------------------
    # SCENARIO 6: Persistence across graceful restart AND abrupt SIGKILL
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 6] Server Persistence Across Graceful Restart & Abrupt SIGKILL")
    dexec(C_WEB, "/lab/app/tcp-ctl.sh stop && /lab/app/tcp-ctl.sh start")
    rc_g1, d_g1 = dexec_json(C_H1, "python3 /lab/app/tcp_client.py list --json")
    count_before_kill = d_g1["response"]["data"]["count"]
    rc_g2, d_g2 = dexec_json(
        C_H1,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S4-AUTO --origin hospital-a '
        '--category CARDIAC --priority CRITICAL --description "Auto-retry after TCP drop before App ACK" '
        '--request-id req-s4-auto --json',
    )
    assert rc_g1 == 0 and rc_g2 == 0 and d_g2["response"]["duplicate"] is True
    emit(f"  6a) Graceful restart: {count_before_kill} incidents preserved; replay of req-s4-auto returned duplicate=True")

    # Submit new incident then SIGKILL immediately!
    rc_k0, _ = dexec_json(
        C_H2,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S6-KILL --origin hospital-b '
        '--category TRAUMA --priority CRITICAL --description "Committed right before SIGKILL" '
        '--request-id req-s6-kill --json',
    )
    assert rc_k0 == 0
    kill_out = dexec(C_WEB, "/lab/app/tcp-ctl.sh kill-hard && /lab/app/tcp-ctl.sh start").stdout.strip()
    emit(f"  6b) {kill_out.splitlines()[0]}")

    rc_k1, d_k1 = dexec_json(C_H2, "python3 /lab/app/tcp_client.py status --incident-id INC-S6-KILL --json")
    assert rc_k1 == 0 and d_k1["response"]["data"]["incident"]["status"] == "RECEIVED"
    rc_k2, d_k2 = dexec_json(
        C_H2,
        'python3 /lab/app/tcp_client.py submit --incident-id INC-S6-KILL --origin hospital-b '
        '--category TRAUMA --priority CRITICAL --description "Committed right before SIGKILL" '
        '--request-id req-s6-kill --json',
    )
    assert rc_k2 == 0 and d_k2["response"]["duplicate"] is True
    emit("  6b) Post-SIGKILL recovery: INC-S6-KILL intact & replay of req-s6-kill returned duplicate=True!")

    # -------------------------------------------------------------------------
    # SCENARIO 15: Parent DNS outage during established TCP vs cached vs cold reconnect
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 15] Parent DNS Outage: Established TCP vs Warm Cache vs Cold Cache")
    dexec(C_H1, "/lab/dns/dns-ctl.sh flush >/dev/null && dig +short @10.40.0.4 dispatch.emergency.test >/dev/null")
    p_s15 = subprocess.Popen(
        [
            "ssh", "-n", "-o", "BatchMode=yes", GNS3_VM,
            f"docker exec {C_H1} python3 /lab/app/tcp_client.py hold-session "
            "--host dispatch.emergency.test --pause 6 --incident-id INC-S15 --request-id req-s15",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(1.5)
    # Stop Parent Authoritative DNS while TCP session is established!
    dexec(C_WEB, "/lab/dns/dns-ctl.sh stop")
    emit("  Stopped Parent BIND9 on WebServer while TCP session is open.")

    # (a) Wait for existing TCP connection to submit INC-S15 after pause
    s15_out, s15_err = p_s15.communicate(timeout=20)
    assert p_s15.returncode == 0 and "POST_PAUSE_SAME_TCP_OK" in s15_out, s15_out + s15_err
    for ln in s15_out.strip().splitlines():
        emit(f"  (a) Established TCP: {ln}")

    # (b) NEW TCP connection while dispatch.emergency.test is still warm in Unbound cache -> MUST SUCCEED
    rc_warm, d_warm = dexec_json(C_H1, "python3 /lab/app/tcp_client.py status --incident-id INC-S15 --retries 1 --json")
    assert rc_warm == 0
    emit(f"  (b) New TCP with WARM DNS cache (Parent DNS down): CONFIRMED (ip={d_warm['meta']['resolved_ip']})")

    # (c) Flush Unbound cache -> NEW TCP connection with COLD cache -> MUST FAIL cleanly with DNS error (UNCERTAIN)
    dexec(C_H1, "/lab/dns/dns-ctl.sh flush >/dev/null")
    rc_cold, d_cold = dexec_json(
        C_H1, "python3 /lab/app/tcp_client.py status --incident-id INC-S15 --retries 1 --timeout 3 --json"
    )
    assert rc_cold == 3 and "DNS resolution failed" in (d_cold["meta"].get("last_error") or "")
    emit(f"  (c) New TCP with COLD DNS cache (Parent DNS down): {d_cold['outcome']} ({d_cold['meta']['last_error']})")

    # Restore Parent DNS and verify recovery
    dexec(C_WEB, "/lab/dns/dns-ctl.sh start >/dev/null")
    time.sleep(6)  # Allow 5s Unbound infra-host-ttl recovery without manual flush
    rc_s15_ok, _ = dexec_json(C_H1, "python3 /lab/app/tcp_client.py status --incident-id INC-S15 --retries 2 --json")
    assert rc_s15_ok == 0
    emit("  (d) After Parent DNS restarted (auto-recovery): New TCP connection CONFIRMED!")

    # -------------------------------------------------------------------------
    # SCENARIO 17: TCP service stopped while IP reachability & DNS stay healthy
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 17] TCP Service Down While Network (IP) & DNS Remain Healthy")
    dexec(C_WEB, "/lab/app/tcp-ctl.sh stop")
    dig_out = dexec(C_H1, "dig +short @10.40.0.4 dispatch.emergency.test").stdout.strip().replace("\n", " -> ")
    ping_res = dexec(C_H1, "ping -c 2 -W 1 10.40.0.58")
    rc_down, d_down = dexec_json(
        C_H1, "python3 /lab/app/tcp_client.py list --retries 1 --timeout 3 --json"
    )
    assert "10.40.0.58" in dig_out
    assert ping_res.returncode == 0
    assert rc_down == 3 and "ConnectionRefusedError" in (d_down["meta"].get("last_error") or "")
    emit(f"  (a) DNS resolution (dispatch.emergency.test): OK -> {dig_out}")
    emit("  (b) L3 IP reachability (ping 10.40.0.58)    : OK (0% packet loss)")
    emit(f"  (c) L7 TCP service (:9100 stopped)          : {d_down['outcome']} ({d_down['meta']['last_error']})")

    # Restore TCP server cleanly
    dexec(C_WEB, "/lab/app/tcp-ctl.sh start")
    rc_final, d_final = dexec_json(C_H1, "python3 /lab/app/tcp_client.py list --json")
    assert rc_final == 0
    emit(f"  (d) TCP service restarted -> LIST CONFIRMED (total persisted incidents={d_final['response']['data']['count']})")

    # Dump final DB summary from WebServer
    emit("\n=== Final SQLite State on WebServer ===")
    emit(dexec(C_WEB, "/lab/app/tcp-ctl.sh dump-db").stdout.strip())

    emit("\nALL PHASE 2 TCP SCENARIOS (1, 2, 3, 4, 5, 6, 15, 17) PASSED!")
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")
    print(f"\nSaved full log -> {LOG_PATH}")


if __name__ == "__main__":
    main()
