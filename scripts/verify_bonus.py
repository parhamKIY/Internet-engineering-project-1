"""End-to-end live verification for Bonus 17.1 (R3 External DNAT), Bonus 17.3 (UDP Sender Persistence),
and Bonus 17.4 (UDP Pending Alert Resume Across Controlled Service Migration).

Produces:
  - captures/bonus17_1_extpc_dnat_outside.pcap  (R3 eth3: 198.51.100.2 <-> 198.51.100.1)
  - captures/bonus17_1_extpc_dnat_inside.pcap   (R3 eth2: 198.51.100.2 <-> 10.40.0.58)
  - captures/bonus17_4_udp_migration_resume.pcap (HTTPclient eth0: post-migration UDP resume & dedup ACK)
  - logs/phase5_bonus_verification.log
"""

from __future__ import annotations

import json
import pathlib
import shlex
import subprocess
import sys
import time

from lab_env import resolve_lab_env

GNS3_VM, PID = resolve_lab_env()
ROOT = pathlib.Path(__file__).resolve().parent.parent
CAP_DIR = ROOT / "captures"
LOG_FILE = ROOT / "logs" / "phase5_bonus_verification.log"
CAP_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

LOG_LINES: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    LOG_LINES.append(msg)


def ssh(cmd: str, check: bool = True, timeout: int = 45) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        ["ssh", "-n", "-o", "BatchMode=yes", GNS3_VM, cmd],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if check and res.returncode != 0:
        raise RuntimeError(f"SSH failed (rc={res.returncode}): {cmd}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    return res


def dexec(node: str, sh_cmd: str, check: bool = True, timeout: int = 45) -> subprocess.CompletedProcess[str]:
    c = f"GNS3.{node}.{PID}"
    return ssh(f"docker exec {c} sh -c {shlex.quote(sh_cmd)}", check=check, timeout=timeout)


def pull_pcap(node: str, remote_path: str, local_name: str) -> pathlib.Path:
    dest = CAP_DIR / local_name
    c = f"GNS3.{node}.{PID}"
    proc = subprocess.run(
        ["ssh", "-n", "-o", "BatchMode=yes", GNS3_VM, f"docker exec {c} cat {shlex.quote(remote_path)}"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
        check=True,
    )
    dest.write_bytes(proc.stdout)
    log(f"  [PCAP] Saved {dest.name} ({len(proc.stdout)} bytes)")
    return dest


def run_local_script(script_name: str, *args: str) -> str:
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script_name), *args],
        capture_output=True,
        text=True,
        timeout=90,
        check=True,
    )
    return res.stdout.strip()


