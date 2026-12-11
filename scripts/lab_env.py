"""Auto-discover GNS3 VM SSH target and active GNS3 Project ID on any machine."""

from __future__ import annotations

import os
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _read_lab_config() -> dict[str, str]:
    vals: dict[str, str] = {}
    cfg = ROOT / "lab-config.cmd"
    if cfg.is_file():
        for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r'^\s*set\s+"?([A-Za-z0-9_]+)=([^"]*)"?\s*$', line, re.I)
            if m:
                vals[m.group(1).upper()] = m.group(2).strip()
    return vals


def resolve_lab_env() -> tuple[str, str]:
    """Return (ssh_target, project_id) using lab-config.cmd + live Docker auto-discovery."""
    cfg = _read_lab_config()
    vm_ip = os.environ.get("GNS3_VM_IP") or cfg.get("GNS3_VM_IP") or "192.168.86.128"
    vm_user = os.environ.get("GNS3_VM_USER") or cfg.get("GNS3_VM_USER") or "gns3"
    ssh_target = f"{vm_user}@{vm_ip}"

    pid = os.environ.get("GNS3_PROJECT", "").strip()
    if not pid:
        # Auto-detect the live Project UUID straight from running GNS3 Docker containers!
        try:
            res = subprocess.run(
                [
                    "ssh", "-n", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                    ssh_target, "docker ps --format '{{.Names}}'",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=12,
            )
            if res.returncode == 0:
                for name in res.stdout.splitlines():
                    m = re.match(r"^GNS3\.WebServer\.([0-9a-fA-F-]{36})$", name.strip())
                    if m:
                        pid = m.group(1)
                        break
        except Exception:
            pass

    if not pid:
        pid = "30f952ba-b6bf-48a1-b4a3-ed3555a81f97"

    return ssh_target, pid
