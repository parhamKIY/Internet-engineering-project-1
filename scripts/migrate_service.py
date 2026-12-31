"""Controlled service migration helper between Command Center (WebServer) and Hospital B (HTTPclientB).

Implements Section 12 of IE_P2.pdf:
  - Stops new mutating operations on the active server and checkpoints SQLite WAL.
  - Transfers incidents.db (plus any WAL/SHM files) to the target host.
  - Starts the target TCP server on port 9100.
  - Updates dispatch.emergency.test CNAME on Parent Authoritative DNS:
      * to-backup  : dispatch.emergency.test -> backup.hospital-b.emergency.test.
      * to-primary : dispatch.emergency.test -> center.emergency.test.
"""

from __future__ import annotations

import argparse
import io
import subprocess
import sys
import tarfile

from lab_env import resolve_lab_env

GNS3_VM, PROJECT_ID = resolve_lab_env()
C_WEB = f"GNS3.WebServer.{PROJECT_ID}"
C_H1 = f"GNS3.HTTPclient.{PROJECT_ID}"
C_H2 = f"GNS3.HTTPclientB.{PROJECT_ID}"


def ssh_run(cmd: str, stdin_bytes: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess:
    args = ["ssh", "-o", "BatchMode=yes", GNS3_VM, cmd]
    if stdin_bytes is None:
        args.insert(1, "-n")
    return subprocess.run(
        args,
        input=stdin_bytes,
        stdin=subprocess.DEVNULL if stdin_bytes is None else None,
        capture_output=True,
        check=check,
    )


def dexec(container: str, sh_cmd: str, check: bool = True) -> str:
    res = ssh_run(f"docker exec {container} sh -c {subprocess.list2cmdline([sh_cmd])}", check=check)
    return (res.stdout + res.stderr).decode("utf-8", errors="replace").strip()


# === [IE_P2 Sec 12.1 & 17.4] SQLite WAL Checkpoint & Atomic State Transfer (TCP + UDP Sender DBs) ===
def transfer_db(src_container: str, dst_container: str) -> None:
    """Stream /lab/app/state/incidents.db* (and udp_sender.db* for Bonus 17.4) cleanly."""
    dexec(src_container, "/lab/app/tcp-ctl.sh checkpoint-db", check=False)
    dexec(src_container, "/lab/app/udp-ctl.sh sender-checkpoint-db", check=False)
    tar_out = ssh_run(
        f"docker exec {src_container} sh -c "
        "'cd /lab/app/state && files=\"\"; for f in incidents.db* udp_sender.db*; do [ -e \"$f\" ] && files=\"$files $f\"; done; tar -cf - $files'"
    ).stdout
    # Validate non-empty tar stream before wiping target WAL/SHM
    with tarfile.open(fileobj=io.BytesIO(tar_out), mode="r:*") as tf:
        names = tf.getnames()
        if "incidents.db" not in names:
            raise RuntimeError(f"Expected incidents.db in state archive from {src_container}, got {names}")
    ssh_run(
        f"docker exec -i {dst_container} sh -c "
        "'mkdir -p /lab/app/state && rm -f /lab/app/state/incidents.db* /lab/app/state/udp_sender.db* && tar -xf - -C /lab/app/state'",
        stdin_bytes=tar_out,
    )
    print(f"Transferred SQLite state ({', '.join(names)}) from {src_container} -> {dst_container}")
# === [/IE_P2 Sec 12.1 & 17.4] ===


# === [IE_P2 Sec 12.1, 12.2 & 13.2] Controlled Migration: Stop Primary -> Transfer DB -> Start Backup -> Switch DNS ===
def cmd_to_backup(_args: argparse.Namespace) -> int:
    print("=== Controlled Migration: Command Center (WebServer) -> Hospital B (HTTPclientB) ===")
    print(dexec(C_WEB, "/lab/app/tcp-ctl.sh stop"))
    print(dexec(C_H2, "/lab/app/tcp-ctl.sh stop", check=False))
    transfer_db(C_WEB, C_H2)
    print(dexec(C_H2, "/lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh status"))
    print(dexec(C_WEB, "/lab/dns/dns-ctl.sh switch-to-backup"))
    print("Direct Authoritative answer (@10.40.0.58):")
    print(dexec(C_H1, "dig +short @10.40.0.58 dispatch.emergency.test"))
    return 0
# === [/IE_P2 Sec 12.1, 12.2 & 13.2] ===


# === [IE_P2 Sec 12.1 & 12.2] Controlled Failback to Command Center (WebServer) ===
def cmd_to_primary(args: argparse.Namespace) -> int:
    print("=== Controlled Restore: Hospital B (HTTPclientB) -> Command Center (WebServer) ===")
    print(dexec(C_H2, "/lab/app/tcp-ctl.sh stop", check=False))
    if args.sync_back:
        print(dexec(C_WEB, "/lab/app/tcp-ctl.sh stop", check=False))
        transfer_db(C_H2, C_WEB)
    print(dexec(C_WEB, "/lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh status"))
    print(dexec(C_WEB, "/lab/dns/dns-ctl.sh switch-to-primary"))
    if args.flush_resolver:
        print(dexec(C_H1, "/lab/dns/dns-ctl.sh flush"))
    print("Direct Authoritative answer (@10.40.0.58):")
    print(dexec(C_H1, "dig +short @10.40.0.58 dispatch.emergency.test"))
    return 0
# === [/IE_P2 Sec 12.1 & 12.2] ===


def cmd_status(_args: argparse.Namespace) -> int:
    print("--- WebServer TCP ---")
    print(dexec(C_WEB, "/lab/app/tcp-ctl.sh status", check=False))
    print("--- HTTPclientB TCP ---")
    print(dexec(C_H2, "/lab/app/tcp-ctl.sh status", check=False))
    print("--- DNS dispatch.emergency.test (Authoritative vs Resolver) ---")
    print("Auth (@10.40.0.58):", dexec(C_H1, "dig +short @10.40.0.58 dispatch.emergency.test", check=False).replace("\n", " -> "))
    print("Resv (@10.40.0.4) :", dexec(C_H1, "dig +short @10.40.0.4 dispatch.emergency.test", check=False).replace("\n", " -> "))
    return 0


def main() -> None:
    p = argparse.ArgumentParser(description="Controlled TCP Service Migration Helper (Section 12)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("to-backup", help="Migrate TCP service & SQLite DB from WebServer to HTTPclientB")
    p_pri = sub.add_parser("to-primary", help="Restore TCP service & DNS from HTTPclientB back to WebServer")
    p_pri.add_argument("--sync-back", action="store_true", help="Copy incidents.db back from HTTPclientB to WebServer")
    p_pri.add_argument("--flush-resolver", action="store_true", help="Flush Unbound resolver cache after switching DNS")
    sub.add_parser("status", help="Show primary/backup TCP server and DNS CNAME state")
    args = p.parse_args()

    if args.cmd == "to-backup":
        sys.exit(cmd_to_backup(args))
    if args.cmd == "to-primary":
        sys.exit(cmd_to_primary(args))
    sys.exit(cmd_status(args))


if __name__ == "__main__":
    main()
