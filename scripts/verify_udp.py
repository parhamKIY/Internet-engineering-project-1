"""Automated live verification of Phase 3 UDP scenarios (Scenarios 7-10, 9.4/9.5 & S17 independence)."""

from __future__ import annotations

import json
import pathlib
import subprocess
import time

GNS3_VM = "gns3@192.168.86.128"
PROJECT_ID = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"
ROOT = pathlib.Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "logs" / "phase3_udp_verification.log"
CAP_DIR = ROOT / "captures"

C_WEB = f"GNS3.WebServer.{PROJECT_ID}"
C_H1 = f"GNS3.HTTPclient.{PROJECT_ID}"
C_H2 = f"GNS3.HTTPclientB.{PROJECT_ID}"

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
        raise AssertionError(f"Expected JSON from `{sh_cmd}`, rc={res.returncode}: {out!r} / err={res.stderr!r}") from exc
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
    summary = dexec(container, f"tcpdump -nn -r {remote_pcap} 2>/dev/null | head -n 20").stdout.strip()
    emit(f"  Saved capture -> {local_pcap} ({local_pcap.stat().st_size} bytes)")
    for ln in summary.splitlines()[:10]:
        emit(f"    {ln}")


def main() -> None:
    emit("===================================================================")
    emit("PHASE 3 — UDP EMERGENCY INSTRUCTION SERVICE LIVE VERIFICATION")
    emit("===================================================================")

    # Clean baseline: DNS + UDP receivers up, clean receiver DBs
    dexec(C_WEB, "pkill -9 tcpdump 2>/dev/null || true; /lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh start >/dev/null 2>&1 || true")
    dexec(C_H1, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/udp-ctl.sh reset-db && /lab/app/udp-ctl.sh start")
    dexec(C_H2, "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/udp-ctl.sh reset-db && /lab/app/udp-ctl.sh start")

    # -------------------------------------------------------------------------
    # SCENARIOS 7 & 8 + Section 9.4 Conflict (with live PCAP capture)
    # -------------------------------------------------------------------------
    cap78 = start_tcpdump(C_WEB, "/tmp/s78_udp.pcap", "udp port 9200")
    time.sleep(0.7)

    emit("\n[SCENARIO 7] First UDP Instruction Dropped -> Sender Retries -> Receiver Executes Once")
    dexec(C_H1, "/lab/app/udp-ctl.sh arm-drop-first-instruction")
    rc7, d7 = dexec_json(
        C_WEB,
        'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
        '--alert-id ALT-S7 --incident-id INC-101 --priority CRITICAL '
        '--instruction "Prepare cardiac team immediately" --timeout 1.5 --retries 3 --json',
    )
    r7 = d7["results"][0]
    assert rc7 == 0 and r7["status"] == "CONFIRMED" and r7["attempts_sent"] == 2 and r7["ack_duplicate"] is False
    emit(
        f"  ALT-S7 -> status={r7['status']} dest={r7['destination']}({r7['resolved_ip']}) "
        f"attempts={r7['attempts_sent']} dup={r7['ack_duplicate']} events={r7['events']}"
    )

    emit("\n[SCENARIO 8] First UDP ACK Dropped -> Sender Retries -> Receiver Deduplicates & Resends ACK")
    dexec(C_H1, "/lab/app/udp-ctl.sh arm-drop-first-ack")
    rc8, d8 = dexec_json(
        C_WEB,
        'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
        '--alert-id ALT-S8 --incident-id INC-102 --priority HIGH '
        '--instruction "Switch Wing B to backup generator" --timeout 1.5 --retries 3 --json',
    )
    r8 = d8["results"][0]
    assert rc8 == 0 and r8["status"] == "CONFIRMED" and r8["attempts_sent"] == 2 and r8["ack_duplicate"] is True
    emit(
        f"  ALT-S8 -> status={r8['status']} attempts={r8['attempts_sent']} "
        f"receiver_dedup={r8['ack_duplicate']} events={r8['events']}"
    )

    # Verify execution_count == 1 and duplicate_hits == 1 in Hospital A's SQLite DB!
    row8 = dexec(
        C_H1,
        "sqlite3 /lab/app/state/udp_receiver.db \"SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-S8';\"",
    ).stdout.strip()
    assert row8 == "1|1", f"Expected exec=1, dups=1 for ALT-S8, got {row8!r}"
    emit(f"  Verified Hospital A DB for ALT-S8: execution_count=1, duplicate_hits=1 (executed ONCE only!)")

    # Section 9.4 Conflict: reuse ALT-S8 with DIFFERENT instruction -> ALERT_ID_CONFLICT
    rc_cf, d_cf = dexec_json(
        C_WEB,
        'python3 /lab/app/udp_fault_tester.py conflict-alert --dest hospital-a.emergency.test '
        '--alert-id ALT-S8 --incident-id INC-102 --priority LOW --instruction "TAMPERED INSTRUCTION"',
    )
    assert rc_cf == 0 and d_cf["type"] == "INSTRUCTION_ERROR" and d_cf["error_code"] == "ALERT_ID_CONFLICT"
    emit(f"  Section 9.4 Conflict (same alert_id ALT-S8, different content) -> {d_cf['type']} ({d_cf['error_code']})")

    time.sleep(0.4)
    stop_and_pull_pcap(C_WEB, cap78, "/tmp/s78_udp.pcap", CAP_DIR / "scenario7_8_udp_retry_dedup.pcap")

    # -------------------------------------------------------------------------
    # SCENARIOS 9 & 10 (with live PCAP capture on udp port 9200 or 9205)
    # -------------------------------------------------------------------------
    cap910 = start_tcpdump(C_WEB, "/tmp/s910_udp.pcap", "udp port 9200 or udp port 9205")
    time.sleep(0.7)

    emit("\n[SCENARIO 9] Concurrent Alerts + Delayed ACK + Wrong-ID ACK + Wrong-Endpoint Spoof + Duplicate ACK + Late ACK")
    dexec(C_H1, "/lab/app/udp-ctl.sh arm-delay-ack 6.0")

    batch_s9 = [
        {
            "alert_id": "ALT-S9-A",
            "incident_id": "INC-101",
            "destination": "hospital-a.emergency.test",
            "priority": "CRITICAL",
            "instruction": "Delayed ACK alert for Hospital A",
            "start_delay": 0.0,
            "timeout": 8.0,
            "retries": 2,
        },
        {
            "alert_id": "ALT-S9-B",
            "incident_id": "INC-201",
            "destination": "node.hospital-b.emergency.test",
            "priority": "HIGH",
            "instruction": "Immediate alert for Hospital B while A is pending",
            "start_delay": 0.25,
            "timeout": 8.0,
            "retries": 2,
        },
    ]
    batch_arg = json.dumps(batch_s9)

    p_s9 = subprocess.Popen(
        [
            "ssh", "-n", "-o", "BatchMode=yes", GNS3_VM,
            f"docker exec {C_WEB} python3 /lab/app/udp_sender.py batch "
            f"--bind-port 9205 --post-linger 0.6 --json --alerts-json {json.dumps(batch_arg)}",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(2.6)  # Allow SSH startup + ALT-S9-B confirm; ALT-S9-A is still awaiting 6.0s delayed ACK

    # Inject all 3 controlled Section 9.5 anomalous ACKs in ONE single SSH call right inside the window!
    spoof_batch = (
        f"docker exec {C_H1} python3 /lab/app/udp_fault_tester.py spoof-ack "
        "--target-host center.emergency.test --target-port 9205 "
        "--alert-id ALT-BOGUS-999 --claimed-receiver hospital-a.emergency.test; "
        f"docker exec {C_H2} python3 /lab/app/udp_fault_tester.py spoof-ack "
        "--target-host center.emergency.test --target-port 9205 "
        "--alert-id ALT-S9-A --claimed-receiver hospital-a.emergency.test; "
        f"docker exec {C_H2} python3 /lab/app/udp_fault_tester.py spoof-ack "
        "--target-host center.emergency.test --target-port 9205 "
        "--alert-id ALT-S9-B --claimed-receiver node.hospital-b.emergency.test"
    )
    spoof_lines = ssh_cmd(spoof_batch, check=True).stdout.strip().splitlines()
    for idx, sl in enumerate(spoof_lines, 1):
        emit(f"  Injected bad ACK {idx}: {sl}")

    out_s9, err_s9 = p_s9.communicate(timeout=20)
    assert p_s9.returncode == 0, out_s9 + err_s9
    d9 = json.loads(out_s9)
    res_map = {r["alert_id"]: r for r in d9["results"]}
    assert res_map["ALT-S9-A"]["status"] == "CONFIRMED" and res_map["ALT-S9-A"]["invalid_acks_rejected"] >= 1
    assert res_map["ALT-S9-B"]["status"] == "CONFIRMED" and res_map["ALT-S9-B"]["duplicate_acks_ignored"] >= 1
    assert any(x.get("alert_id") == "ALT-BOGUS-999" for x in d9["invalid_unknown_acks"])
    emit(
        f"  Part A ALT-S9-A: status={res_map['ALT-S9-A']['status']} "
        f"wrong_endpoint_rejected={res_map['ALT-S9-A']['invalid_acks_rejected']} events={res_map['ALT-S9-A']['events']}"
    )
    emit(
        f"  Part A ALT-S9-B: status={res_map['ALT-S9-B']['status']} "
        f"dup_acks_ignored={res_map['ALT-S9-B']['duplicate_acks_ignored']} events={res_map['ALT-S9-B']['events']}"
    )
    emit(f"  Part A Unknown-ID ACKs rejected: {d9['invalid_unknown_acks']}")

    # Part B: Late valid ACK arriving AFTER bounded retry window expires (Section 9.5 bullet 5)
    dexec(C_H1, "/lab/app/udp-ctl.sh arm-delay-ack 2.0")
    rc_late, d_late = dexec_json(
        C_WEB,
        'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
        '--alert-id ALT-S9-LATE --incident-id INC-101 --priority MEDIUM '
        '--instruction "Late ACK after retry exhaustion test" --timeout 1.1 --retries 1 --post-linger 2.0 --json',
    )
    r_late = d_late["results"][0]
    assert rc_late == 3 and r_late["status"] == "UNCONFIRMED" and r_late["late_ack_received"] is True
    emit(
        f"  Part B ALT-S9-LATE (retries=1, timeout=1.1s, ACK delayed 2.0s): "
        f"status={r_late['status']} late_ack_received={r_late['late_ack_received']} events={r_late['events']}"
    )

    emit("\n[SCENARIO 10] Hospital A UDP Down While Hospital B Succeeds Concurrently")
    dexec(C_H1, "/lab/app/udp-ctl.sh stop")
    batch_s10 = [
        {
            "alert_id": "ALT-S10-A",
            "incident_id": "INC-101",
            "destination": "hospital-a.emergency.test",
            "priority": "CRITICAL",
            "instruction": "Should become UNCONFIRMED (Hospital A UDP stopped)",
            "timeout": 1.2,
            "retries": 3,
        },
        {
            "alert_id": "ALT-S10-B",
            "incident_id": "INC-201",
            "destination": "node.hospital-b.emergency.test",
            "priority": "CRITICAL",
            "instruction": "Must succeed immediately despite Hospital A outage",
            "timeout": 1.2,
            "retries": 3,
        },
    ]
    rc10, d10 = dexec_json(
        C_WEB,
        f"python3 /lab/app/udp_sender.py batch --json --alerts-json {json.dumps(json.dumps(batch_s10))}",
    )
    r10 = {r["alert_id"]: r for r in d10["results"]}
    assert rc10 == 3
    assert r10["ALT-S10-B"]["status"] == "CONFIRMED" and r10["ALT-S10-B"]["attempts_sent"] == 1
    assert r10["ALT-S10-A"]["status"] == "UNCONFIRMED" and r10["ALT-S10-A"]["attempts_sent"] == 3
    emit(f"  ALT-S10-B (Hospital B UP)  : status={r10['ALT-S10-B']['status']} attempts={r10['ALT-S10-B']['attempts_sent']}")
    emit(f"  ALT-S10-A (Hospital A DOWN): status={r10['ALT-S10-A']['status']} attempts={r10['ALT-S10-A']['attempts_sent']}")

    # Restore Hospital A UDP receiver
    dexec(C_H1, "/lab/app/udp-ctl.sh start")

    time.sleep(0.4)
    stop_and_pull_pcap(C_WEB, cap910, "/tmp/s910_udp.pcap", CAP_DIR / "scenario9_10_udp_concurrent_faults.pcap")

    # -------------------------------------------------------------------------
    # SCENARIO 17 UDP INDEPENDENCE CHECK (TCP server down, UDP still works!)
    # -------------------------------------------------------------------------
    emit("\n[SCENARIO 17 CROSS-CHECK] Independent UDP Works While TCP Server Is Stopped")
    dexec(C_WEB, "/lab/app/tcp-ctl.sh stop")
    rc17, d17 = dexec_json(
        C_WEB,
        'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test '
        '--alert-id ALT-S17-INDEP --incident-id INC-101 --priority HIGH '
        '--instruction "UDP alert while TCP server is stopped" --json',
    )
    assert rc17 == 0 and d17["results"][0]["status"] == "CONFIRMED"
    dexec(C_WEB, "/lab/app/tcp-ctl.sh start")
    emit("  Stopped TCP server on WebServer -> UDP alert ALT-S17-INDEP still CONFIRMED! Restarted TCP server.")

    emit("\n=== Final UDP Receiver State (Hospital A & Hospital B) ===")
    emit(dexec(C_H1, "/lab/app/udp-ctl.sh dump-db").stdout.strip())
    emit(dexec(C_H2, "/lab/app/udp-ctl.sh dump-db").stdout.strip())

    emit("\nALL PHASE 3 UDP SCENARIOS (7, 8, 9, 10 + 9.4/9.5 + S17 INDEPENDENCE) PASSED!")
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")
    print(f"\nSaved full log -> {LOG_PATH}")


if __name__ == "__main__":
    main()