def verify_bonus_17_1() -> None:
    log("\n======================================================================")
    log("BONUS 17.1: External Network Access via R3 DNAT (EXTpc -> WebServer)")
    log("======================================================================")

    # Ensure clean baseline on R3 & WebServer
    dexec("R3", "nft -f /lab/saved-firewall.nft")
    nft_before = dexec("R3", "nft list ruleset").stdout.strip()
    log("--- R3 nftables ruleset BEFORE ---")
    log(nft_before)
    assert "dnat to 10.40.0.58:9100" in nft_before, "Missing TCP 9100 DNAT rule on R3"
    assert "dnat to 10.40.0.4:53" in nft_before, "Missing UDP 53 DNAT rule on R3"

    # Start dual-side tcpdump on R3 (eth3 outside + eth2 inside DMZ)
    dexec("R3", "rm -f /tmp/b171_out.pcap /tmp/b171_in.pcap")
    dexec(
        "R3",
        "nohup tcpdump -Z root -i eth3 -U -w /tmp/b171_out.pcap '(tcp port 9100 or udp port 53)' >/dev/null 2>&1 & "
        "echo $! > /tmp/b171_out.pid; "
        "nohup tcpdump -Z root -i eth2 -U -w /tmp/b171_in.pcap 'tcp port 9100' >/dev/null 2>&1 & "
        "echo $! > /tmp/b171_in.pid",
    )
    time.sleep(0.7)

    try:
        # 1) External DNS lookup through R3 DNAT (198.51.100.1:53 -> 10.40.0.4:53)
        dig_out = dexec("EXTpc", "dig +short @198.51.100.1 public.emergency.test").stdout.strip()
        log(f"EXTpc dig @198.51.100.1 public.emergency.test -> {dig_out}")
        assert dig_out == "198.51.100.1", f"Expected 198.51.100.1, got {dig_out!r}"

        # 2) Submit incident from EXTpc (198.51.100.2) to public.emergency.test:9100
        sub_res = dexec(
            "EXTpc",
            "python3 /lab/app/tcp_client.py submit --host public.emergency.test "
            "--incident-id INC-EXT-171 --request-id req-ext-171 --origin EXTpc "
            "--category HAZMAT --priority CRITICAL "
            "--description 'External field report via R3 DNAT' --json",
        )
        sub_json = json.loads(sub_res.stdout)
        log("EXTpc TCP submit response:")
        log(json.dumps(sub_json, indent=2))
        assert sub_json["outcome"] == "CONFIRMED", f"Submit failed: {sub_json}"
        assert sub_json["response"]["data"]["incident"]["incident_id"] == "INC-EXT-171"

        # 3) List incidents from EXTpc via public.emergency.test
        list_res = dexec("EXTpc", "python3 /lab/app/tcp_client.py list --host public.emergency.test --json")
        list_json = json.loads(list_res.stdout)
        ext_ids = [r["incident_id"] for r in list_json["response"]["data"].get("incidents", [])]
        log(f"EXTpc TCP list incident_ids -> {ext_ids}")
        assert "INC-EXT-171" in ext_ids, "INC-EXT-171 missing from external list"

        # Capture conntrack snapshot on R3
        ct_out = dexec(
            "R3",
            "(conntrack -L -p tcp 2>/dev/null || cat /proc/net/nf_conntrack 2>/dev/null || true) | grep -E '9100|198.51.100.2' | head -n 10",
            check=False,
        ).stdout.strip()
        log("--- R3 NAT conntrack entries (port 9100 / EXTpc) ---")
        log(ct_out or "(conntrack table empty/expired)")

        # 4) Confirm internal Hospital A sees INC-EXT-171 persisted on WebServer
        int_list = json.loads(
            dexec("HTTPclient", "python3 /lab/app/tcp_client.py list --json").stdout
        )
        int_ids = [r["incident_id"] for r in int_list["response"]["data"].get("incidents", [])]
        log(f"Internal HTTPclient TCP list incident_ids -> {int_ids}")
        assert "INC-EXT-171" in int_ids, "INC-EXT-171 not visible internally"
    finally:
        time.sleep(0.5)
        dexec(
            "R3",
            "kill $(cat /tmp/b171_out.pid /tmp/b171_in.pid 2>/dev/null) 2>/dev/null || true; sleep 0.4",
            check=False,
        )

    nft_after = dexec("R3", "nft list ruleset").stdout.strip()
    log("--- R3 nftables ruleset AFTER (verify non-zero DNAT packet counters) ---")
    log(nft_after)
    assert "packets 0" not in [ln for ln in nft_after.splitlines() if "dnat to 10.40.0.58:9100" in ln][0], (
        "TCP 9100 DNAT counter stayed 0!"
    )

    pull_pcap("R3", "/tmp/b171_out.pcap", "bonus17_1_extpc_dnat_outside.pcap")
    pull_pcap("R3", "/tmp/b171_in.pcap", "bonus17_1_extpc_dnat_inside.pcap")
    log("PASS: Bonus 17.1 verified (DNS + TCP DNAT + conntrack + dual-side PCAPs)!")


