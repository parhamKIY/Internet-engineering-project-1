"use strict";

let captured = [], sequence = 0, captureInfo = {}, activeFrame = null, inspectedFrame = null;
let trace = [], packetBusy = false, captureBusy = false, captureRevision = 0;
let term = null, fitter = null, session = null, queuedCommand = null, pasteTimer = null, resizeTimer = null;

const bytes = value => value == null ? null : value + " B";
const clock = (time, decimals = 3) => new Date(time * 1000).toLocaleTimeString("en-GB",
  {hour12:false, hour:"2-digit", minute:"2-digit", second:"2-digit", fractionalSecondDigits:decimals});
const endpoint = (ip, port) => port == null ? ip : ip + ":" + port;
const elapsed = (time, start) => "+" + Math.max(0,(time - start) * 1000).toFixed(3) + " ms";

function orient(frame) {
  const link = edgeById(frame.link);
  if (!link || link.nodes.length !== 2) return {};
  const known = mac => link.nodes.filter(e => nodeById(e.node_id)?.interfaces?.some(p => p.mac === mac));
  const sources = known(frame.src_mac), destinations = known(frame.dst_mac);
  const sent = sources.length === 1 ? sources[0] : null;
  const received = destinations.length === 1 ? destinations[0] : null;
  if (sent && received && sent.node_id === received.node_id) return {};
  if (sent) return {from:sent.node_id, to:link.nodes.find(e => e !== sent).node_id};
  if (received) return {from:link.nodes.find(e => e !== received).node_id, to:received.node_id};
  return {};
}

function linkEnds(id, from) {
  const ends = edgeById(id)?.nodes || [];
  return from && ends[1]?.node_id === from ? [...ends].reverse() : ends;
}

function endName(end, includePort = false) {
  const name = nodeById(end.node_id)?.name || end.node_id.slice(0,8);
  const port = end.label?.text;
  return includePort && port ? name + " / " + port : name;
}

function linkName(id) {
  return linkEnds(id).map(end => endName(end)).join(" ↔ ") || id.slice(0,8);
}

function matchTrace(frame, frames = captured) {
  const nearest = new Map([[frame.link, frame]]);
  for (const other of frames) {
    if (other.key !== frame.key || Math.abs(other.time - frame.time) >= 0.18) continue;
    const current = nearest.get(other.link);
    if (!current || Math.abs(other.time - frame.time) < Math.abs(current.time - frame.time)) nearest.set(other.link, other);
  }
  return [...nearest.values()].sort((a,b) => a.time - b.time || a.id - b.id).map(e => ({...e, ...orient(e)}));
}

function changes(frame, previous) {
  if (!previous) return [];
  const edits = [];
  if (frame.ttl != null && previous.ttl != null && frame.ttl !== previous.ttl)
    edits.push(["TTL", previous.ttl, frame.ttl]);
  for (const [label,key,port] of [["Source","src","src_port"],["Destination","dst","dst_port"]]) {
    const before = endpoint(previous[key],previous.transport?.[port]);
    const after = endpoint(frame[key],frame.transport?.[port]);
    if (before !== after) edits.push([label,before,after]);
  }
  if (frame.src_mac !== previous.src_mac || frame.dst_mac !== previous.dst_mac)
    edits.push(["Ethernet addresses",previous.src_mac+" → "+previous.dst_mac,frame.src_mac+" → "+frame.dst_mac]);
  if (frame.vlan !== previous.vlan) edits.push(["VLAN",previous.vlan ?? "Untagged",frame.vlan ?? "Untagged"]);
  return edits;
}

function fields(title, rows) {
  const values = rows.filter(([,v]) => v !== undefined && v !== null);
  if (!values.length) return "";
  return '<section class="field-group"><h3>'+h(title)+'</h3><dl>'+values.map(([label,value]) =>
    '<div><dt>'+h(label)+'</dt><dd>'+h(value)+'</dd></div>').join("")+'</dl></section>';
}

