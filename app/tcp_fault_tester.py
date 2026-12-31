#!/usr/bin/env python3
"""Independent pure-socket TCP protocol & fault-injection tester (Sections 6.5, 7.2, 7.3, 10.3).

All connections resolve --host via DNS (never hardcoded IPs).
Subcommands:
  partial-hold     Send first half of a SUBMIT frame, hold open N seconds, then send rest (Scenario 2)
  incomplete-eof   Send half a frame and close TCP -> must NOT register anything (Section 7.2)
  coalesced        Send coalesced frames, split-boundary frames, and invalid-between-valid (Scenario 3)
  oversize-frame   Send frame header > MAX_MESSAGE_SIZE -> controlled close of single conn (Section 7.2)
  concurrent-dup   Send identical UPDATE or SUBMIT simultaneously from 2 threads (Scenario 5)
  invalid-suite    Send malformed JSON, unknown type, missing fields, invalid IDs (Scenario 1 / 6.3)
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import struct
import sys
import threading
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from protocol import (
    DEFAULT_SERVICE_HOST,
    DEFAULT_TCP_PORT,
    MAX_MESSAGE_SIZE,
    encode_frame,
    encode_raw_frame,
    recv_one_frame,
)


def connect_dns(host: str, port: int, timeout: float = 8.0) -> tuple[socket.socket, str]:
    infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    ip = infos[0][4][0]
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.connect((ip, port))
    return sock, ip


# === [IE_P2 Sec 7.2, 7.3, 10.3 & 11.2] Scenario 2: Fragmented/Partial Frame Held Open Concurrently ===
def cmd_partial_hold(args: argparse.Namespace) -> int:
    req = {
        "type": "SUBMIT",
        "request_id": args.request_id,
        "payload": {
            "incident_id": args.incident_id,
            "origin": args.origin,
            "category": "PARTIAL_TEST",
            "priority": "HIGH",
            "description": "Sent in fragmented chunks while another hospital submits concurrently",
        },
    }
    raw = encode_frame(req)
    split_at = len(raw) // 2
    sock, ip = connect_dns(args.host, args.port, timeout=max(10.0, args.hold_seconds + 8.0))
    try:
        # Send header + partial body in tiny chunks
        sock.sendall(raw[:2])
        time.sleep(0.05)
        sock.sendall(raw[2:split_at])
        print(
            f"PARTIAL_SENT ip={ip} bytes={split_at}/{len(raw)} holding={args.hold_seconds}s "
            f"inc={args.incident_id}",
            flush=True,
        )
        time.sleep(args.hold_seconds)
        # Finish sending remaining bytes in 2 chunks
        mid2 = split_at + (len(raw) - split_at) // 2
        sock.sendall(raw[split_at:mid2])
        time.sleep(0.05)
        sock.sendall(raw[mid2:])
        resp = recv_one_frame(sock)
        print(f"PARTIAL_COMPLETE_RESP {json.dumps(resp, ensure_ascii=False)}", flush=True)
        return 0 if (resp and resp.get("type") == "ACK") else 1
    finally:
        sock.close()
# === [/IE_P2 Sec 7.2, 7.3, 10.3 & 11.2] ===


# === [IE_P2 Sec 7.2 & 10.3] Incomplete Frame Followed by EOF (must NOT commit) ===
def cmd_incomplete_eof(args: argparse.Namespace) -> int:
    req = {
        "type": "SUBMIT",
        "request_id": args.request_id,
        "payload": {
            "incident_id": args.incident_id,
            "origin": args.origin,
            "category": "ABORTED",
            "priority": "LOW",
            "description": "This incomplete frame must never be committed",
        },
    }
    raw = encode_frame(req)
    cut = len(raw) // 2
    sock, ip = connect_dns(args.host, args.port)
    try:
        sock.sendall(raw[:cut])
        time.sleep(0.1)
    finally:
        sock.close()
    print(f"INCOMPLETE_EOF_SENT ip={ip} sent={cut}/{len(raw)} inc={args.incident_id}", flush=True)
    return 0
# === [/IE_P2 Sec 7.2 & 10.3] ===


# === [IE_P2 Sec 7.2, 10.3 & 11.3] Scenario 3: Coalesced, Split-Boundary & Invalid-Between-Valid Frames ===
def cmd_coalesced(args: argparse.Namespace) -> int:
    prefix = args.prefix
    m1 = {
        "type": "SUBMIT",
        "request_id": f"req-{prefix}-1",
        "payload": {
            "incident_id": f"{prefix}-1",
            "origin": args.origin,
            "category": "COALESCED",
            "priority": "MEDIUM",
            "description": "Coalesced message 1 of batch",
        },
    }
    m2 = {
        "type": "SUBMIT",
        "request_id": f"req-{prefix}-2",
        "payload": {
            "incident_id": f"{prefix}-2",
            "origin": args.origin,
            "category": "COALESCED",
            "priority": "HIGH",
            "description": "Coalesced message 2 of batch",
        },
    }
    m3 = {
        "type": "SUBMIT",
        "request_id": f"req-{prefix}-3",
        "payload": {
            "incident_id": f"{prefix}-3",
            "origin": args.origin,
            "category": "BOUNDARY",
            "priority": "LOW",
            "description": "Complete frame followed by partial frame 4",
        },
    }
    m4 = {
        "type": "SUBMIT",
        "request_id": f"req-{prefix}-4",
        "payload": {
            "incident_id": f"{prefix}-4",
            "origin": args.origin,
            "category": "BOUNDARY",
            "priority": "CRITICAL",
            "description": "Split across two TCP writes after frame 3",
        },
    }
    m5_valid = {
        "type": "GET_STATUS",
        "request_id": f"req-{prefix}-5",
        "payload": {"incident_id": f"{prefix}-1"},
    }
    bad_json_frame = encode_raw_frame(b"{broken-json-inside-valid-frame")
    bad_type_frame = encode_frame({"type": "DROP_TABLE", "request_id": f"req-{prefix}-bad", "payload": {}})
    m6_valid_after_bad = {
        "type": "GET_STATUS",
        "request_id": f"req-{prefix}-6",
        "payload": {"incident_id": f"{prefix}-4"},
    }

    f1, f2, f3, f4 = encode_frame(m1), encode_frame(m2), encode_frame(m3), encode_frame(m4)
    f5, f6 = encode_frame(m5_valid), encode_frame(m6_valid_after_bad)

    sock, ip = connect_dns(args.host, args.port, timeout=10.0)
    try:
        # Step A: 2 full messages in ONE write (coalesced)
        sock.sendall(f1 + f2)
        r1 = recv_one_frame(sock)
        r2 = recv_one_frame(sock)

        # Step B: 1 full message + HALF of next message in ONE write, then rest
        split4 = len(f4) // 2
        sock.sendall(f3 + f4[:split4])
        r3 = recv_one_frame(sock)
        time.sleep(0.2)
        sock.sendall(f4[split4:])
        r4 = recv_one_frame(sock)

        # Step C: Valid + invalid JSON (valid frame!) + unknown type + Valid in ONE write
        sock.sendall(f5 + bad_json_frame + bad_type_frame + f6)
        r5 = recv_one_frame(sock)
        r_bad_json = recv_one_frame(sock)
        r_bad_type = recv_one_frame(sock)
        r6 = recv_one_frame(sock)

        results = [
            ("coalesced_1", r1),
            ("coalesced_2", r2),
            ("boundary_full_3", r3),
            ("boundary_split_4", r4),
            ("valid_before_bad_5", r5),
            ("bad_json_framed", r_bad_json),
            ("bad_type_framed", r_bad_type),
            ("valid_after_bad_6", r6),
        ]
        ok = True
        print(f"COALESCED_TEST ip={ip} single_tcp_connection=True")
        for label, r in results:
            rtype = (r or {}).get("type")
            code = (r or {}).get("error_code") or (r or {}).get("operation")
            print(f"  {label:20s} -> type={rtype} detail={code} msg={(r or {}).get('message')}")
            if label.startswith("bad_") and rtype != "ERROR":
                ok = False
            if not label.startswith("bad_") and rtype != "ACK":
                ok = False
        return 0 if ok else 1
    finally:
        sock.close()
# === [/IE_P2 Sec 7.2, 10.3 & 11.3] ===


# === [IE_P2 Sec 7.2 & 10.3] Oversize Frame Header (> MAX_MESSAGE_SIZE -> single-conn close) ===
def cmd_oversize_frame(args: argparse.Namespace) -> int:
    sock, ip = connect_dns(args.host, args.port, timeout=5.0)
    try:
        bad_len = MAX_MESSAGE_SIZE + 4096
        sock.sendall(struct.pack(">I", bad_len) + b"XXXX")
        resp = recv_one_frame(sock)
        print(f"OVERSIZE_RESP ip={ip} declared={bad_len} resp={json.dumps(resp, ensure_ascii=False)}")
        # Confirm server closes this connection cleanly right after error
        tail = sock.recv(64)
        print(f"OVERSIZE_CLOSED={len(tail) == 0}")
        return 0 if (resp and resp.get("error_code") == "FRAME_TOO_LARGE" and len(tail) == 0) else 1
    finally:
        sock.close()
# === [/IE_P2 Sec 7.2 & 10.3] ===


# === [IE_P2 Sec 7.6 & 11.5] Scenario 5: Concurrent Duplicate Request Race Test ===
def cmd_concurrent_dup(args: argparse.Namespace) -> int:
    if args.op == "UPDATE":
        req = {
            "type": "UPDATE",
            "request_id": args.request_id,
            "payload": {
                "incident_id": args.incident_id,
                "new_status": args.new_status,
                "note": "Concurrent duplicate UPDATE race test",
            },
        }
    else:
        req = {
            "type": "SUBMIT",
            "request_id": args.request_id,
            "payload": {
                "incident_id": args.incident_id,
                "origin": args.origin,
                "category": "CONCURRENCY_TEST",
                "priority": "HIGH",
                "description": "Concurrent duplicate SUBMIT race test",
            },
        }

    barrier = threading.Barrier(2)
    outputs = [None, None]

    def worker(idx: int) -> None:
        sock, _ = connect_dns(args.host, args.port, timeout=8.0)
        try:
            frame = encode_frame(req)
            barrier.wait(timeout=5.0)
            sock.sendall(frame)
            outputs[idx] = recv_one_frame(sock)
        finally:
            sock.close()

    t1 = threading.Thread(target=worker, args=(0,))
    t2 = threading.Thread(target=worker, args=(1,))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    dups = [bool((r or {}).get("duplicate")) for r in outputs]
    types = [(r or {}).get("type") for r in outputs]
    for i, r in enumerate(outputs):
        print(f"  thread_{i+1}: type={(r or {}).get('type')} duplicate={(r or {}).get('duplicate')} msg={(r or {}).get('message')}")
    ok = types == ["ACK", "ACK"] and sorted(dups) == [False, True]
    print(f"CONCURRENT_DUP_OK={ok}")
    return 0 if ok else 1
# === [/IE_P2 Sec 7.6 & 11.5] ===


# === [IE_P2 Sec 6.3, 10.3 & 11.1] Invalid Fields / Unknown Type / Bad ID / Missing Incident Suite ===
def cmd_invalid_suite(args: argparse.Namespace) -> int:
    cases = [
        ("missing_fields", {"type": "SUBMIT", "request_id": "req-inv-1", "payload": {"incident_id": "INC-BAD"}}),
        ("invalid_priority", {"type": "SUBMIT", "request_id": "req-inv-2", "payload": {
            "incident_id": "INC-BAD2", "origin": "hospital-a", "category": "FIRE",
            "priority": "ULTRA", "description": "bad priority"}}),
        ("invalid_id_chars", {"type": "GET_STATUS", "request_id": "req-inv-3", "payload": {"incident_id": "bad id !!"}}),
        ("unknown_type", {"type": "DELETE_ALL", "request_id": "req-inv-4", "payload": {}}),
        ("nonexistent_get", {"type": "GET_STATUS", "request_id": "req-inv-5", "payload": {"incident_id": "INC-NO-SUCH-999"}}),
    ]
    sock, ip = connect_dns(args.host, args.port, timeout=8.0)
    ok = True
    try:
        print(f"INVALID_SUITE ip={ip}")
        for label, req in cases:
            sock.sendall(encode_frame(req))
            resp = recv_one_frame(sock)
            print(f"  {label:18s} -> type={(resp or {}).get('type')} code={(resp or {}).get('error_code')} msg={(resp or {}).get('message')}")
            if not resp or resp.get("type") != "ERROR":
                ok = False
        return 0 if ok else 1
    finally:
        sock.close()
# === [/IE_P2 Sec 6.3, 10.3 & 11.1] ===


def main() -> None:
    p = argparse.ArgumentParser(description="TCP Protocol & Fault-Injection Test Client")
    p.add_argument("--host", default=DEFAULT_SERVICE_HOST)
    p.add_argument("--port", type=int, default=DEFAULT_TCP_PORT)
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("partial-hold")
    p1.add_argument("--incident-id", required=True)
    p1.add_argument("--request-id", required=True)
    p1.add_argument("--origin", default="hospital-a")
    p1.add_argument("--hold-seconds", type=float, default=3.5)

    p2 = sub.add_parser("incomplete-eof")
    p2.add_argument("--incident-id", required=True)
    p2.add_argument("--request-id", required=True)
    p2.add_argument("--origin", default="hospital-a")

    p3 = sub.add_parser("coalesced")
    p3.add_argument("--prefix", default="INC-S3")
    p3.add_argument("--origin", default="hospital-a")

    sub.add_parser("oversize-frame")

    p5 = sub.add_parser("concurrent-dup")
    p5.add_argument("--op", choices=["SUBMIT", "UPDATE"], default="UPDATE")
    p5.add_argument("--incident-id", required=True)
    p5.add_argument("--request-id", required=True)
    p5.add_argument("--new-status", default="IN_PROGRESS")
    p5.add_argument("--origin", default="hospital-a")

    sub.add_parser("invalid-suite")

    args = p.parse_args()
    handlers = {
        "partial-hold": cmd_partial_hold,
        "incomplete-eof": cmd_incomplete_eof,
        "coalesced": cmd_coalesced,
        "oversize-frame": cmd_oversize_frame,
        "concurrent-dup": cmd_concurrent_dup,
        "invalid-suite": cmd_invalid_suite,
    }
    sys.exit(handlers[args.cmd](args))


if __name__ == "__main__":
    main()
