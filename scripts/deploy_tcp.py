"""Deploy pure-socket TCP Incident Management System (app/) to WebServer, HTTPclient, and HTTPclientB."""

import io
import pathlib
import subprocess
import tarfile

GNS3_VM = "gns3@192.168.86.128"
PROJECT_ID = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"
ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"

FILES = [
    ("protocol.py", 0o644),
    ("storage.py", 0o644),
    ("tcp_server.py", 0o755),
    ("tcp_client.py", 0o755),
    ("tcp_admin.py", 0o755),
    ("tcp_fault_tester.py", 0o755),
    ("tcp-ctl.sh", 0o755),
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
    res = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", GNS3_VM, cmd],
        input=stdin_bytes,
        capture_output=True,
        check=True,
    )
    return res.stdout.decode(errors="replace")


def main() -> None:
    tar_bytes = build_tar_bytes()

    for node in NODES:
        container = f"GNS3.{node}.{PROJECT_ID}"
        print(f"=== Deploying /lab/app -> {node} ===")
        ssh_run(
            f"docker exec -i {container} sh -c "
            "'mkdir -p /lab/app/state /lab/app/logs && tar -xf - -C /lab/app'",
            stdin_bytes=tar_bytes,
        )

        # Update /lab/start-services.sh idempotently (WebServer auto-starts TCP server;
        # HTTPclientB keeps it stopped by default until Section 12 controlled migration)
        if node == "WebServer":
            boot_script = (
                "#!/bin/sh\n"
                "printf 'search emergency.test\\nnameserver 10.40.0.4\\n' > /etc/resolv.conf\n"
                "/bin/sh /lab/dns/dns-ctl.sh start >/tmp/dns-boot.log 2>&1 || true\n"
                "/bin/sh /lab/app/tcp-ctl.sh start >/tmp/tcp-boot.log 2>&1 || true\n"
            ).encode("utf-8")
            ssh_run(
                f"docker exec -i {container} sh -c 'cat > /lab/start-services.sh && chmod 755 /lab/start-services.sh'",
                stdin_bytes=boot_script,
            )
            out = ssh_run(
                f"docker exec {container} sh -c '/lab/app/tcp-ctl.sh restart && /lab/app/tcp-ctl.sh status'"
            )
            print(out.strip())
        elif node == "HTTPclientB":
            # Ensure backup server is stopped by default so only primary accepts writes
            out = ssh_run(f"docker exec {container} sh -c '/lab/app/tcp-ctl.sh stop; ls -1 /lab/app'")
            print(out.strip())
        else:
            out = ssh_run(f"docker exec {container} sh -c 'ls -1 /lab/app'")
            print(out.strip())

    # Quick smoke check from HTTPclient via DNS (dispatch.emergency.test)
    print("=== Smoke test: HTTPclient LIST via dispatch.emergency.test ===")
    out = ssh_run(
        f"docker exec GNS3.HTTPclient.{PROJECT_ID} python3 /lab/app/tcp_client.py list"
    )
    print(out.strip())


if __name__ == "__main__":
    main()
