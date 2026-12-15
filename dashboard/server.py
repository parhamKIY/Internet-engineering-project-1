"""Local dashboard for the existing IE-P1 GNS3 project."""

import asyncio
from collections import deque
import contextlib
import ipaddress
import json
import os
import re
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


def telnet_strip(buffer):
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
            if kind == 251:
                replies.extend((255, 253 if option in (1, 3) else 254, option))
            elif kind == 253:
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

        async def service(server, client):
            address, port = primary(server), SERVICES[server["name"]]
            code, raw = await command("docker", "exec", self.container(client), "curl", "-sS", "--max-time", "3",
                                      "-o", "/dev/null", "-w", "%{http_code} %{time_total}", f"http://{address}:{port}/")
            parts = raw.split()
            return {"name": server["name"], "address": address, "port": port, "source": client["name"],
                    "ok": code == 0 and parts[0].startswith("2"),
                    "http": parts[0] if code == 0 else None,
                    "ms": round(float(parts[1]) * 1000) if code == 0 else None}

        clients = [n for n in sources if n["name"] in ("HTTPclient", "HTTPclientB")] or [source]
        targets = [n for n in nodes if n["status"] == "started" and n is not source and primary(n)]
        checks = await asyncio.gather(*(loss(n) for n in targets),
                                      *(service(n, c) for n in targets if n["name"] in SERVICES for c in clients),
                                      return_exceptions=True)
        self.data.update(probes=[r for r in checks[:len(targets)] if isinstance(r, dict)],
                         services=[r for r in checks[len(targets):] if isinstance(r, dict)],
                         probe_time=time.time())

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


async def console(request):
    ident = request.match_info["node"]
    node = lab.node(ident)
    if not node or node["status"] != "started" or node["console_type"] != "telnet":
        raise web.HTTPNotFound(text="The node console is unavailable.")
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

        async def receive():
            pending = b""
            last = b""
            while data := await reader.read(8192):
                clean, reply, pending = telnet_strip(pending + data)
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


app = web.Application(middlewares=[local_only], client_max_size=4096)
app.cleanup_ctx.append(lab.context)
app.add_routes([
    web.get("/", index), web.get("/api/status", status), web.post("/api/ping", ping),
    web.get("/api/packets", packet_list), web.post(r"/api/capture/{action:start|stop}", capture),
    web.get("/ws/{node}", console),
])
app.router.add_static("/assets", STATIC)
if __name__ == "__main__":
    web.run_app(app, host="127.0.0.1", port=PORT, access_log=None)