function inspector(frame, previous, first) {
  const ip = frame.ipv4, t = frame.transport || {}, app = frame.application || {};
  const ends = linkEnds(frame.link,frame.from);
  const pathLabel = ends.map(e => endName(e,true)).join(frame.from ? " → " : " ↔ ");
  const summary = fields("Selected frame", [
    ["Link / interfaces",pathLabel || frame.link.slice(0,8)], ["Local timestamp",clock(frame.time)],
    ["From first observation",elapsed(frame.time,first.time)], ["Wire length",bytes(frame.bytes)],
    ["Captured length",bytes(frame.captured_bytes)], ["Summary",frame.detail || null],
  ]);
  const edits = changes(frame,previous);
  const deltas = previous ? fields("Changes since previous link", edits.length ?
    edits.map(([label,before,after]) => [label,before+" → "+after]) : [["Header changes","None observed"]]) : "";
  const layer2 = fields("Ethernet", [["Source MAC", frame.src_mac],["Destination MAC",frame.dst_mac],
    ["VLAN",frame.vlan ?? "Untagged"]]);
  const layer3 = ip ? fields("IPv4", [
    ["Source IP",frame.src],["Destination IP",frame.dst],["TTL",frame.ttl],
    ["Identification",ip.id+" (0x"+ip.id.toString(16).padStart(4,"0")+")"],
    ["Header / packet length",bytes(ip.header_bytes)+" / "+bytes(ip.packet_bytes)],["Protocol number",ip.protocol],
    ["Flags",ip.flags.join(", ") || "None"],["Fragment offset",bytes(ip.fragment_offset)],["DSCP / ECN",ip.dscp+" / "+ip.ecn],
  ]) : "";
  const transport = fields(({HTTP:"TCP",INCIDENT:"TCP",RIP:"UDP",DNS:"UDP",ALERT:"UDP"})[frame.protocol] || frame.protocol, [
    ["Source IP",frame.protocol === "ARP" ? frame.src : null],["Target IP",frame.protocol === "ARP" ? frame.dst : null],
    ["Opcode",t.opcode],["Sender MAC",t.sender_mac],["Target MAC",t.target_mac],
    ["Source port",t.src_port],["Destination port",t.dst_port],["Flags",t.flags?.join(", ") || (t.flags ? "None" : null)],
    ["Sequence",t.seq ?? t.sequence],["Acknowledgment",t.ack],["Window",t.window],
    ["Type",t.type],["Code",t.code],["Echo identifier",t.identifier],
    ["Checksum",t.checksum == null ? null : "0x"+t.checksum.toString(16).padStart(4,"0")],
    ["UDP length",bytes(t.length)],["Header length",bytes(t.header_bytes)],["Captured payload",bytes(t.payload_bytes)],
  ]);
  const application = fields(frame.protocol, [["Method",app.method],["Path",app.path],["Status code",app.status],
    ["Version",app.version],["Command",app.command],["Route entries captured",app.entries],
    ["DNS Transaction",app.txid],["DNS Kind",app.kind],["Query Name",app.qname],["RCODE",app.rcode],
    ["Authoritative (AA)",app.authoritative == null ? null : (app.authoritative ? "Yes" : "No")],
    ["Answers / Auth / Add",app.answers == null ? null : app.answers+" / "+app.authorities+" / "+app.additionals],
    ["Message Type",app.type],["Operation",app.operation],["Request ID",app.request_id],
    ["Alert ID",app.alert_id],["Incident ID",app.incident_id],["Attempt",app.attempt],
    ["Destination",app.destination],["Receiver",app.receiver],
    ["Duplicate",app.duplicate == null ? null : (app.duplicate ? "Yes" : "No")],
    ["Error Code",app.error_code],["Frames in segment",app.frames_in_segment],["Summary / Message",app.message]]);
  return summary+deltas+layer2+layer3+transport+application;
}

