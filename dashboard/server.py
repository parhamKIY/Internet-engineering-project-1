"""Local dashboard for the existing IE-P1 GNS3 project."""

import asyncio
from collections import deque
import contextlib
import fcntl
import ipaddress
import json
import os
import pty
import re
import signal
import struct
import termios
import time
from pathlib import Path

from aiohttp import BasicAuth, ClientSession, ClientTimeout, WSMsgType, web
from packets import PcapReader

API_BASE = os.environ.get("GNS3_API_BASE", "http://127.0.0.1:38100/v2").rstrip("/")
PROJECTS_ROOT = Path(os.environ.get("GNS3_PROJECTS_ROOT", "/opt/gns3/projects"))
PREFERRED_PROJECT = os.environ.get("GNS3_PROJECT", "").strip()
STATIC = Path(__file__).resolve().parent / "static"
PORT = int(os.environ.get("DASHBOARD_PORT", "38120"))
SERVICES = {"WebServer": 80, "EXTpc": 8080}


def load_auth():
    user = os.environ.get("GNS3_USER")
    password = os.environ.get("GNS3_PASS")
    if not (user and password):
        env_file = Path.home() / ".config/ie-p1-dashboard.env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    if k.strip() == "GNS3_USER":
                        user = v.strip()
                    elif k.strip() == "GNS3_PASS":
                        password = v.strip()
    return BasicAuth(user, password) if user and password else None


async def command(*args, timeout=5):
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError):
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    return process.returncode, output.decode(errors="replace")


def primary(node):
    addresses = [a for port in node.get("interfaces", []) for a in port.get("addresses", [])]
    return addresses[0].split("/")[0] if addresses else None


def telnet_naws(cols, rows):
    """Build RFC 1073 Telnet NAWS subnegotiation packet (escaping 0xff)."""
    cols = max(20, min(500, int(cols)))
    rows = max(5, min(200, int(rows)))
    payload = struct.pack("!HH", cols, rows).replace(b"\xff", b"\xff\xff")
    return b"\xff\xfa\x1f" + payload + b"\xff\xf0"


def telnet_strip(buffer, cols=120, rows=30):
    clean = bytearray()
    replies = bytearray()
    i = 0
    while i < len(buffer):
        if buffer[i] != 255:
            clean.append(buffer[i])
            i += 1
            continue
        if i + 1 >= len(buffer):
            break
        kind = buffer[i + 1]
        if kind == 255:
            clean.append(255)
            i += 2
        elif kind == 250:
            end = buffer.find(b"\xff\xf0", i + 2)
            if end < 0:
                break
            i = end + 2
        elif kind in (251, 252, 253, 254):
            if i + 2 >= len(buffer):
                break
            option = buffer[i + 2]
            if kind == 251:  # WILL -> DO ECHO(1), SUPPRESS_GO_AHEAD(3); DONT others
                replies.extend((255, 253 if option in (1, 3) else 254, option))
            elif kind == 253:  # DO -> WILL NAWS(31) + send size; WONT others
                if option == 31:
                    replies.extend((255, 251, 31))
                    replies.extend(telnet_naws(cols, rows))
                else:
                    replies.extend((255, 252, option))
            i += 3
        else:
            i += 2
    return bytes(clean), bytes(replies), buffer[i:]


