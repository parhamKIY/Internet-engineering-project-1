"use strict";

const themeKey = "mednet-color-scheme";
const schemeMeta = document.querySelector('meta[name="color-scheme"]');
const systemDark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;

function readStoredScheme() {
  try {
    const v = localStorage.getItem(themeKey);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

function effectiveScheme() {
  const c = schemeMeta?.content;
  if (c === "light" || c === "dark") return c;
  return readStoredScheme() ?? (systemDark() ? "dark" : "light");
}

function applyScheme(value) {
  if (schemeMeta) schemeMeta.content = value ?? "light dark";
}

applyScheme(readStoredScheme());

const $ = id => document.getElementById(id);
const h = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const isUp = n => n?.status === "started";
const allIPs = n => [...new Set((n?.interfaces || []).flatMap(p => p.addresses || []))];
const nodeById = id => state.nodes.find(n => n.node_id === id);
const edgeById = id => state.links.find(l => l.link_id === id);
const sections = {overview:"Live Map",packets:"Packet Flow",terminal:"Node Shell"};
const portLabels = {up:"Up",down:"Down",connected:"Connected",unlinked:"Unlinked",suspended:"Suspended",off:"Offline"};
const sourceLabels = {live:"Live",saved:"Saved",topology:"Topology",unavailable:"Unavailable"};
const lastGraph = new Map();
let state = {nodes:[],links:[],probes:[],services:[]};
let screen = "overview", selected = null, statusBusy = false;

function role(n) {
  if (n.router) return ["router","Router","R"];
  if (n.node_type === "ethernet_switch") return ["switch","Switch","SW"];
  if (["WebServer","EXTpc"].includes(n.name)) return ["server","Server","SRV"];
  return ["host",n.node_type === "vpcs" ? "VPCS" : "Linux", n.node_type === "vpcs" ? "PC" : "LNX"];
}

function chip(label, kind="") {
  return '<span class="chip '+kind+'">'+h(label)+'</span>';
}

function empty(label) {
  return '<p class="empty">'+h(label)+'</p>';
}

async function api(url, body) {
  const response = await fetch(url, body === undefined ? {} : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function notice(message) {
  $("notice").textContent = message || "";
  $("notice").hidden = !message;
}

function options(element, nodes, preferred) {
  const signature = nodes.map(n => n.node_id+n.name).join("|");
  if (element.dataset.options === signature) return;
  const value = element.value;
  element.replaceChildren(...nodes.map(n => new Option(n.name,n.node_id)));
  element.dataset.options = signature;
  if (nodes.some(n => n.node_id === value)) element.value = value;
  else if (preferred) element.value = nodes.find(n => n.name === preferred)?.node_id || element.value;
}

function show(name) {
  screen = name;
  for (const key of Object.keys(sections)) $(key).hidden = key !== name;
  for (const button of document.querySelectorAll(".nav")) {
    const active = button.dataset.screen === name;
    button.classList.toggle("active",active);
    if (active) button.setAttribute("aria-current","page"); else button.removeAttribute("aria-current");
  }
  if (name === "terminal") {
    renderGuide();
    requestAnimationFrame(() => fitter?.fit());
  } else if (name === "packets") {
    drawPackets();
    fetchPackets();
  } else {
    renderOverview();
  }
}

function pick(id) {
  selected = id;
  if (screen === "packets") graph("packet-topology",trace); else renderOverview();
}

async function update() {
  if (statusBusy) return;
  statusBusy = true;
  try {
    state = await api("/api/status");
    if (!nodeById(selected)) selected = state.nodes.find(n => n.router)?.node_id || state.nodes[0]?.node_id;
    const ready = state.status === "ready";
    $("connection").textContent = ready ? "Connected" : "Waiting";
    $("side-dot").className = ready ? "dot green" : "dot amber";
    $("project").textContent = state.project || "GNS3";
    $("sample-time").textContent = state.time ? new Date(state.time*1000).toLocaleTimeString("en-GB") : "—";
    notice(ready ? "" : state.status === "closed"
      ? "Open the project in GNS3 to see live nodes."
      : "Waiting for GNS3 server. Run Start-Lab.cmd first.");
    const running = state.nodes.filter(n => isUp(n) && allIPs(n).length);
    options($("probe-source"),running.filter(n => n.node_type === "docker"),"HTTPclient");
    options($("probe-target"),running,"WebServer");
    options($("console-node"),state.nodes,"R1");
    if (screen === "overview") renderOverview();
    if (screen === "terminal") renderGuide();
    if (screen === "packets") drawPackets();
  } catch (_) {
    $("connection").textContent = "Disconnected";
    $("side-dot").className = "dot amber";
    notice("Dashboard connection lost. Re-run Start-Dashboard.cmd.");
  } finally { statusBusy = false; }
}

function renderOverview() {
  const routers = state.nodes.filter(n => n.router);
  const startedCount = state.nodes.filter(isUp).length;
  $("routers").textContent = routers.length ? routers.filter(isUp).length+" / "+routers.length : "—";
  $("router-note").textContent = state.nodes.length ? startedCount+" / "+state.nodes.length+" nodes online" : "Waiting…";

  const services = state.services || [];
  const okCount = services.filter(s => s.ok).length;
  $("services-ok").textContent = services.length ? okCount+" / "+services.length : "—";
  $("services-note").textContent = services.length
    ? (okCount === services.length ? "All P2 services healthy" : "Check DNS / TCP / UDP")
    : "DNS · TCP · UDP";

  const losses = state.probes.filter(p => p.loss != null);
  $("loss").textContent = losses.length ? (losses.reduce((sum,b) => sum+b.loss,0)/losses.length).toFixed(0)+"%" : "—";
  $("loss-note").textContent = losses.length ? losses.length+" hosts · "+losses[0].source : "ICMP sample";

  $("graph-count").textContent = state.links.length+" links";
  graph("topology"); detail(); inventory();

  $("service-list").innerHTML = services.length ? services.map(s =>
    '<div class="service-item"><div dir="ltr"><strong>'+h(s.name)+'</strong><small>'+
    h(s.detail || "")+'</small></div>'+
    chip(s.badge || (s.ok ? "UP" : "DOWN"), s.kind || (s.ok ? "good" : "bad"))+'</div>'
  ).join("") : empty("Probing DNS, TCP (:9100), UDP (:9200), and R3 DNAT…");
}

function portsHTML(n) {
  return (n.interfaces || []).map(p => '<div class="port"><div><strong>'+h(p.name)+'</strong>'+
    chip(portLabels[p.state] || p.state,["up","connected"].includes(p.state) ? "good" : ["down","suspended"].includes(p.state) ? "bad" : "")+
    '</div><code>'+h(p.addresses?.join(" · ") || "—")+'</code></div>').join("");
}

function detail() {
  const n = nodeById(selected);
  if (!n) {
    $("node-detail").innerHTML = empty("Select a node on the map.");
    return;
  }
  const probe = state.probes.find(p => p.node === n.node_id);
  $("node-detail").innerHTML = '<div class="node-heading"><div><h3 dir="ltr">'+h(n.name)+'</h3><p>'+role(n)[1]+
    '</p></div>'+chip(isUp(n) ? "Online" : "Offline",isUp(n) ? "good" : "")+'</div><div class="detail-meta"><span>'+
    h(sourceLabels[n.source] || "")+(probe?.loss != null ? " · Loss "+h(probe.loss)+"%" : "")+'</span>'+
    '<button class="button mini" data-console="'+h(n.node_id)+'">'+(n.console_type === "none" ? "Ports" : "Open Shell")+
    '</button></div><div class="ports">'+(portsHTML(n) || empty("No interfaces."))+'</div>';
}

function inventory() {
  const search = $("node-search").value.trim().toLowerCase();
  const nodes = state.nodes.filter(n => [n.name,...allIPs(n)].some(v => v.toLowerCase().includes(search)));
  $("node-rows").innerHTML = nodes.map(n => {
    const sample = state.probes.find(p => p.node === n.node_id);
    return '<tr><td><button class="table-device" data-pick="'+h(n.node_id)+'">'+h(n.name)+'</button><span class="cell-type">'+role(n)[1]+
      '</span></td><td>'+chip(isUp(n) ? "Online" : "Offline",isUp(n) ? "good" : "")+'</td><td><code>'+
      h(allIPs(n).join(" · ") || "—")+'</code></td><td><code>'+(sample?.loss == null ? "—" : h(sample.loss)+"%")+
      '</code></td><td><button class="button mini" data-console="'+h(n.node_id)+'">'+(n.console_type === "none" ? "Ports" : "Shell")+'</button></td></tr>';
  }).join("") || '<tr><td colspan="5" class="empty">No matching nodes.</td></tr>';
}

function canvas2d(canvas,width,height) {
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.max(1,width*scale);
  canvas.height = Math.max(1,height*scale);
  const ctx = canvas.getContext("2d");
  ctx.scale(scale,scale);
  return ctx;
}

function graph(id, focus=[]) {
  const el = $(id), width = el.clientWidth, height = el.clientHeight;
  if (!width || !height) return;
  const nodes = state.nodes;
  const signature = JSON.stringify([nodes.map(n => [n.node_id,n.name,n.status,n.x,n.y]),selected]);
  if (lastGraph.get(id) !== signature) {
    el.innerHTML = '<canvas></canvas>'+(nodes.length ? nodes.map(n => {
      const [kind,label,icon] = role(n);
      return '<button class="graph-node '+kind+(isUp(n) ? "" : " offline")+(selected === n.node_id ? " active" : "")+
        '" data-pick="'+h(n.node_id)+'" title="'+h(n.name+" · "+label)+'"><span class="graph-symbol">'+icon+
        '<i class="dot '+(isUp(n) ? "green" : "")+'"></i></span><span class="graph-name">'+h(n.name)+'</span></button>';
    }).join("") : '<div class="graph-empty">Waiting for topology</div>');
    lastGraph.set(id,signature);
  }
  const ctx = canvas2d(el.querySelector("canvas"),width,height);
  if (!nodes.length) return;
  const style = getComputedStyle(el);
  const color = name => style.getPropertyValue("--" + name).trim();
  const xs = nodes.map(n => n.x ?? 0), ys = nodes.map(n => n.y ?? 0);
  const dx = Math.max(...xs)-Math.min(...xs) || 1, dy = Math.max(...ys)-Math.min(...ys) || 1;
  const padding = width < 430 ? 27 : 48;
  const positions = new Map(nodes.map((n,i) => [n.node_id,{
    x:padding+(xs[i]-Math.min(...xs))/dx*(width-padding*2),
    y:35+(ys[i]-Math.min(...ys))/dy*(height-74),
  }]));
  el.querySelectorAll(".graph-node").forEach(button => {
    const p = positions.get(button.dataset.pick);
    button.style.left = p.x+"px"; button.style.top = p.y+"px";
  });
  const highlighted = new Map(focus.map((e, i) => [e.link,{...e,step:i+1}]));
  const markers = [];
  for (const link of state.links) {
    const a = positions.get(link.nodes[0].node_id), b = positions.get(link.nodes[1].node_id);
    if (!a || !b) continue;
    const active = highlighted.get(link.link_id);
    const down = link.suspend || link.nodes.some(e => {
      const n = nodeById(e.node_id);
      return !isUp(n) || n.interfaces?.find(p => p.name === e.label?.text)?.state === "down";
    });
    ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y);
    const emphasized = active?.id === inspectedFrame;
    ctx.strokeStyle = color(active ? (emphasized ? "trace-selected" : "trace-link") : (down ? "link-down" : "link-normal"));
    ctx.lineWidth = active ? emphasized ? 4 : 2.6 : 1.4; ctx.setLineDash(down && !active ? [4,5] : []); ctx.stroke();
    if (active) {
      const start = positions.get(active.from) || a, end = positions.get(active.to) || b;
      const dx = end.x - start.x, dy = end.y - start.y;
      const length = Math.hypot(dx,dy) || 1;
      const offset = length < 65 ? 24 : 13;
      markers.push({x:(start.x+end.x)/2-dy*offset/length,
        y:(start.y+end.y)/2+dx*offset/length,active,emphasized});
    }
    if (active?.from) {
      const s = positions.get(active.from), e = positions.get(active.to);
      if (!s || !e) continue;
      const x = (s.x+e.x)/2, y = (s.y+e.y)/2, angle = Math.atan2(e.y-s.y,e.x-s.x);
      ctx.beginPath(); ctx.moveTo(x+7*Math.cos(angle),y+7*Math.sin(angle));
      for (const offset of [2.55,-2.55]) ctx.lineTo(x+9*Math.cos(angle+offset),y+9*Math.sin(angle+offset));
      ctx.closePath(); ctx.fillStyle=color("trace-arrow"); ctx.fill();
    }
  }
  for (const {x,y,active,emphasized} of markers) {
    ctx.beginPath(); ctx.arc(x,y,9,0,Math.PI*2);
    ctx.fillStyle = color(emphasized ? "trace-badge-selected" : "trace-badge"); ctx.fill();
    ctx.strokeStyle = color("trace-badge-outline"); ctx.lineWidth=1.4; ctx.stroke();
    ctx.font = "bold 10px Segoe UI"; ctx.fillStyle = "#ffffff";
    ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(active.step,x,y);
  }
}

document.addEventListener("DOMContentLoaded",() => {
  document.querySelectorAll(".nav").forEach(button => {
    button.setAttribute("aria-label",sections[button.dataset.screen]);
    button.onclick = () => show(button.dataset.screen);
  });
  const toggle = $("theme-toggle");
  function redrawCanvases() {
    if (screen === "overview") graph("topology");
    else if (screen === "packets") graph("packet-topology", trace);
  }
  function labelTheme() {
    const dark = effectiveScheme() === "dark";
    toggle.setAttribute("aria-pressed", String(dark));
    toggle.title = dark ? "Switch to light theme" : "Switch to dark theme";
    toggle.textContent = dark ? "☀ Light" : "☾ Dark";
  }
  labelTheme();
  toggle.onclick = () => {
    const target = effectiveScheme() === "dark" ? "light" : "dark";
    const sys = systemDark() ? "dark" : "light";
    try {
      if (target === sys) localStorage.removeItem(themeKey);
      else localStorage.setItem(themeKey, target);
    } catch {
      // Apply theme in memory even if storage is unavailable.
    }
    applyScheme(target === sys ? null : target);
    labelTheme();
    redrawCanvases();
  };
  window.addEventListener("storage", event => {
    if (event.key === themeKey) {
      applyScheme(readStoredScheme());
      labelTheme();
      redrawCanvases();
    }
  });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    labelTheme();
    redrawCanvases();
  });
  $("refresh").onclick=update;
  $("node-search").oninput=inventory;
  const resetBtn = $("reset-lab-btn"), resetDlg = $("reset-dialog");
  if (resetBtn && resetDlg) {
    resetBtn.onclick = () => resetDlg.showModal();
    resetDlg.addEventListener("click", ev => {
      if (ev.target === resetDlg) resetDlg.close("cancel");
    });
    resetDlg.addEventListener("close", async () => {
      if (resetDlg.returnValue !== "confirm") return;
      resetBtn.disabled = true;
      resetBtn.textContent = "Resetting…";
      try {
        const res = await api("/api/reset-lab", {});
        notice("Lab baseline restored (" + (res.restored || []).join(", ") + ").");
        await update();
        setTimeout(() => notice(""), 4500);
      } catch (err) {
        notice("Reset failed: " + err.message);
      } finally {
        resetBtn.disabled = false;
        resetBtn.textContent = "↺ Reset Lab";
      }
    });
  }
  document.addEventListener("click", event => {
    const pickButton=event.target.closest("[data-pick]"), terminalButton=event.target.closest("[data-console]");
    if (pickButton) pick(pickButton.dataset.pick);
    if (terminalButton) openConsole(terminalButton.dataset.console);
  });
  const resize=new ResizeObserver(() => {
    if (screen === "overview") graph("topology");
    if (screen === "packets") graph("packet-topology",trace);
  });
  for (const id of ["topology","packet-topology"]) resize.observe($(id));
  update();
  setInterval(update,3000);
  setInterval(fetchPackets,900);
});
