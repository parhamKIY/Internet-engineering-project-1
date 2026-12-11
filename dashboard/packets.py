"""Read Ethernet PCAP records as metadata for the topology view."""

import hashlib
import json
import re
import socket
import struct

MAGIC = {
    b"\xd4\xc3\xb2\xa1": ("<", 1_000_000), b"\xa1\xb2\xc3\xd4": (">", 1_000_000),
    b"\x4d\x3c\xb2\xa1": ("<", 1_000_000_000), b"\xa1\xb2\x3c\x4d": (">", 1_000_000_000),
}
HTTP_REQUEST = re.compile(rb"(GET|POST|HEAD|PUT|DELETE|OPTIONS|PATCH) (/[^ ]*) (HTTP/1\.[01])$")
HTTP_RESPONSE = re.compile(rb"(HTTP/1\.[01]) ([0-9]{3})(?: .*)?$")
TCP_FLAGS = ("FIN", "SYN", "RST", "PSH", "ACK", "URG", "ECE", "CWR")
DNS_RCODES = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}


def decode_dns(payload):
    if len(payload) < 12:
        return None
    txid, flags, qdcount, ancount, nscount, arcount = struct.unpack_from("!HHHHHH", payload, 0)
    qr = (flags >> 15) & 1
    aa = bool((flags >> 10) & 1)
    rd = bool((flags >> 8) & 1)
    rcode = DNS_RCODES.get(flags & 0x0F, str(flags & 0x0F))
    labels = []
    pos = 12
    for _ in range(32):
        if pos >= len(payload):
            break
        n = payload[pos]
        if n == 0:
            pos += 1
            break
        if n & 0xC0:
            break
        pos += 1
        labels.append(payload[pos:pos + n].decode("ascii", errors="replace"))
        pos += n
    qname = ".".join(labels) if labels else "."
    kind = "Response" if qr else "Query"
    if qr:
        tag = "Referral" if (rcode == "NOERROR" and ancount == 0 and nscount > 0) else rcode
        detail = f"DNS {tag} {qname}" + (" [AA]" if aa else "")
    else:
        detail = f"DNS Query {qname}"
    return detail, {
        "txid": f"0x{txid:04x}",
        "kind": kind,
        "qname": qname,
        "rcode": rcode if qr else None,
        "authoritative": aa if qr else None,
        "rd": rd,
        "answers": ancount,
        "authorities": nscount,
        "additionals": arcount,
    }


def decode_incident_tcp(payload):
    """Decode one or more 4-byte length-prefixed JSON Incident Protocol frames (port 9100)."""
    if not payload:
        return None
    if len(payload) < 5:
        return f"Incident Fragment ({len(payload)}B)", {"fragment_bytes": len(payload)}
    msgs = []
    pos = 0
    partial = False
    while pos + 4 <= len(payload) and len(msgs) < 8:
        (flen,) = struct.unpack_from("!I", payload, pos)
        if flen == 0 or flen > 1_048_576:
            if pos == 0:
                if all(32 <= b < 127 or b in (9, 10, 13) for b in payload[:min(8, len(payload))]):
                    return f"Incident Continuation ({len(payload)}B)", {"fragment_bytes": len(payload), "continuation": True}
                return f"Incident BadFrame (declared={flen}B)", {"declared_length": flen}
            break
        end = pos + 4 + flen
        if end > len(payload):
            partial = True
            break
        try:
            obj = json.loads(payload[pos + 4:end].decode("utf-8"))
            if isinstance(obj, dict):
                msgs.append(obj)
        except Exception:
            msgs.append({"type": "INVALID_JSON"})
        pos = end
    if not msgs:
        return f"Incident Partial ({len(payload)}B)", {"fragment_bytes": len(payload), "partial": True}
    first = msgs[0]
    mtype = first.get("type", "?")
    req_id = first.get("request_id") or ""
    if mtype == "ACK":
        dup = " [DUP]" if first.get("duplicate") else ""
        op = first.get("operation", "")
        summary = f"ACK{dup} {op} ({req_id})"
    elif mtype == "ERROR":
        summary = f"ERROR {first.get('error_code', '')} ({req_id})"
    else:
        inc = (first.get("payload") or {}).get("incident_id") or ""
        summary = f"{mtype} {inc} ({req_id})".strip()
    if len(msgs) > 1:
        summary = f"[{len(msgs)} frames] " + summary
    if partial:
        summary += " +partial"
    return summary, {
        "frames_in_segment": len(msgs),
        "partial_tail": partial,
        "type": mtype,
        "request_id": req_id or None,
        "operation": first.get("operation"),
        "duplicate": first.get("duplicate"),
        "error_code": first.get("error_code"),
        "message": first.get("message"),
    }