class Dashboard:
    def __init__(self):
        self.project_id = PREFERRED_PROJECT
        self.root = PROJECTS_ROOT / self.project_id if self.project_id else PROJECTS_ROOT
        self.api = f"{API_BASE}/projects/{self.project_id}" if self.project_id else ""
        self.data = {"status": "connecting", "nodes": [], "links": [], "probes": [], "services": []}
        self.counters = {}
        self.vpcs = {}
        self.consoles = set()
        self.events = deque(maxlen=3500)
        self.sequence = 0
        self.owned = {}
        self.capture = None
        self.capture_stop = asyncio.Event()
        self.capture_summary = {"running": False, "links": 0, "errors": []}

    def container(self, node):
        return f"GNS3.{node['name']}.{self.project_id}"

    async def resolve_project(self):
        async with self.http.get(f"{API_BASE}/projects") as response:
            response.raise_for_status()
            projects = await response.json()
        chosen = None
        if PREFERRED_PROJECT:
            exact = next((p for p in projects if p.get("project_id") == PREFERRED_PROJECT), None)
            if exact and exact.get("status") == "opened":
                chosen = exact
        if chosen is None:
            opened = [p for p in projects if p.get("status") == "opened"]
            chosen = next((p for p in opened if re.match(r"IE-P[12]", p.get("name", ""), re.I)), None)
            if chosen is None and opened:
                chosen = opened[0]
        if chosen is None and PREFERRED_PROJECT:
            chosen = next((p for p in projects if p.get("project_id") == PREFERRED_PROJECT), None)
        if chosen is None:
            return None
        pid = chosen["project_id"]
        if pid != self.project_id:
            self.project_id = pid
            self.root = PROJECTS_ROOT / pid
            self.api = f"{API_BASE}/projects/{pid}"
            self.vpcs.clear()
            self.counters.clear()
        return chosen

    async def gns(self, path="", method="GET", body=None):
        if not self.api:
            await self.resolve_project()
        async with self.http.request(method, self.api + path, json=body) as response:
            response.raise_for_status()
            return await response.json()

    async def interface_data(self, node, connected):
        identity = node["node_id"]
        running = node["status"] == "started"
        ports = {p["name"]: {"name": p["name"], "state": connected.get((identity, p["name"]), "unlinked"),
                             "addresses": [], "rx": None, "tx": None} for p in node["ports"]}
        source = "topology"
        if node["node_type"] == "docker" and running:
            code, output = await command("docker", "exec", self.container(node), "ip", "-j", "-s", "addr")
            if code == 0:
                source = "live"
                now = time.monotonic()
                for iface in json.loads(output):
                    name = iface["ifname"]
                    if name == "lo":
                        continue
                    flags = set(iface["flags"])
                    port = ports.setdefault(name, {"name": name, "rx": None, "tx": None})
                    port.update({"state": "up" if {"UP", "LOWER_UP"} <= flags else "down",
                                 "addresses": [f"{a['local']}/{a['prefixlen']}" for a in iface["addr_info"]
                                               if a["family"] == "inet" or a.get("scope") == "global"],
                                 "mac": iface.get("address")})
                    stats = iface.get("stats64") or iface.get("stats") or {}
                    marker = (identity, name)
                    previous = self.counters.get(marker)
                    rx = stats.get("rx", {}).get("bytes", 0)
                    tx = stats.get("tx", {}).get("bytes", 0)
                    if previous:
                        elapsed = max(now - previous[0], 0.01)
                        port.update(rx=max(0, rx - previous[1]) * 8 / elapsed,
                                    tx=max(0, tx - previous[2]) * 8 / elapsed)
                    self.counters[marker] = (now, rx, tx)
        elif node["node_type"] == "vpcs" and ports:
            # Saved VPCS addressing is read without injecting keystrokes into a shared console.
            path = self.root / "project-files" / "vpcs" / identity / "startup.vpc"
            content = path.read_text(errors="replace") if path.is_file() else ""
            match = re.search(r"(?m)^ip[ \t]+(\S+)[ \t]+\S+[ \t]+(\d+)", content)
            if match and match[1] != "0.0.0.0":
                next(iter(ports.values()))["addresses"] = [f"{match[1]}/{match[2]}"]
                source = "saved"
            if running and identity in self.vpcs:
                address, mac = self.vpcs[identity]
                next(iter(ports.values())).update(addresses=[address] if address else [], mac=mac)
                source = "live"
        if not running:
            for port in ports.values():
                port["state"] = "off"
            if node["node_type"] == "docker":
                path = self.root / "project-files" / "docker" / identity / "etc/network/interfaces"
                if path.is_file():
                    for match in re.finditer(r"(?m)^iface (\S+) inet static\s*\n\s*address (\S+)\s*\n\s*netmask (\S+)", path.read_text()):
                        if match[1] in ports:
                            ports[match[1]]["addresses"] = [str(ipaddress.IPv4Interface(f"{match[2]}/{match[3]}"))]
                            source = "saved"
        fields = ("node_id", "name", "node_type", "status", "x", "y", "console", "console_type")
        return {**{key: node.get(key) for key in fields}, "interfaces": list(ports.values()), "source": source,
                "router": "router" in node.get("properties", {}).get("image", "")}

    async def sample(self):
        project = await self.resolve_project()
        if not project or project.get("status") != "opened":
            self.data = {"status": "closed", "nodes": [], "links": [], "probes": [], "services": []}
            self.vpcs.clear()
            self.counters.clear()
            return
        nodes, links = await asyncio.gather(self.gns("/nodes"), self.gns("/links"))
        connected = {(p["node_id"], p["label"]["text"]): "suspended" if l["suspend"] else "connected"
                     for l in links for p in l["nodes"]}
        results = await asyncio.gather(*(self.interface_data(n, connected) for n in nodes), return_exceptions=True)
        display = [result for result in results if isinstance(result, dict)]
        for n, result in zip(nodes, results):
            if not isinstance(result, dict):
                display.append({**n, "interfaces": [], "source": "unavailable", "router": bool(re.fullmatch(r"R\d+", n["name"]))})
        self.data = {**self.data, "status": "ready", "project": project["name"], "time": time.time(),
                     "nodes": display, "links": links}

    def node(self, identity):
        return next((n for n in self.data["nodes"] if n["node_id"] == identity), None)

    async def ping(self, node, address):
        _, output = await command("docker", "exec", "-e", "LC_ALL=C", self.container(node),
                                  "ping", "-n", "-c", "3", "-i", "0.3", "-W", "1", address, timeout=6)
        loss = re.search(r"([\d.]+)% packet loss", output)
        rtt = re.search(r"=\s*[\d.]+/([\d.]+)/", output)
        return {"loss": float(loss[1]) if loss else None, "rtt": float(rtt[1]) if rtt else None}

    async def probe(self):
        if self.capture or self.data["status"] != "ready":
            return
        nodes = self.data["nodes"]
        sources = [n for n in nodes if n["status"] == "started" and n["node_type"] == "docker" and primary(n)]
        source = next((n for n in sources if n["name"] == "HTTPclient"), sources[0] if sources else None)
        if not source:
            self.data.update(probes=[], services=[])
            return

        async def loss(node):
            info = await self.ping(source, primary(node))
            return {**info, "node": node["node_id"], "source": source["name"], "address": primary(node)}

        async def p2_services():
            by_name = {n["name"]: n for n in nodes if n["status"] == "started" and n["node_type"] == "docker"}
            web_n, h1_n, h2_n, r3_n = by_name.get("WebServer"), by_name.get("HTTPclient"), by_name.get("HTTPclientB"), by_name.get("R3")

            async def exec_in(node, sh_cmd, timeout=3.5):
                if not node:
                    return -1, ""
                try:
                    return await command("docker", "exec", self.container(node), "sh", "-c", sh_cmd, timeout=timeout)
                except Exception:
                    return -1, ""

            async def check_parent_dns():
                rc, out = await exec_in(
                    web_n,
                    "dig +time=1 +tries=1 +noall +answer @10.40.0.58 dispatch.emergency.test +norecurse 2>/dev/null",
                )
                cname = ""
                for ln in out.splitlines():
                    if "\tCNAME\t" in ln or " CNAME " in ln:
                        cname = ln.split()[-1].rstrip(".")
                        break
                ok = rc == 0 and bool(cname)
                return {
                    "name": "Parent DNS",
                    "port": 53,
                    "detail": f"WebServer · dispatch → {cname}" if ok else "WebServer (10.40.0.58:53) unreachable",
                    "badge": "Backup" if "hospital-b" in cname else ("UP" if ok else "DOWN"),
                    "kind": "warn" if "hospital-b" in cname else ("good" if ok else "bad"),
                    "ok": ok,
                }

            async def check_child_dns():
                rc, out = await exec_in(
                    h2_n,
                    "dig +time=1 +tries=1 +noall +answer @10.40.0.36 node.hospital-b.emergency.test +norecurse 2>/dev/null",
                )
                ok = rc == 0 and "10.40.0.36" in out
                return {
                    "name": "Child DNS",
                    "port": 53,
                    "detail": "HTTPclientB · hospital-b.emergency.test" if ok else "HTTPclientB (10.40.0.36:53) down",
                    "badge": "UP" if ok else "DOWN",
                    "kind": "good" if ok else "bad",
                    "ok": ok,
                }

            async def check_resolver():
                # Inspect Unbound passively via unbound-control so probing NEVER warms or perturbs DNS cache/TTL!
                rc, out = await exec_in(
                    h1_n,
                    "unbound-control -c /lab/dns/unbound.conf status >/dev/null 2>&1 || exit 1; "
                    "unbound-control -c /lab/dns/unbound.conf dump_cache 2>/dev/null | grep -E '^dispatch\\.emergency\\.test\\.' | head -n 2 || true",
                )
                ok = rc == 0
                cname_target, ttl_val = "", ""
                for ln in out.splitlines():
                    parts = ln.split()
                    if len(parts) >= 5 and parts[0].startswith("dispatch.") and parts[3] == "CNAME":
                        ttl_val = parts[1]
                        cname_target = parts[4].rstrip(".")
                        break
                is_mig = "hospital-b" in cname_target
                if ok and cname_target:
                    detail = f"dispatch → {cname_target} · TTL {ttl_val}s"
                    badge = "Migrated" if is_mig else "Cached"
                elif ok:
                    detail = "HTTPclient (10.40.0.4:53) · cold cache"
                    badge = "UP"
                else:
                    detail = "Unbound resolver (10.40.0.4:53) down"
                    badge = "DOWN"
                return {
                    "name": "DNS Resolver",
                    "port": 53,
                    "detail": detail,
                    "badge": badge,
                    "kind": "warn" if is_mig else ("good" if ok else "bad"),
                    "ok": ok,
                }

            async def check_tcp_incident():
                probe_cmd = (
                    "st=0; /lab/app/tcp-ctl.sh status >/dev/null 2>&1 && st=1; "
                    "cnt=$(sqlite3 /lab/app/state/incidents.db 'SELECT COUNT(*) FROM incidents;' 2>/dev/null || echo 0); "
                    "flt=''; [ -f /lab/app/state/fault_drop_before_ack ] && flt='DROP_ACK'; "
                    "[ -f /lab/app/state/fault_delay_ack ] && flt='DELAY_ACK'; "
                    "echo \"$st|$cnt|$flt\""
                )
                (_, w_out), (_, b_out) = await asyncio.gather(exec_in(web_n, probe_cmd), exec_in(h2_n, probe_cmd))
                def parse(s):
                    p = (s.strip().split("|") + ["0", "0", ""])[:3]
                    return p[0] == "1", p[1] or "0", p[2]
                w_up, w_cnt, w_flt = parse(w_out)
                b_up, b_cnt, b_flt = parse(b_out)
                if w_up and not b_up:
                    return {
                        "name": "TCP Incident",
                        "port": 9100,
                        "detail": f"WebServer (Primary) · {w_cnt} incidents" + (f" · Fault: {w_flt}" if w_flt else ""),
                        "badge": f"ARMED" if w_flt else "Primary",
                        "kind": "warn" if w_flt else "good",
                        "ok": True,
                    }
                if b_up and not w_up:
                    return {
                        "name": "TCP Incident",
                        "port": 9100,
                        "detail": f"HTTPclientB (Backup) · {b_cnt} incidents" + (f" · Fault: {b_flt}" if b_flt else ""),
                        "badge": "ARMED" if b_flt else "Backup",
                        "kind": "warn",
                        "ok": True,
                    }
                if w_up and b_up:
                    return {
                        "name": "TCP Incident",
                        "port": 9100,
                        "detail": f"BOTH WebServer ({w_cnt}) & HTTPclientB ({b_cnt}) running!",
                        "badge": "Split",
                        "kind": "warn",
                        "ok": True,
                    }
                return {
                    "name": "TCP Incident",
                    "port": 9100,
                    "detail": "No TCP server listening on WebServer or HTTPclientB",
                    "badge": "DOWN",
                    "kind": "bad",
                    "ok": False,
                }

            async def check_udp(label, node):
                cmd = (
                    "st=0; /lab/app/udp-ctl.sh status >/dev/null 2>&1 && st=1; "
                    "cnt=$(sqlite3 /lab/app/state/udp_receiver.db 'SELECT COUNT(*) FROM received_alerts;' 2>/dev/null || echo 0); "
                    "flt=''; [ -f /lab/app/state/udp_fault_drop_first_inst ] && flt='DROP_INST'; "
                    "[ -f /lab/app/state/udp_fault_drop_first_ack ] && flt='DROP_ACK'; "
                    "[ -f /lab/app/state/udp_fault_delay_ack ] && flt='DELAY_ACK'; "
                    "echo \"$st|$cnt|$flt\""
                )
                _, out = await exec_in(node, cmd)
                p = (out.strip().split("|") + ["0", "0", ""])[:3]
                up, cnt, flt = p[0] == "1", p[1] or "0", p[2]
                return {
                    "name": label,
                    "port": 9200,
                    "detail": (f"{node['name']} · {cnt} alerts" + (f" · Fault: {flt}" if flt else "")) if up else f"{node['name'] if node else label} stopped",
                    "badge": "ARMED" if (up and flt) else ("UP" if up else "DOWN"),
                    "kind": "warn" if (up and flt) else ("good" if up else "bad"),
                    "ok": up,
                }

            async def check_ext_dnat():
                rc, out = await exec_in(r3_n, "nft list chain ip nat PREROUTING 2>/dev/null")
                ok = rc == 0 and "198.51.100.1" in out and "10.40.0.58" in out
                return {
                    "name": "External DNAT",
                    "port": 9100,
                    "detail": "R3 · 198.51.100.1:9100 → 10.40.0.58:9100" if ok else "R3 DNAT rule not active",
                    "badge": "17.1 ON" if ok else "OFF",
                    "kind": "good" if ok else "bad",
                    "ok": ok,
                }

            return list(await asyncio.gather(
                check_parent_dns(),
                check_child_dns(),
                check_resolver(),
                check_tcp_incident(),
                check_udp("UDP Hospital A", h1_n),
                check_udp("UDP Hospital B", h2_n),
                check_ext_dnat(),
            ))

        targets = [n for n in nodes if n["status"] == "started" and n is not source and primary(n)]
        ping_results, svc_results = await asyncio.gather(
            asyncio.gather(*(loss(n) for n in targets), return_exceptions=True),
            p2_services(),
        )
        self.data.update(probes=[r for r in ping_results if isinstance(r, dict)],
                         services=[r for r in svc_results if isinstance(r, dict)],
                         probe_time=time.time())

    async def reset_lab(self):
        """Restore clean demo baseline across routers, DNS, TCP, UDP, and R3 firewall."""
        by_name = {n["name"]: n for n in self.data.get("nodes", []) if n["status"] == "started" and n["node_type"] == "docker"}
        steps = [
            ("R1", "ip link set eth0 up 2>/dev/null || true; ip link set eth1 up 2>/dev/null || true"),
            ("R2", "ip link set eth0 up 2>/dev/null || true; ip link set eth1 up 2>/dev/null || true"),
            ("R3", "ip link set eth0 up 2>/dev/null || true; ip link set eth1 up 2>/dev/null || true; nft -f /lab/saved-firewall.nft 2>/dev/null || true"),
            ("WebServer", "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh switch-to-primary >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh ttl-reset >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh neg-del negtest >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh clear-faults >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh start >/dev/null 2>&1 || true"),
            ("HTTPclientB", "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh clear-faults >/dev/null 2>&1 || true; /lab/app/tcp-ctl.sh stop >/dev/null 2>&1 || true; /lab/app/udp-ctl.sh clear-faults >/dev/null 2>&1 || true; /lab/app/udp-ctl.sh start >/dev/null 2>&1 || true"),
            ("HTTPclient", "/lab/dns/dns-ctl.sh start >/dev/null 2>&1 || true; /lab/dns/dns-ctl.sh flush >/dev/null 2>&1 || true; /lab/app/udp-ctl.sh clear-faults >/dev/null 2>&1 || true; /lab/app/udp-ctl.sh start >/dev/null 2>&1 || true"),
        ]
        done = []
        for name, cmd in steps:
            node = by_name.get(name)
            if node:
                await command("docker", "exec", self.container(node), "sh", "-c", cmd, timeout=10)
                done.append(name)
        await self.sample()
        await self.probe()
        return {"ok": True, "restored": done}

    async def loop(self, task, interval):
        while True:
            try:
                await task()
            except Exception as error:
                if task == self.sample:
                    self.data = {**self.data, "status": "unavailable", "error": str(error)}
            await asyncio.sleep(interval)

    async def begin_capture(self):
        if self.capture:
            return
        self.events.clear()
        self.owned.clear()
        self.capture_stop.clear()
        started = time.time()
        self.capture_summary = {"running": True, "links": 0, "errors": [], "started": started, "expires": started + 45}
        self.capture = asyncio.create_task(self.record())

    async def record(self):
        readers = {}
        errors = self.capture_summary["errors"]
        stop_at = time.monotonic() + 45
        try:
            links = await self.gns("/links")
            for link in links:
                if self.capture_stop.is_set():
                    break
                if link["suspend"] or link["capturing"]:
                    continue
                if any(not self.node(e["node_id"]) or self.node(e["node_id"])["status"] != "started" for e in link["nodes"]):
                    continue
                identity = link["link_id"]
                try:
                    value = await self.gns(f"/links/{identity}/start_capture", "POST",
                                           {"capture_file_name": f"dashboard-{int(time.time())}-{identity[:8]}.pcap"})
                    self.owned[identity] = value["capture_file_name"]
                    path = (self.root / "project-files" / "captures" / value["capture_file_name"]).resolve()
                    if not path.is_relative_to(self.root.resolve()):
                        raise ValueError("Capture path is outside the project")
                    readers[identity] = PcapReader(path)
                except Exception as error:
                    errors.append(f"{identity[:8]} · {error}")
            self.capture_summary["links"] = len(readers)
            while readers:
                for key, reader in list(readers.items()):
                    try:
                        for packet in reader.read():
                            self.sequence += 1
                            self.events.append({**packet, "id": self.sequence, "link": key})
                    except FileNotFoundError:
                        continue
                    except (ValueError, OSError) as error:
                        errors.append(f"{key[:8]} · {error}")
                        del readers[key]
                if time.monotonic() >= stop_at or self.capture_stop.is_set():
                    break
                await asyncio.sleep(0.35)
        finally:
            for identity, filename in self.owned.items():
                with contextlib.suppress(Exception):
                    latest = await self.gns(f"/links/{identity}")
                    if latest["capturing"] and latest["capture_file_name"] == filename:
                        await self.gns(f"/links/{identity}/stop_capture", "POST", {})
            self.owned.clear()
            self.capture_summary["running"] = False
            self.capture = None

    async def end_capture(self):
        if task := self.capture:
            self.capture_stop.set()
            await task

    async def context(self, app):
        async with ClientSession(timeout=ClientTimeout(total=5), auth=load_auth()) as http:
            self.http = http
            tasks = [asyncio.create_task(self.loop(self.sample, 3)), asyncio.create_task(self.loop(self.probe, 10))]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await self.end_capture()


