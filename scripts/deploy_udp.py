"""Deploy independent UDP Emergency Instruction Service to WebServer, HTTPclient, and HTTPclientB."""

import io
import pathlib
import subprocess
import tarfile

GNS3_VM = "gns3@192.168.86.128"
PROJECT_ID = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"
ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"

FILES = [
    ("udp_protocol.py", 0o644),
    ("udp_receiver.py", 0o755),
    ("udp_sender.py", 0o755),
    ("udp_fault_tester.py", 0o755),
    ("udp-ctl.sh", 0o755),
]

NODES = ["WebServer", "HTTPclient", "HTTPclientB"]


def build_tar_bytes() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for fname, mode in FILES:
            data = (APP_DIR / fname).read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(name=fname)
            info.size = len(data)
            info.mode = mode
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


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
    return res.stdout.decode(errors="replace")


def main() -> None:
    tar_bytes = build_tar_bytes()

    for node in NODES:
        container = f"GNS3.{node}.{PROJECT_ID}"
        print(f"=== Deploying UDP /lab/app -> {node} ===")
        ssh_run(
            f"docker exec -i {container} sh -c "
            "'mkdir -p /lab/app/state /lab/app/logs && tar -xf - -C /lab/app'",
            stdin_bytes=tar_bytes,
        )

        if node in ("HTTPclient", "HTTPclientB"):
            # Auto-start DNS + Hospital UDP Receiver on boot (TCP backup remains stopped on HTTPclientB)
            boot_script = (
                "#!/bin/sh\n"
                "printf 'search emergency.test\\nnameserver 10.40.0.4\\n' > /etc/resolv.conf\n"
                "/bin/sh /lab/dns/dns-ctl.sh start >/tmp/dns-boot.log 2>&1 || true\n"
                "/bin/sh /lab/app/udp-ctl.sh start >/tmp/udp-boot.log 2>&1 || true\n"
            ).encode("utf-8")
            ssh_run(
                f"docker exec -i {container} sh -c 'cat > /lab/start-services.sh && chmod 755 /lab/start-services.sh'",
                stdin_bytes=boot_script,
            )
            out = ssh_run(
                f"docker exec {container} sh -c '/lab/app/udp-ctl.sh restart && /lab/app/udp-ctl.sh status'"
            )
            print(out.strip())
        else:
            out = ssh_run(f"docker exec {container} sh -c 'ls -1 /lab/app/udp*'")
            print(out.strip())

    # Quick smoke test from WebServer -> hospital-a.emergency.test
    print("=== Smoke test: WebServer UDP send -> hospital-a.emergency.test ===")
    out = ssh_run(
        f'docker exec GNS3.WebServer.{PROJECT_ID} python3 /lab/app/udp_sender.py send '
        '--dest hospital-a.emergency.test --alert-id ALT-SMOKE-1 --incident-id INC-101 '
        '--priority HIGH --instruction "Smoke test alert from Command Center"'
    )
    print(out.strip())


if __name__ == "__main__":
    main()
