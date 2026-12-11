"""Comprehensive verification of Project 2 Phase 1 (Hierarchical DNS, Delegation, TTL, Negative Caching, Child Outage)."""

import pathlib
import subprocess
import time

GNS3_VM = "gns3@192.168.86.128"
PID = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"
ROOT = pathlib.Path(__file__).resolve().parent.parent
CAP_DIR = ROOT / "captures"
LOG_DIR = ROOT / "logs"

C_PARENT = f"GNS3.WebServer.{PID}"
C_RESOLVER = f"GNS3.HTTPclient.{PID}"
C_CHILD = f"GNS3.HTTPclientB.{PID}"


def dexec(container: str, cmd: str, check: bool = True) -> str:
    res = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", GNS3_VM, f"docker exec {container} sh -c {subprocess.list2cmdline([cmd])}"],
        capture_output=True,
        text=True,
    )
    if check and res.returncode != 0:
        raise RuntimeError(f"Failed in {container}: {cmd}\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
    return (res.stdout + res.stderr).strip()


def dig(container: str, args: str) -> str:
    return dexec(container, f"dig +time=2 +tries=2 {args}", check=False)


def section(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def main() -> None:
    CAP_DIR.mkdir(exist_ok=True)
    LOG_DIR.mkdir(exist_ok=True)
    transcript = []

    def log(msg: str) -> None:
        print(msg)
        transcript.append(msg)

    # 1. Basic Resolution & Authoritative vs Caching flags
    section("1. ALL REQUIRED RECORDS + AUTHORITATIVE (aa) VS RESOLVER (cache)")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")
    for name in [
        "emergency.test SOA",
        "emergency.test NS",
        "ns1.emergency.test A",
        "center.emergency.test A",
        "hospital-a.emergency.test A",
        "dispatch.emergency.test A",
        "reports.emergency.test A",
        "hospital-b.emergency.test SOA",
        "hospital-b.emergency.test NS",
        "ns1.hospital-b.emergency.test A",
        "node.hospital-b.emergency.test A",
        "backup.hospital-b.emergency.test A",
    ]:
        out = dig(C_RESOLVER, f"@10.40.0.4 {name} +noall +answer")
        log(f"  [Resolver] {name:34} => {' | '.join(out.splitlines())}")

    log("\n-- Comparing flags: Direct Authoritative (@10.40.0.58) vs Caching Resolver (@10.40.0.4) --")
    auth_out = dig(C_RESOLVER, "@10.40.0.58 center.emergency.test A +norecurse +comments +noall +answer")
    res_1 = dig(C_RESOLVER, "@10.40.0.4 center.emergency.test A +comments +noall +answer")
    time.sleep(2)
    res_2 = dig(C_RESOLVER, "@10.40.0.4 center.emergency.test A +noall +answer")
    log(f"  Direct Auth:\n{auth_out}")
    log(f"  Resolver (t=0):\n{res_1}")
    log(f"  Resolver (t+2s cached TTL decrement):\n{res_2}")

    # Verify Python socket.gethostbyname on all 3 hosts using /etc/resolv.conf
    log("\n-- Python socket.gethostbyname() via /etc/resolv.conf (no /etc/hosts) --")
    for cname, label in [(C_PARENT, "WebServer"), (C_RESOLVER, "HTTPclient"), (C_CHILD, "HTTPclientB")]:
        out = dexec(
            cname,
            "python3 -c \"import socket; print({n: socket.gethostbyname(n) for n in ['dispatch.emergency.test','reports.emergency.test','hospital-a.emergency.test','node.hospital-b.emergency.test']})\"",
        )
        log(f"  [{label:11}] {out}")

    # 2. Scenario 11: Real DNS Delegation & Referral + PCAP Capture
    section("2. SCENARIO 11: REAL DNS DELEGATION & REFERRAL (WITH PCAP CAPTURE)")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")
    referral = dig(C_RESOLVER, "@10.40.0.58 node.hospital-b.emergency.test A +norecurse")
    log("-- Direct Parent Referral (no recursion, ANSWER=0, AUTHORITY=NS, ADDITIONAL=Glue) --")
    for line in referral.splitlines():
        if any(k in line for k in ("status:", "flags:", "AUTHORITY", "ADDITIONAL", "hospital-b.emergency.test")):
            log("  " + line)

    # Capture live DNS traffic on Resolver (10.40.0.4) during a cold delegated query + cached repeat
    log("\n-- Capturing DNS traffic on HTTPclient (Resolver) during cold delegation + cached hit --")
    dexec(C_RESOLVER, "rm -f /tmp/s11_delegation.pcap && tcpdump -i eth0 -w /tmp/s11_delegation.pcap port 53 >/tmp/s11_tcpdump.log 2>&1 &")
    time.sleep(0.8)
    cold = dig(C_PARENT, "@10.40.0.4 node.hospital-b.emergency.test A +noall +answer")
    time.sleep(1.2)
    warm = dig(C_PARENT, "@10.40.0.4 node.hospital-b.emergency.test A +noall +answer")
    time.sleep(0.5)
    dexec(C_RESOLVER, "pkill -INT tcpdump 2>/dev/null || true; sleep 0.3")
    summary = dexec(C_RESOLVER, "tcpdump -nn -r /tmp/s11_delegation.pcap")
    log(f"  Cold answer : {cold}")
    log(f"  Warm answer : {warm}")
    log("  Packet trace (Client 10.40.0.58 -> Resolver 10.40.0.4 -> Parent 10.40.0.58 [Referral] -> Child 10.40.0.36 -> Cache):")
    log(summary)

    # Copy PCAP to Windows workspace captures/
    pcap_bytes = subprocess.check_output(
        ["ssh", "-o", "BatchMode=yes", GNS3_VM, f"docker exec {C_RESOLVER} cat /tmp/s11_delegation.pcap"]
    )
    (CAP_DIR / "scenario11_dns_delegation.pcap").write_bytes(pcap_bytes)
    log(f"  Saved capture -> {CAP_DIR / 'scenario11_dns_delegation.pcap'} ({len(pcap_bytes)} bytes)")

    # 3. Scenario 12: Independent TTLs (CNAME=30s vs A=90s)
    section("3. SCENARIO 12: INDEPENDENT TTL EXPERIMENTS (CNAME=30s vs A=90s)")
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh ttl-reset")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")

    log("-- Experiment 1: Change CNAME (TTL=30s) while cached --")
    log("  Initial Resolver : " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh ttl-cname-alt")
    log("  Immediately after CNAME change:")
    log("    Authoritative  : " + " | ".join(dig(C_RESOLVER, "@10.40.0.58 ttl-alias.emergency.test A +norecurse +noall +answer").splitlines()))
    log("    Resolver (old) : " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))
    log("  Waiting 32s for 30s CNAME TTL to expire...")
    time.sleep(32)
    log("  After 30s TTL expiry:")
    log("    Resolver (new) : " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))

    log("\n-- Experiment 2: Change ONLY A record (TTL=90s) while CNAME TTL=30s --")
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh ttl-reset")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")
    log("  Initial Resolver (CNAME=30s, A=90s): " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh ttl-a-change 10.40.0.62")
    log("  Immediately after A change (10.40.0.58 -> 10.40.0.62):")
    log("    Authoritative  : " + " | ".join(dig(C_RESOLVER, "@10.40.0.58 ttl-alias.emergency.test A +norecurse +noall +answer").splitlines()))
    log("    Resolver (t=0) : " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))
    log("  Waiting 33s (CNAME expires at 30s, A still cached until 90s)...")
    time.sleep(33)
    log("  At t=33s (CNAME refreshed to ~30s, A STILL cached 10.40.0.58 with ~57s left!):")
    log("    Resolver (t=33): " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))
    log("  Waiting remaining 60s for 90s A TTL to expire...")
    time.sleep(60)
    log("  At t=93s (A expired -> Resolver now returns new IP 10.40.0.62!):")
    log("    Resolver (t=93): " + " | ".join(dig(C_RESOLVER, "@10.40.0.4 ttl-alias.emergency.test A +noall +answer").splitlines()))
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh ttl-reset")

    # 4. Scenario 13: Negative Caching (NXDOMAIN, 30s)
    section("4. SCENARIO 13: NEGATIVE CACHING (NXDOMAIN BEFORE & AFTER 30s EXPIRY)")
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh neg-del negtest")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")
    r_neg1 = dig(C_RESOLVER, "@10.40.0.4 negtest.emergency.test A +noall +comments +authority")
    log("  1) Query nonexistent record via Resolver:\n" + r_neg1)
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh neg-add negtest 10.40.0.60")
    r_auth_new = dig(C_RESOLVER, "@10.40.0.58 negtest.emergency.test A +norecurse +noall +comments +answer")
    r_res_still_neg = dig(C_RESOLVER, "@10.40.0.4 negtest.emergency.test A +noall +comments +authority")
    log("  2) Immediately after adding record on Parent:")
    log("    Authoritative (exists!)      :\n" + r_auth_new)
    log("    Resolver (STILL NXDOMAIN!)   :\n" + r_res_still_neg)
    log("  Waiting 32s for 30s Negative Cache TTL to expire...")
    time.sleep(32)
    r_res_after = dig(C_RESOLVER, "@10.40.0.4 negtest.emergency.test A +noall +comments +answer")
    log("  3) After Negative Cache expiry:\n" + r_res_after)
    dexec(C_PARENT, "/lab/dns/dns-ctl.sh neg-del negtest")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")

    # 5. Scenario 14: Child DNS Outage
    section("5. SCENARIO 14: CHILD AUTHORITATIVE DNS OUTAGE")
    # Warm ONLY node.hospital-b.emergency.test (leave backup.hospital-b uncached)
    log("  Warming cache for node.hospital-b.emergency.test: " + dig(C_RESOLVER, "@10.40.0.4 node.hospital-b.emergency.test A +noall +answer"))
    dexec(C_CHILD, "/lab/dns/dns-ctl.sh stop")
    log("  Child BIND9 stopped on HTTPclientB (10.40.0.36). Testing 3 queries:")
    q_parent = dig(C_RESOLVER, "@10.40.0.4 center.emergency.test A +noall +comments +answer")
    q_cached = dig(C_RESOLVER, "@10.40.0.4 node.hospital-b.emergency.test A +noall +comments +answer")
    q_uncached = dig(C_RESOLVER, "@10.40.0.4 backup.hospital-b.emergency.test A +noall +comments +answer")
    log("  (a) Parent domain record (center.emergency.test):\n" + q_parent)
    log("  (b) Cached child record (node.hospital-b.emergency.test):\n" + q_cached)
    log("  (c) Uncached child record (backup.hospital-b.emergency.test -> SERVFAIL):\n" + q_uncached)
    dexec(C_CHILD, "/lab/dns/dns-ctl.sh start")
    dexec(C_RESOLVER, "/lab/dns/dns-ctl.sh flush")
    q_recovered = dig(C_RESOLVER, "@10.40.0.4 backup.hospital-b.emergency.test A +noall +answer")
    log("  (d) After Child BIND9 restarted -> backup.hospital-b.emergency.test: " + q_recovered)

    (LOG_DIR / "phase1_dns_verification.log").write_text("\n".join(transcript) + "\n", encoding="utf-8")
    print(f"\nSaved full DNS verification log -> {LOG_DIR / 'phase1_dns_verification.log'}")


if __name__ == "__main__":
    main()
