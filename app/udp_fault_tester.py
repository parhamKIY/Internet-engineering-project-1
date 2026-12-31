#!/usr/bin/env python3
"""Independent UDP fault-injection helper (Sections 9.4, 9.5, 10.3).

Subcommands:
  spoof-ack      Send a forged/invalid/duplicate INSTRUCTION_ACK to a sender UDP endpoint
  conflict-alert Send an INSTRUCTION reusing an existing alert_id with different content
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from udp_protocol import (
    DEFAULT_UDP_PORT,
    MAX_DATAGRAM_SIZE,
    decode_datagram,
    encode_datagram,
    make_instruction_ack,
    make_instruction_msg,
)


def resolve_udp(host: str, port: int) -> str:
    return socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0]


# === [IE_P2 Sec 9.5, 10.3 & 11.9] Scenario 9: Inject Spoofed / Wrong-Endpoint / Wrong-ID ACK ===
def cmd_spoof_ack(args: argparse.Namespace) -> int:
    ip = resolve_udp(args.target_host, args.target_port)
    ack = make_instruction_ack(
        alert_id=args.alert_id,
        incident_id=args.incident_id,
        receiver=args.claimed_receiver,
        receiver_host=socket.gethostname(),
        duplicate=False,
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.sendto(encode_datagram(ack), (ip, args.target_port))
        print(
            f"SPOOF_ACK_SENT from={socket.gethostname()} to={args.target_host}({ip}):{args.target_port} "
            f"alert_id={args.alert_id} claimed_receiver={args.claimed_receiver}",
            flush=True,
        )
    finally:
        sock.close()
    return 0
# === [/IE_P2 Sec 9.5, 10.3 & 11.9] ===


# === [IE_P2 Sec 9.4 & 10.3] Send Conflicting Instruction Reusing Existing alert_id ===
def cmd_conflict_alert(args: argparse.Namespace) -> int:
    ip = resolve_udp(args.dest, args.port)
    msg = make_instruction_msg(
        alert_id=args.alert_id,
        incident_id=args.incident_id,
        destination=args.dest,
        priority=args.priority,
        instruction=args.instruction,
        sender_host=socket.gethostname(),
        attempt=1,
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(3.0)
    try:
        sock.sendto(encode_datagram(msg), (ip, args.port))
        raw, _ = sock.recvfrom(MAX_DATAGRAM_SIZE)
        resp = decode_datagram(raw)
        print(json.dumps(resp, ensure_ascii=False))
        return 0 if resp.get("type") == "INSTRUCTION_ERROR" and resp.get("error_code") == "ALERT_ID_CONFLICT" else 1
    finally:
        sock.close()
# === [/IE_P2 Sec 9.4 & 10.3] ===


def main() -> None:
    p = argparse.ArgumentParser(description="UDP Fault Injection & Spoofing Test Tool")
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("spoof-ack")
    p1.add_argument("--target-host", default="center.emergency.test")
    p1.add_argument("--target-port", type=int, required=True)
    p1.add_argument("--alert-id", required=True)
    p1.add_argument("--incident-id", default="INC-SPOOF")
    p1.add_argument("--claimed-receiver", required=True)

    p2 = sub.add_parser("conflict-alert")
    p2.add_argument("--dest", required=True)
    p2.add_argument("--port", type=int, default=DEFAULT_UDP_PORT)
    p2.add_argument("--alert-id", required=True)
    p2.add_argument("--incident-id", required=True)
    p2.add_argument("--priority", default="LOW")
    p2.add_argument("--instruction", required=True)

    args = p.parse_args()
    sys.exit(cmd_spoof_ack(args) if args.cmd == "spoof-ack" else cmd_conflict_alert(args))


if __name__ == "__main__":
    main()