lab = Dashboard()


@web.middleware
async def local_only(request, handler):
    hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    origins = {f"http://{host}" for host in hosts}
    origin = request.headers.get("Origin")
    if request.host not in hosts or (origin and origin not in origins):
        raise web.HTTPForbidden()
    if (request.method == "POST" or request.headers.get("Upgrade")) and origin not in origins:
        raise web.HTTPForbidden()
    response = await handler(request)
    if not response.prepared:
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self' ws:; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
    return response


async def index(request):
    return web.FileResponse(STATIC / "index.html")


async def status(request):
    return web.json_response(lab.data)


async def ping(request):
    data = await request.json()
    node, target = lab.node(data.get("source")), lab.node(data.get("target"))
    if not node or not target or node["node_type"] != "docker" or node["status"] != "started":
        raise web.HTTPBadRequest(text="Select a running Linux source and a lab device.")
    address = primary(target)
    if not address or target["status"] != "started":
        raise web.HTTPBadRequest(text="Target must have a running interface and an IPv4 address.")
    if ipaddress.ip_address(address).version != 4:
        raise web.HTTPBadRequest(text="This probe uses IPv4.")
    try:
        result = await lab.ping(node, address)
    except TimeoutError:
        result = {"loss": None, "rtt": None}
    return web.json_response({**result, "source": node["name"], "address": address, "target": target["name"]})