def verify_bonus_17_3_sender() -> None:
    log("\n======================================================================")
    log("BONUS 17.3 (Sender-Side): UDP Sender SQLite Persistence Across Restart")
    log("======================================================================")

    dexec("WebServer", "/lab/app/udp-ctl.sh sender-reset-db")
    dexec("HTTPclient", "/lab/app/udp-ctl.sh reset-db")
    dexec("HTTPclient", "/lab/app/udp-ctl.sh stop")

    # Send while Hospital A is down -> must exhaust retries & persist as UNCONFIRMED
    send_res = dexec(
        "WebServer",
        "python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test "
        "--alert-id ALT-B173 --incident-id INC-EXT-171 --priority HIGH "
        "--instruction 'Sender restart persistence test' --retries 2 --timeout 0.9 --json",
        check=False,
    )
    assert send_res.returncode == 3, f"Expected exit 3 (UNCONFIRMED), got {send_res.returncode}: {send_res.stdout}"
    s_json = json.loads(send_res.stdout)
    log(f"Initial send while Hospital A down -> status={s_json['results'][0]['status']}, attempts={s_json['results'][0]['attempts_sent']}")
    assert s_json["results"][0]["status"] == "UNCONFIRMED"

    pend_before = json.loads(dexec("WebServer", "python3 /lab/app/udp_sender.py pending --json").stdout)
    log(f"WebServer pending alerts persisted in SQLite -> count={pend_before['count']}")
    assert pend_before["count"] == 1 and pend_before["alerts"][0]["alert_id"] == "ALT-B173"

    # Bring Hospital A back online and resume from a brand-new sender process
    dexec("HTTPclient", "/lab/app/udp-ctl.sh start")
    res_out = dexec(
        "WebServer",
        "python3 /lab/app/udp_sender.py resume --alert-id ALT-B173 --timeout 1.5 --retries 3 --json",
    )
    r_json = json.loads(res_out.stdout)
    r0 = r_json["results"][0]
    log(f"Fresh process resume -> status={r0['status']}, ack_duplicate={r0['ack_duplicate']}, attempts={r0['attempts_sent']}")
    assert r0["status"] == "CONFIRMED" and not r0["ack_duplicate"]

    pend_after = json.loads(dexec("WebServer", "python3 /lab/app/udp_sender.py pending --json").stdout)
    assert pend_after["count"] == 0, f"Expected 0 pending after resume, got {pend_after}"

    hosp_db = dexec("HTTPclient", "/lab/app/udp-ctl.sh dump-db").stdout.strip()
    log("--- Hospital A receiver DB after Bonus 17.3 resume ---")
    log(hosp_db)
    assert "ALT-B173" in hosp_db
    log("PASS: Bonus 17.3 sender persistence & restart resume verified!")