def decode_alert_udp(payload):
    """Decode JSON UDP Emergency Instruction / ACK / Error datagrams (port 9200)."""
    if not payload or payload[:1] != b"{":
        return None
    try:
        obj = json.loads(payload.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    mtype = obj.get("type")
    if mtype not in ("INSTRUCTION", "INSTRUCTION_ACK", "INSTRUCTION_ERROR"):
        return None
    aid = obj.get("alert_id") or "?"
    if mtype == "INSTRUCTION":
        att = obj.get("attempt", 1)
        dest = obj.get("destination", "")
        detail = f"INSTRUCTION {aid} (try #{att}) → {dest}"
    elif mtype == "INSTRUCTION_ACK":
        dup = " [DUP]" if obj.get("duplicate") else ""
        rec = obj.get("receiver", "")
        detail = f"ALERT ACK{dup} {aid} ({rec})"
    else:
        detail = f"ALERT ERROR {obj.get('error_code', '')} {aid}"
    return detail, {
        "type": mtype,
        "alert_id": aid,
        "incident_id": obj.get("incident_id"),
        "destination": obj.get("destination"),
        "receiver": obj.get("receiver"),
        "attempt": obj.get("attempt"),
        "duplicate": obj.get("duplicate"),
        "error_code": obj.get("error_code"),
        "message": obj.get("message") or obj.get("instruction"),
    }


def http_line(payload):
    line = payload[:512].split(b"\r\n", 1)[0]
    if match := HTTP_REQUEST.fullmatch(line):
        method, target, version = [part.decode("ascii", errors="replace") for part in match.groups()]
        return {"method": method, "path": target.split("?", 1)[0][:160], "version": version}
    if match := HTTP_RESPONSE.fullmatch(line):
        return {"version": match[1].decode(), "status": int(match[2])}
    return {}


def decode(frame):
    if len(frame) < 14:
        return None
    dst_mac, src_mac, ethertype = struct.unpack_from("!6s6sH", frame)
    offset = 14
    msg = {"src_mac": src_mac.hex(":"), "dst_mac": dst_mac.hex(":")}
    if ethertype in (0x8100, 0x88a8):
        if len(frame) < 18:
            return None
        tag, ethertype = struct.unpack_from("!HH", frame, 14)
        msg["vlan"], offset = tag & 0xFFF, 18
    if ethertype == 0x806 and len(frame) >= offset + 28:
        packet = frame[offset:]
        if packet[2:6] != b"\x08\x00\x06\x04":
            return None
        src, dst = socket.inet_ntoa(packet[14:18]), socket.inet_ntoa(packet[24:28])
        opcode = struct.unpack_from("!H", packet, 6)[0]
        return {**msg, "protocol": "ARP", "src": src, "dst": dst,
                "key": f"arp:{src_mac.hex()}:{src}:{dst}:{opcode}",
                "detail": {1: "Request", 2: "Reply"}.get(opcode, f"Opcode {opcode}"),
                "transport": {"opcode": opcode, "sender_mac": packet[8:14].hex(":"),
                              "target_mac": packet[18:24].hex(":")}}
    if ethertype != 0x800 or len(frame) < offset + 20:
        return None
    ip = frame[offset:]
    header = (ip[0] & 15) * 4
    total, identifier, fragment = struct.unpack_from("!HHH", ip, 2)
    if ip[0] >> 4 != 4 or header < 20 or len(ip) < header or total < header:
        return None
    src, dst = socket.inet_ntoa(ip[12:16]), socket.inet_ntoa(ip[16:20])
    data = ip[header:total]
    proto = {1: "ICMP", 6: "TCP", 17: "UDP"}.get(ip[9], "IPv4")
    detail, payload, identity = "", data, ""
    transport, application = {}, {}
    fragment_offset = (fragment & 0x1FFF) * 8
    if fragment_offset:
        detail = f"Fragment at byte {fragment_offset}"
    elif proto == "ICMP" and len(data) >= 8:
        kind, code, checksum, echo_id, sequence = struct.unpack_from("!BBHHH", data)
        detail = {8: "Echo request", 0: "Echo reply", 3: "Destination unreachable",
                  11: "Time exceeded"}.get(kind, f"Type {kind}")
        payload = data[8:]
        identity = f"{kind}:{code}"
        transport = {"type": kind, "code": code, "checksum": checksum, "payload_bytes": len(payload)}
        if kind in (0, 8):
            transport.update(identifier=echo_id, sequence=sequence)
            identity += f":{sequence}"
    elif proto in ("TCP", "UDP") and len(data) >= (20 if proto == "TCP" else 8):
        sport, dport = struct.unpack_from("!HH", data)
        transport = {"src_port": sport, "dst_port": dport}
        detail = f"{sport} → {dport}"
        if proto == "TCP":
            tcp_header = (data[12] >> 4) * 4
            if 20 <= tcp_header <= len(data):
                seq, ack = struct.unpack_from("!II", data, 4)
                flags = [name for bit, name in enumerate(TCP_FLAGS) if data[13] & (1 << bit)]
                window = struct.unpack_from("!H", data, 14)[0]
                payload = data[tcp_header:]
                identity = f"{seq}:{ack}:{data[13]}"
                transport.update(flags=flags, seq=seq, ack=ack, window=window,
                                 payload_bytes=len(payload), header_bytes=tcp_header)
                if flags:
                    detail += " · " + "/".join(flags)
                if {sport, dport} & {80, 8080} and (application := http_line(payload)):
                    proto = "HTTP"
                    detail = f"{application['method']} {application['path']}" if "method" in application else f"HTTP {application['status']}"
                elif 9100 in (sport, dport) and payload and (inc_info := decode_incident_tcp(payload)):
                    proto = "INCIDENT"
                    detail, application = inc_info
        else:
            length, checksum = struct.unpack_from("!HH", data, 4)
            payload = data[8:length]
            transport.update(length=length, checksum=checksum, payload_bytes=len(payload))
            if 520 in (sport, dport) and len(payload) >= 4:
                proto = "RIP"
                command = {1: "Request", 2: "Response"}.get(payload[0], str(payload[0]))
                application = {"command": command, "version": payload[1], "entries": (len(payload) - 4) // 20}
                detail = f"RIPv{payload[1]} {command}"
            elif 53 in (sport, dport) and (dns_info := decode_dns(payload)):
                proto = "DNS"
                detail, application = dns_info
            elif ({sport, dport} & {9200, 9205} or payload[:1] == b"{") and (alert_info := decode_alert_udp(payload)):
                proto = "ALERT"
                detail, application = alert_info
    digest = hashlib.blake2s(payload[:96], digest_size=8).hexdigest()
    return {**msg, "protocol": proto, "src": src, "dst": dst, "ttl": ip[8], "detail": detail,
            "ipv4": {"id": identifier, "header_bytes": header, "packet_bytes": total, "protocol": ip[9],
                     "flags": [name for bit, name in ((0x4000, "DF"), (0x2000, "MF")) if fragment & bit],
                     "fragment_offset": fragment_offset, "dscp": ip[1] >> 2, "ecn": ip[1] & 3},
            "transport": transport, "application": application,
            "key": f"{proto}:{src_mac.hex() if proto in ('RIP', 'IPv4') else ''}:{identifier}:{total}:{fragment_offset}:{identity}:{digest}"}


class PcapReader:
    def __init__(self, path):
        self.path, self.offset = path, 0
        self.format, self.scale = None, None

    def read(self, limit=350):
        frames = []
        with self.path.open("rb") as stream:
            if self.format is None:
                header = stream.read(24)
                if len(header) < 24:
                    return frames
                if header[:4] not in MAGIC:
                    raise ValueError("Unsupported PCAP header")
                order, self.scale = MAGIC[header[:4]]
                if struct.unpack_from(order + "I", header, 20)[0] != 1:
                    raise ValueError("Capture is not Ethernet")
                self.format, self.offset = order + "IIII", 24
            stream.seek(self.offset)
            for _ in range(limit):
                header = stream.read(16)
                if len(header) < 16:
                    break
                sec, frac, size, original = struct.unpack(self.format, header)
                if size > 262144:
                    raise ValueError("Invalid PCAP record length")
                data = stream.read(size)
                if len(data) < size:
                    break
                self.offset = stream.tell()
                packet = decode(data)
                if packet:
                    frames.append({**packet, "time": sec + frac / self.scale,
                                   "bytes": original, "captured_bytes": size})
        return frames