function renderTrace() {
  const frame = captured.find(e => e.id === activeFrame);
  trace = frame ? matchTrace(frame) : [];
  if (!trace.some(e => e.id === inspectedFrame)) inspectedFrame = frame?.id ?? null;
  const first = trace[0];
  $("path-count").textContent = trace.length === 1 ? "1 link" : trace.length+" links";
  const span = first ? ((trace.at(-1).time - first.time) * 1000).toFixed(3) : "";
  $("path-summary").textContent = first
    ? first.protocol+" · "+first.src+" → "+first.dst+" · "+span+" ms between first and last observation"
    : "Select an observation to highlight matching frames.";
  const badge = $("frame-badge"), hops = $("packet-hops"), details = $("packet-fields");
  badge.hidden = !frame;
  badge.textContent = frame ? "#"+frame.id : "";
  const mark = trace.map(e => [e.id,e.from,e.to]).join("|") + ":"+inspectedFrame;
  if (hops.dataset.rendered !== mark) {
    hops.dataset.rendered = mark;
    hops.innerHTML = trace.length ? '<h3>Link timeline</h3><p class="timeline-note">Ordered by capture time. ↔ marks links where direction could not be inferred.</p>'+trace.map((e,i) => {
      const from = nodeById(e.from)?.name, to = nodeById(e.to)?.name, selected = e.id === inspectedFrame;
      return '<button type="button" class="hop'+(selected ? " picked" : "")+'" aria-pressed="'+selected+'" data-hop="'+e.id+'"><b>'+(i+1)+
        '</b><span><strong>'+h(from && to ? from+" → "+to : linkName(e.link))+'</strong><small>'+
        h(elapsed(e.time,first.time)+(e.ttl == null ? "" : " · TTL "+e.ttl)+" · "+bytes(e.bytes))+'</small></span></button>';
    }).join("") : empty("Start a capture, then select a frame to inspect its route and headers.");
    const i = trace.findIndex(e => e.id === inspectedFrame);
    details.innerHTML = i < 0 ? "" : inspector(trace[i],trace[i-1],first);
  }
  graph("packet-topology",trace);
}

function drawPackets() {
  const filter = $("protocol").value, query = $("packet-search").value.trim().toLowerCase();
  const rows = captured.filter(e => (filter === "all" || filter === e.protocol ||
    (filter === "TCP" && (e.protocol === "HTTP" || e.protocol === "INCIDENT")) ||
    (filter === "UDP" && (e.protocol === "RIP" || e.protocol === "DNS" || e.protocol === "ALERT"))) &&
    [e.src,e.dst,e.protocol,e.detail,linkName(e.link),e.src_mac,e.dst_mac,e.transport?.src_port,e.transport?.dst_port,
      e.transport?.flags?.join(" "),e.application?.status].some(v => String(v ?? "").toLowerCase().includes(query)))
    .sort((a,b) => b.time-a.time || b.id-a.id);
  const displayed = rows.slice(0,200);
  $("packet-count").textContent = displayed.length+" shown · "+rows.length+" matching · "+captured.length+" captured";
  const target = $("packet-rows");
  const signature = displayed.map(e => e.id).join(",")+":"+activeFrame;
  if (target.dataset.rendered !== signature) {
    const focused = target.contains(document.activeElement) ? document.activeElement.closest("[data-frame]")?.dataset.frame : null;
    target.dataset.rendered = signature;
    target.innerHTML = displayed.map(e => {
      const from = endpoint(e.src,e.transport?.src_port), to = endpoint(e.dst,e.transport?.dst_port);
      return '<tr'+(activeFrame === e.id ? ' class="selected"' : '')+'><td><code>'+h(clock(e.time))+
        '</code></td><td>'+chip(e.protocol,"protocol")+'</td><td><code>'+h(from+" → "+to)+'</code></td><td>'+
        '<button type="button" class="frame-button" data-frame="'+e.id+'" aria-pressed="'+(activeFrame === e.id)+'"><strong>'+
        h(e.detail || "Inspect frame")+'</strong><small>'+h(linkName(e.link)+" · "+bytes(e.bytes))+'</small></button></td></tr>';
    }).join("") || '<tr><td colspan="4" class="empty">No frames match these filters.</td></tr>';
    if (focused) target.querySelector('[data-frame="'+focused+'"]')?.focus({preventScroll:true});
  }
  renderTrace();
  const active = captureInfo.running;
  $("capture-start").disabled = captureBusy || active || state.status !== "ready";
  $("capture-stop").disabled = captureBusy || !active;
  const linkCount = captureInfo.links || 0, failures = captureInfo.errors?.length || 0;
  const remaining = Math.max(0,Math.ceil((captureInfo.expires || Number(captureInfo.started)+45)-Date.now()/1000));
  $("capture-state").textContent = active ? linkCount ? "Recording on "+linkCount+" links · "+remaining+"s remaining" :
    "Preparing link capture…" : captureInfo.started ? "Capture ended · "+linkCount+" links monitored" :
    "Start a capture to record traffic on active links.";
  if (failures) $("capture-state").textContent += " · "+failures+" capture warnings";
  $("capture-state").title = (captureInfo.errors || []).join("\n");
}

