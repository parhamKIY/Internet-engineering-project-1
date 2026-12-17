"""One-command lab baseline restorer for stress-free live TA presentations."""

from __future__ import annotations

import shlex
import subprocess
from lab_env import resolve_lab_env

GNS3_VM, PID = resolve_lab_env()

STEPS = [
    ("R1", "ip link set eth0 up 2>/dev/null || true; ip link set eth1 up 2>/dev/null || true"),
    ("R2", "ip link set eth0 up 2>/dev/null || true; ip link set eth1 up 2>/dev/null || true"),
    ("R3", "ip link set eth0 up 2>/dev/null || true; ip link set eth1 up 2>/dev/null || true; nft -f /lab/saved-firewall.nft 2>/dev/null || true"),
    (
        "WebServer",
        "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; "
        "/lab/dns/dns-ctl.sh switch-to-primary >/dev/null 2>&1 || true; "
        "/lab/dns/dns-ctl.sh ttl-reset >/dev/null 2>&1 || true; "
        "/lab/dns/dns-ctl.sh neg-del negtest >/dev/null 2>&1 || true; "
        "/lab/app/tcp-ctl.sh clear-faults >/dev/null 2>&1 || true; "
        "/lab/app/tcp-ctl.sh start >/dev/null 2>&1 || true",
    ),
    (
        "HTTPclientB",
        "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; "
        "/lab/app/tcp-ctl.sh clear-faults >/dev/null 2>&1 || true; "
        "/lab/app/tcp-ctl.sh stop >/dev/null 2>&1 || true; "
        "/lab/app/udp-ctl.sh clear-faults >/dev/null 2>&1 || true; "
        "/lab/app/udp-ctl.sh start >/dev/null 2>&1 || true",
    ),
    (
        "HTTPclient",
        "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; "
        "/lab/dns/dns-ctl.sh flush >/dev/null 2>&1 || true; "
        "/lab/app/udp-ctl.sh clear-faults >/dev/null 2>&1 || true; "
        "/lab/app/udp-ctl.sh start >/dev/null 2>&1 || true",
    ),
]


def main() -> None:
    print(f"Resetting lab baseline on {GNS3_VM} (project={PID})...")
    batch = []
    for node, cmd in STEPS:
        batch.append(f"docker exec GNS3.{node}.{PID} sh -c {shlex.quote(cmd)} && echo '  [OK] {node}'")
    res = subprocess.run(
        ["ssh", "-n", "-o", "BatchMode=yes", GNS3_VM, " ; ".join(batch)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=True,
    )
    print(res.stdout.strip())
    print("Clean presentation baseline restored!")


if __name__ == "__main__":
    main()