def verify_bonus_17_4_migration() -> None:
    log("\n======================================================================")
    log("BONUS 17.4: UDP Pending Alert Survival & Dedup Resume Across Migration")
    log("======================================================================")

    dexec("WebServer", "/lab/app/udp-ctl.sh sender-reset-db")
    dexec("HTTPclientB", "/lab/app/udp-ctl.sh sender-reset-db")
    dexec("HTTPclient", "/lab/app/udp-ctl.sh reset-db")

    # 1) Arm Hospital A to execute ONCE and drop the first ACK
    dexec("HTTPclient", "/lab/app/udp-ctl.sh arm-drop-first-ack")

    # 2) Send ALT-B174 from Primary (WebServer) with retries=1 so ACK loss leaves it UNCONFIRMED
    send_res = dexec(
        "WebServer",
        "python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test "
        "--alert-id ALT-B174 --incident-id INC-EXT-171 --priority CRITICAL "
        "--instruction 'Prepare ICU Bed 4 (migration resume test)' --retries 1 --timeout 1.1 --json",
        check=False,
    )
    assert send_res.returncode == 3, f"Expected UNCONFIRMED (rc=3), got {send_res.returncode}"
    s0 = json.loads(send_res.stdout)["results"][0]
    log(f"Pre-migration send on WebServer -> status={s0['status']}, alert_id={s0['alert_id']}")
    assert s0["status"] == "UNCONFIRMED"

    # Confirm Hospital A ALREADY executed ALT-B174 once!
    pre_hosp = dexec(
        "HTTPclient",
        "sqlite3 /lab/app/state/udp_receiver.db \"SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-B174';\"",
    ).stdout.strip()
    log(f"Hospital A DB pre-migration (execs|dups) -> {pre_hosp}")
    assert pre_hosp == "1|0", f"Expected 1|0 pre-migration, got {pre_hosp!r}"

    # 3) Perform controlled migration WebServer -> HTTPclientB (transfers incidents.db + udp_sender.db!)
    log("--- Executing controlled migration: WebServer -> HTTPclientB ---")
    mig_out = run_local_script("migrate_service.py", "to-backup")
    log(mig_out)

    # 4) Verify HTTPclientB now holds ALT-B174 as pending in its migrated udp_sender.db
    b_pend = json.loads(dexec("HTTPclientB", "python3 /lab/app/udp_sender.py pending --json").stdout)
    log(f"HTTPclientB migrated pending alerts -> count={b_pend['count']}, ids={[a['alert_id'] for a in b_pend['alerts']]}")
    assert b_pend["count"] == 1 and b_pend["alerts"][0]["alert_id"] == "ALT-B174"

    # 5) Capture UDP 9200 on Hospital A while HTTPclientB (10.40.0.36) resumes ALT-B174!
    dexec("HTTPclient", "rm -f /tmp/b174.pcap")
    dexec(
        "HTTPclient",
        "nohup tcpdump -Z root -i eth0 -U -w /tmp/b174.pcap 'udp port 9200' >/dev/null 2>&1 & echo $! > /tmp/b174.pid",
    )
    time.sleep(0.6)

    try:
        res_out = dexec(
            "HTTPclientB",
            "python3 /lab/app/udp_sender.py resume --alert-id ALT-B174 --timeout 1.5 --retries 3 --json",
        )
        r0 = json.loads(res_out.stdout)["results"][0]
        log("Post-migration resume from HTTPclientB (10.40.0.36) -> Hospital A (10.40.0.4):")
        log(json.dumps(r0, indent=2))
        assert r0["status"] == "CONFIRMED", f"Expected CONFIRMED, got {r0}"
        assert r0["ack_duplicate"] is True, f"Expected ack_duplicate=True (receiver deduplicated!), got {r0}"
    finally:
        time.sleep(0.5)
        dexec("HTTPclient", "kill $(cat /tmp/b174.pid 2>/dev/null) 2>/dev/null || true; sleep 0.4", check=False)

    # 6) Confirm Hospital A NEVER executed ALT-B174 a second time (execs==1, dups==1)!
    post_hosp = dexec(
        "HTTPclient",
        "sqlite3 /lab/app/state/udp_receiver.db \"SELECT execution_count, duplicate_hits FROM received_alerts WHERE alert_id='ALT-B174';\"",
    ).stdout.strip()
    log(f"Hospital A DB post-migration resume (execs|dups) -> {post_hosp}")
    assert post_hosp == "1|1", f"Expected 1|1 (executed ONCE, 1 duplicate ACKed), got {post_hosp!r}"

    b_pend_after = json.loads(dexec("HTTPclientB", "python3 /lab/app/udp_sender.py pending --json").stdout)
    assert b_pend_after["count"] == 0, "Expected 0 pending on HTTPclientB after resume"

    log("--- HTTPclientB sender DB after resume ---")
    log(dexec("HTTPclientB", "/lab/app/udp-ctl.sh sender-dump-db").stdout.strip())
    log("--- Hospital A receiver DB after resume ---")
    log(dexec("HTTPclient", "/lab/app/udp-ctl.sh dump-db").stdout.strip())

    pull_pcap("HTTPclient", "/tmp/b174.pcap", "bonus17_4_udp_migration_resume.pcap")
    log("PASS: Bonus 17.4 verified (UDP pending state survived migration & resumed without duplicate execution)!")


def main() -> None:
    log(f"=== IE Project 2 Bonus Verification (VM={GNS3_VM}, Project={PID}) ===")
    try:
        verify_bonus_17_1()
        verify_bonus_17_3_sender()
        verify_bonus_17_4_migration()
    finally:
        log("\n--- Restoring Primary & Clean Presentation Baseline ---")
        try:
            log(run_local_script("migrate_service.py", "to-primary"))
        except Exception as exc:
            log(f"  (to-primary note: {exc})")
        log(run_local_script("reset_lab.py"))
        LOG_FILE.write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")
        print(f"\nSaved full verification log to {LOG_FILE}")

    log("\nALL BONUS CHECKS (17.1 + 17.3 Sender + 17.4 Migration Resume) PASSED!")
    LOG_FILE.write_text("\n".join(LOG_LINES) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