async function fetchPackets() {
  if (packetBusy || captureBusy || screen !== "packets") return;
  packetBusy = true;
  const revision = captureRevision;
  try {
    const next = await api("/api/packets?after="+sequence);
    if (revision !== captureRevision || captureBusy) return;
    if (next.sequence < sequence || next.started !== captureInfo.started) {
      captured = []; activeFrame = null; inspectedFrame = null;
    }
    captureInfo = next; sequence = next.sequence;
    captured = [...captured, ...next.events].slice(-3500);
    drawPackets();
  } catch (_) {
    $("capture-state").textContent = "Capture data unavailable. Check the dashboard connection.";
  } finally { packetBusy = false; }
}

async function sendCapture(action) {
  captureBusy = true;
  captureRevision++;
  drawPackets();
  try {
    captureInfo = await api("/api/capture/"+action,{});
    if (action === "start") {
      activeFrame = null; inspectedFrame = null; captured = []; trace = [];
    }
  } catch (error) {
    notice("Capture failed. "+error.message);
  } finally {
    captureBusy = false;
    await fetchPackets();
    drawPackets();
  }
}

function syncGuideButtons(n) {
  const canStage = !!n && isUp(n);
  $("guide-rail").querySelectorAll("[data-copy]").forEach(button => {button.disabled = !canStage;});
}

function sendResize() {
  if (!term || !session || session.socket.readyState !== WebSocket.OPEN) return;
  const payload = new TextEncoder().encode(JSON.stringify({type:"resize",cols:term.cols,rows:term.rows}));
  session.socket.send(payload);
}

function renderCommandCards(container, sourceKey, items, emptyMessage) {
  container.innerHTML = items.map(([label,cmd],i) =>
    '<article class="guide-card"><strong>'+h(label)+'</strong><pre>'+h(cmd)+
    '</pre><button type="button" class="button mini" data-source="'+sourceKey+'" data-copy="'+i+'">Copy to console</button></article>'
  ).join("") || empty(emptyMessage);
}

function renderGuide() {
  const n = nodeById($("console-node").value);
  $("guide-note").textContent = n ? n.name+" · "+role(n)[1] : "Commands for the selected device";
  $("scenario-note").textContent = n ? n.name+" · S2–S17 recording commands" : "Step-by-step scenario recording commands";
  const canConnect = n?.console_type === "telnet" && isUp(n);
  $("console-connect").disabled = !canConnect || session?.node === n.node_id;
  $("console-close").disabled = !session;
  const text = n?.console_type === "none" ? "Built-in GNS3 switch. Port status is shown in the guide panel." :
    !canConnect ? "Start the device in GNS3 to open its console." :
    queuedCommand ? "Opening console and waiting for prompt…" :
    "Click Copy to console on any command, edit if needed, then press Enter.";
  $("terminal-hint").textContent = text;
  const guide = $("guide-list"), scenarios = $("scenario-list"), scenarioPanel = $("scenario-panel");
  if (n?.console_type === "none") {
    guide.dataset.node = "";
    scenarios.dataset.node = "";
    scenarioPanel.hidden = true;
    guide.innerHTML = portsHTML(n) || empty("No port data available.");
    $("terminal-status").textContent = "Port panel";
    return;
  }
  const sig = n?.node_id || "none";
  const scenarioItems = window.scenarioGuide ? window.scenarioGuide(n) : [];
  scenarioPanel.hidden = !scenarioItems.length;
  if (scenarios.dataset.node !== sig) {
    scenarios.dataset.node = sig;
    renderCommandCards(scenarios, "scenario", scenarioItems, "No scenario commands for this device.");
  }
  if (guide.dataset.node !== sig) {
    guide.dataset.node = sig;
    renderCommandCards(guide, "quick", window.labGuide(n), "Select a device with a console.");
  }
  syncGuideButtons(n);
}