async def packet_list(request):
    try:
        after = int(request.query.get("after", 0))
    except ValueError:
        raise web.HTTPBadRequest()
    return web.json_response({**lab.capture_summary, "sequence": lab.sequence,
                              "events": sorted((e for e in lab.events if e["id"] > after), key=lambda e: (e["time"], e["id"]))})


async def capture(request):
    if request.match_info["action"] == "start":
        if lab.data["status"] != "ready":
            raise web.HTTPConflict(text="Open the GNS3 project first.")
        await lab.begin_capture()
    else:
        await lab.end_capture()
    return web.json_response(lab.capture_summary)


def _set_pty_winsize(fd, cols, rows):
    cols = max(20, min(500, int(cols)))
    rows = max(5, min(200, int(rows)))
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def _parse_resize(raw_bytes):
    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
        if payload.get("type") == "resize":
            return int(payload["cols"]), int(payload["rows"])
    except Exception:
        pass
    return None


async def _console_docker_pty(request, node, cols, rows):
    """Dedicated real Linux PTY via docker exec -it so readline/wrapping/arrows work flawlessly."""
    container_name = lab.container(node)
    master_fd, slave_fd = pty.openpty()
    _set_pty_winsize(master_fd, cols, rows)
    _set_pty_winsize(slave_fd, cols, rows)
    proc = None
    loop = asyncio.get_running_loop()
    reader_added = False
    try:
        proc = await asyncio.create_subprocess_exec(
            "docker", "exec", "-it",
            "-e", "TERM=xterm-256color",
            "-e", f"COLUMNS={cols}",
            "-e", f"LINES={rows}",
            container_name,
            "sh", "-c", "if command -v bash >/dev/null 2>&1; then exec bash -i; else exec sh -i; fi",
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            start_new_session=True,
        )
        os.close(slave_fd)
        slave_fd = -1
        os.set_blocking(master_fd, False)

        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=65536)
        await ws.prepare(request)

        out_queue = asyncio.Queue(maxsize=256)

        def on_pty_readable():
            try:
                data = os.read(master_fd, 8192)
                if not data:
                    out_queue.put_nowait(None)
                else:
                    out_queue.put_nowait(data)
            except OSError:
                out_queue.put_nowait(None)

        loop.add_reader(master_fd, on_pty_readable)
        reader_added = True

        async def pump_output():
            while True:
                chunk = await out_queue.get()
                if chunk is None:
                    break
                if ws.closed:
                    break
                await ws.send_bytes(chunk)
            if not ws.closed:
                await ws.close()

        bridge = asyncio.create_task(pump_output())
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    raw = msg.data.encode("utf-8")
                    # Write all bytes safely to non-blocking PTY master
                    view = memoryview(raw)
                    while len(view):
                        try:
                            written = os.write(master_fd, view)
                            view = view[written:]
                        except BlockingIOError:
                            await asyncio.sleep(0.005)
                elif msg.type == WSMsgType.BINARY:
                    size = _parse_resize(msg.data)
                    if size:
                        _set_pty_winsize(master_fd, size[0], size[1])
                        with contextlib.suppress(ProcessLookupError, PermissionError):
                            os.killpg(proc.pid, signal.SIGWINCH)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            bridge.cancel()
            await asyncio.gather(bridge, return_exceptions=True)
        return ws
    finally:
        if reader_added:
            with contextlib.suppress(Exception):
                loop.remove_reader(master_fd)
        if slave_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(slave_fd)
        with contextlib.suppress(OSError):
            os.close(master_fd)
        if proc and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=1.5)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                with contextlib.suppress(Exception):
                    await proc.wait()


