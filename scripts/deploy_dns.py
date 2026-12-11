"""Deploy Parent, Child, and Resolver DNS configs to the running GNS3 VM lab containers."""

import pathlib
import subprocess

GNS3_VM = "gns3@192.168.86.128"
PROJECT_ID = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"
ROOT = pathlib.Path(__file__).resolve().parent.parent
DNS_DIR = ROOT / "dns"

NODES = {
    "WebServer": ("parent", ["named.conf", "db.emergency.test", "dns-ctl.sh"]),
    "HTTPclientB": ("child", ["named.conf", "db.hospital-b.emergency.test", "dns-ctl.sh"]),
    "HTTPclient": ("resolver", ["unbound.conf", "dns-ctl.sh"]),
}


def ssh_run(cmd: str, stdin_bytes: bytes | None = None) -> str:
    res = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", GNS3_VM, cmd],
        input=stdin_bytes,
        capture_output=True,
        check=True,
    )
    return res.stdout.decode(errors="replace")


def push_file(container: str, local_path: pathlib.Path, remote_path: str, executable: bool = False) -> None:
    raw = local_path.read_bytes().replace(b"\r\n", b"\n")
    mode = "755" if executable else "644"
    cmd = f"docker exec -i {container} sh -c 'cat > {remote_path} && chmod {mode} {remote_path}'"
    ssh_run(cmd, stdin_bytes=raw)


def main() -> None:
    for node_name, (role, files) in NODES.items():
        container = f"GNS3.{node_name}.{PROJECT_ID}"
        print(f"=== Deploying DNS ({role}) -> {node_name} ===")
        ssh_run(f"docker exec {container} sh -c 'mkdir -p /lab/dns && chmod 755 /lab/dns'")
        for fname in files:
            push_file(container, DNS_DIR / role / fname, f"/lab/dns/{fname}", executable=fname.endswith(".sh"))

        # Configure persistent /lab/start-services.sh hook for /etc/resolv.conf + DNS startup
        boot_script = (
            "#!/bin/sh\n"
            "printf 'search emergency.test\\nnameserver 10.40.0.4\\n' > /etc/resolv.conf\n"
            "/bin/sh /lab/dns/dns-ctl.sh start >/tmp/dns-boot.log 2>&1 || true\n"
        ).encode("utf-8")
        ssh_run(
            f"docker exec -i {container} sh -c 'cat > /lab/start-services.sh && chmod 755 /lab/start-services.sh'",
            stdin_bytes=boot_script,
        )

        # Apply /etc/resolv.conf immediately and restart DNS cleanly
        out = ssh_run(
            f"docker exec {container} sh -c "
            "\"printf 'search emergency.test\\nnameserver 10.40.0.4\\n' > /etc/resolv.conf && "
            "/lab/dns/dns-ctl.sh restart && /lab/dns/dns-ctl.sh status\""
        )
        print(out.strip())

    # Verify /etc/hosts has no emergency.test cheat entries on any of the 3 hosts
    print("=== Checking /etc/hosts & /etc/resolv.conf ===")
    for node_name in NODES:
        container = f"GNS3.{node_name}.{PROJECT_ID}"
        out = ssh_run(
            f"docker exec {container} sh -c 'echo \"[{node_name}] resolv.conf:\"; cat /etc/resolv.conf; grep emergency /etc/hosts || echo \"  /etc/hosts clean (no emergency.test)\"'"
        )
        print(out.strip())


if __name__ == "__main__":
    main()