function openConsole(id) {
  if (session && session.node !== id) disconnect();
  $("console-node").value = id;
  show("terminal");
  if (nodeById(id)?.console_type === "none") {
    $("terminal-label").textContent = "MedNet / "+nodeById(id).name;
    term?.reset();
  } else connect();
}

function disconnect() {
  const old = session;
  session = null; queuedCommand = null;
  if (pasteTimer) { clearTimeout(pasteTimer); pasteTimer = null; }
  old?.socket.close();
  $("terminal-status").textContent = "Disconnected";
  renderGuide();
}

function sendChunkedCommand(ws, command) {
  // Clear any partially typed line first (Ctrl+U), then stream in small chunks so PTY/telnet never drops bytes.
  if (pasteTimer) { clearTimeout(pasteTimer); pasteTimer = null; }
  if (ws.readyState !== WebSocket.OPEN) return;
  const node = nodeById(session?.node);
  const isVpcs = node?.node_type === "vpcs";
  if (!isVpcs) ws.send("\x15");
  let offset = 0;
  const step = () => {
    if (session?.socket !== ws || ws.readyState !== WebSocket.OPEN) return;
    const chunk = command.slice(offset, offset + 48);
    if (!chunk) {
      pasteTimer = null;
      term?.focus();
      return;
    }
    ws.send(chunk);
    offset += 48;
    pasteTimer = setTimeout(step, 10);
  };
  pasteTimer = setTimeout(step, isVpcs ? 10 : 25);
}

function insertCommand() {
  if (!queuedCommand || queuedCommand.node !== session?.node || session.socket.readyState !== WebSocket.OPEN) return;
  const {command} = queuedCommand;
  queuedCommand = null;
  sendChunkedCommand(session.socket, command);
  term?.focus();
  $("terminal-hint").textContent = "Command pasted. Edit if needed, then press Enter to run.";
}

function connect() {
  const n = nodeById($("console-node").value);
  if (!n || n.console_type !== "telnet" || !isUp(n) || session?.node === n.node_id) return;
  const pending = queuedCommand;
  disconnect();
  queuedCommand = pending?.node === n.node_id ? pending : null;
  if (!term) {
    term = new Terminal({fontFamily:"Cascadia Mono, Consolas, monospace",fontSize:13,cursorBlink:true,
      scrollback:4000,theme:{background:"#0a1012",foreground:"#d9f4ef",cursor:"#2dd4bf",selectionBackground:"#1e4844"}});
    fitter = new FitAddon.FitAddon();
    term.loadAddon(fitter);
    term.open($("console-screen"));
    term.attachCustomKeyEventHandler(ev => {
      if (ev.type === "keydown" && ev.ctrlKey && !ev.altKey) {
        if ((ev.key === "c" || ev.key === "C") && term.hasSelection()) {
          navigator.clipboard?.writeText(term.getSelection()).catch(() => {});
          term.clearSelection();
          return false;
        }
        if (ev.key === "v" || ev.key === "V") {
          navigator.clipboard?.readText().then(txt => {
            if (txt && session?.socket.readyState === WebSocket.OPEN) {
              const clean = txt.replace(/\r?\n/g, "\r");
              session.socket.send(clean);
            }
          }).catch(() => {});
          return false;
        }
      }
      return true;
    });
    term.onData(data => {
      if (session?.socket.readyState !== WebSocket.OPEN) return;
      session.socket.send(data);
    });
    term.onResize(() => sendResize());
    new ResizeObserver(() => {
      if (screen !== "terminal") return;
      if (resizeTimer) clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => { fitter?.fit(); sendResize(); }, 40);
    }).observe($("console-screen"));
  }
  fitter.fit();
  term.reset();
  const cols = term.cols || 120, rows = term.rows || 30;
  $("terminal-status").textContent = "Connecting";
  $("terminal-label").textContent = "MedNet / "+n.name;
  const ws = new WebSocket("ws://"+location.host+"/ws/"+encodeURIComponent(n.node_id)+"?cols="+cols+"&rows="+rows);
  ws.binaryType = "arraybuffer";
  session = {node:n.node_id,socket:ws,ready:false};
  let readyFallback = null;
  ws.onopen = () => {
    if (session?.socket !== ws) return;
    $("terminal-status").textContent = "Connected";
    fitter.fit();
    sendResize();
    term.focus();
    if (queuedCommand) {
      readyFallback = setTimeout(() => {
        if (session?.socket === ws && queuedCommand) insertCommand();
      }, 900);
    }
    renderGuide();
  };
  ws.onmessage = ({data}) => {
    if (session?.socket !== ws) return;
    term.write(typeof data === "string" ? data : new Uint8Array(data));
    if (!session.ready) {
      session.ready = true;
      if (queuedCommand) {
        if (readyFallback) { clearTimeout(readyFallback); readyFallback = null; }
        setTimeout(() => { if (session?.socket === ws && queuedCommand) insertCommand(); }, 100);
      }
    }
  };
  ws.onclose = () => {
    if (readyFallback) { clearTimeout(readyFallback); readyFallback = null; }
    if (session?.socket !== ws) return;
    session = null; queuedCommand = null;
    if (pasteTimer) { clearTimeout(pasteTimer); pasteTimer = null; }
    term.writeln("\r\n[Console disconnected]");
    $("terminal-status").textContent = "Disconnected";
    renderGuide();
  };
  ws.onerror = () => {
    if (session?.socket === ws) term.writeln("\r\n[Console connection failed]");
  };
  renderGuide();
}

