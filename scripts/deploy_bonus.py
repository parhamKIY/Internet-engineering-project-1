"""Deploy Bonus 17.1 (R3 External DNAT + EXTpc client) and Bonus 17.3/17.4 (UDP Sender persistence)."""

from __future__ import annotations

import io
import pathlib
import subprocess
import tarfile

from lab_env import resolve_lab_env

GNS3_VM, PROJECT_ID = resolve_lab_env()
ROOT = pathlib.Path(__file__).resolve().parent.parent


def ssh_run(cmd: str, stdin_bytes: bytes | None = None) -> str:
    args = ["ssh", "-o", "BatchMode=yes", GNS3_VM, cmd]
    if stdin_bytes is None:
        args.insert(1, "-n")
    res = subprocess.run(
        args,
        input=stdin_bytes,
        stdin=subprocess.DEVNULL if stdin_bytes is None else None,
        capture_output=True,
        check=True,
    )
    return res.stdout.decode("utf-8", errors="replace")


def main() -> None:
    c_r3 = f"GNS3.R3.{PROJECT_ID}"
    c_ext = f"GNS3.EXTpc.{PROJECT_ID}"

    # 1. Deploy persistent DNAT + SNAT nftables ruleset on R3 (Bonus 17.1)
    print("=== Deploying R3 DNAT + SNAT ruleset (Bonus 17.1) ===")
    nft_bytes = (ROOT / "dns" / "r3" / "saved-firewall.nft").read_bytes().replace(b"\r\n", b"\n")
    ssh_run(
        f"docker exec -i {c_r3} sh -c 'cat > /lab/saved-firewall.nft && nft -f /lab/saved-firewall.nft && nft list ruleset'",
        stdin_bytes=nft_bytes,
    )
    r3_boot = b"#!/bin/sh\nnft -f /lab/saved-firewall.nft 2>/dev/null || true\n"
    ssh_run(
        f"docker exec -i {c_r3} sh -c 'cat > /lab/start-services.sh && chmod 755 /lab/start-services.sh'",
        stdin_bytes=r3_boot,
    )
    print("R3 nftables updated persistently (/lab/saved-firewall.nft + /lab/start-services.sh).")

    # 2. Deploy pure-socket TCP client onto EXTpc (198.51.100.2) + persistent resolv.conf -> 198.51.100.1
    print("=== Deploying TCP client & external DNS resolver config -> EXTpc ===")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for fname, mode in (("protocol.py", 0o644), ("tcp_client.py", 0o755)):
            data = (ROOT / "app" / fname).read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(name=fname)
            info.size = len(data)
            info.mode = mode
            tf.addfile(info, io.BytesIO(data))
    ssh_run(
        f"docker exec -i {c_ext} sh -c 'mkdir -p /lab/app/logs && tar -xf - -C /lab/app'",
        stdin_bytes=buf.getvalue(),
    )

    ext_boot = (
        "#!/bin/sh\n"
        "printf 'search emergency.test\\nnameserver 198.51.100.1\\n' > /etc/resolv.conf\n"
    ).encode("utf-8")
    ssh_run(
        f"docker exec -i {c_ext} sh -c 'cat > /lab/start-services.sh && chmod 755 /lab/start-services.sh && /lab/start-services.sh'",
        stdin_bytes=ext_boot,
    )

    # Verify EXTpc can resolve public.emergency.test via R3 DNAT and reach TCP Incident Server!
    print("=== Smoke check from EXTpc (198.51.100.2) via R3 DNAT (198.51.100.1:9100 -> 10.40.0.58:9100) ===")
    out = ssh_run(
        f"docker exec {c_ext} sh -c 'dig +short @198.51.100.1 public.emergency.test && "
        "python3 /lab/app/tcp_client.py list --host public.emergency.test'"
    )
    print(out.strip())


if __name__ == "__main__":
    main()