async def console(request):
    ident = request.match_info["node"]
    node = lab.node(ident)
    if not node or node["status"] != "started" or node["console_type"] != "telnet":
        raise web.HTTPNotFound(text="The node console is unavailable.")
    try:
        cols = max(20, min(500, int(request.query.get("cols", 120))))
        rows = max(5, min(200, int(request.query.get("rows", 30))))
    except ValueError:
        cols, rows = 120, 30

    if node["node_type"] == "docker":
        return await _console_docker_pty(request, node, cols, rows)

    port = node["console"]
    if not isinstance(port, int) or not (5000 <= port <= 10000 or 25100 <= port <= 25199):
        raise web.HTTPBadRequest()
    if ident in lab.consoles:
        raise web.HTTPConflict(text="This node already has a dashboard console.")
    lab.consoles.add(ident)
    writer = None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 4)
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=65536)
        await ws.prepare(request)
        size_state = [cols, rows]

        async def receive():
            pending = b""
            last = b""
            while data := await reader.read(8192):
                clean, reply, pending = telnet_strip(pending + data, size_state[0], size_state[1])
                if reply:
                    writer.write(reply)
                    await writer.drain()
                if node["node_type"] == "vpcs" and clean:
                    last = (last + clean)[-2048:]
                    ip = re.search(rb"IP/MASK[ \t]*:[ \t]*(\S+)", last)
                    mac = re.search(rb"MAC[ \t]*:[ \t]*([0-9a-f:]{17})", last, re.I)
                    if ip and mac:
                        value = ip[1].decode()
                        lab.vpcs[ident] = (value if value != "0.0.0.0/0" else None, mac[1].decode())
                if clean:
                    await ws.send_bytes(clean)
            await ws.close()

        bridge = asyncio.create_task(receive())
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    writer.write(msg.data.encode().replace(b"\xff", b"\xff\xff"))
                    await writer.drain()
                elif msg.type == WSMsgType.BINARY:
                    size = _parse_resize(msg.data)
                    if size:
                        size_state[0], size_state[1] = size
                        writer.write(telnet_naws(size[0], size[1]))
                        await writer.drain()
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            bridge.cancel()
            await asyncio.gather(bridge, return_exceptions=True)
        return ws
    finally:
        if writer:
            writer.close()
        lab.consoles.discard(ident)


async def reset_lab_handler(request):
    if lab.data["status"] != "ready":
        raise web.HTTPConflict(text="Open the GNS3 project first.")
    result = await lab.reset_lab()
    return web.json_response(result)


app = web.Application(middlewares=[local_only], client_max_size=4096)
app.cleanup_ctx.append(lab.context)
app.add_routes([
    web.get("/", index), web.get("/api/status", status), web.post("/api/ping", ping),
    web.get("/api/packets", packet_list), web.post(r"/api/capture/{action:start|stop}", capture),
    web.post("/api/reset-lab", reset_lab_handler),
    web.get("/ws/{node}", console),
])
app.router.add_static("/assets", STATIC)
if __name__ == "__main__":
    web.run_app(app, host="127.0.0.1", port=PORT, access_log=None)