$("packet-search").oninput = drawPackets;
$("protocol").onchange = drawPackets;
$("capture-start").onclick = () => sendCapture("start");
$("capture-stop").onclick = () => sendCapture("stop");
$("console-node").onchange = () => {
  if (session?.node !== $("console-node").value) disconnect();
  renderGuide();
};
$("console-connect").onclick = connect;
$("console-close").onclick = disconnect;

$("probe-form").onsubmit = async event => {
  event.preventDefault();
  const button = $("probe-run");
  if (button.disabled) return;
  button.disabled = true;
  $("probe-result").textContent = "Sending three echo requests…";
  try {
    const result = await api("/api/ping",{source:$("probe-source").value,target:$("probe-target").value});
    $("probe-result").textContent = result.loss == null ? "No measurable ping result." :
      result.loss+"% loss"+(result.rtt == null ? "" : " · "+result.rtt+" ms avg RTT");
  } catch (error) { $("probe-result").textContent = "Ping failed. "+error.message; }
  finally { button.disabled = false; }
};

$("guide-rail").onclick = event => {
  const button = event.target.closest("[data-copy]");
  const node = nodeById($("console-node").value);
  if (!button || !isUp(node)) return;
  const list = button.dataset.source === "scenario" ? window.scenarioGuide(node) : window.labGuide(node);
  const command = list[Number(button.dataset.copy)]?.[1];
  if (!command || /[\x00-\x1f\x7f]/.test(command)) return;
  navigator.clipboard?.writeText(command).catch(() => {});
  queuedCommand = {node:node.node_id,command};
  if (!session || session.node !== node.node_id) connect();
  else insertCommand();
};

function selectFrame(button) {
  activeFrame = Number(button.dataset.frame);
  inspectedFrame = activeFrame;
  drawPackets();
}

$("packet-rows").onclick = event => {
  const button = event.target.closest("[data-frame]") || event.target.closest("tr")?.querySelector("[data-frame]");
  if (button) selectFrame(button);
};
$("packet-hops").onclick = event => {
  const button = event.target.closest("[data-hop]");
  if (!button) return;
  inspectedFrame = Number(button.dataset.hop);
  renderTrace();
  $("packet-hops").querySelector('[data-hop="'+inspectedFrame+'"]')?.focus({preventScroll:true});
};

