#!/usr/bin/env python3
"""Hospital TCP Incident Client with DNS-only resolution, App ACK check, and bounded retries.

Covers Sections 5.4, 6.3, 6.4, 7.4, 7.5, 10.1, 10.2, and Scenarios 1, 4, 5, 6, 15, 17.
NEVER hardcodes destination IP addresses: resolves --host (default dispatch.emergency.test)
freshly via DNS on every new TCP connection.

Exit codes:
  0 -> CONFIRMED (valid Application ACK received)
  2 -> DEFINITE_ERROR (server returned protocol ERROR; NOT retried)
  3 -> UNCERTAIN (timeout / disconnect / DNS / connect failure after bounded retries)
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
import uuid
from typing import Any, Dict, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from protocol import (
    DEFAULT_SERVICE_HOST,
    DEFAULT_TCP_PORT,
    FramingError,
    ProtocolError,
    encode_frame,
    recv_one_frame,
    utc_now_iso,
)


def log_client_event(log_path: str, event: str, **fields: Any) -> None:
    entry = {"ts": utc_now_iso(), "event": event}
    entry.update(fields)
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    try:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


class TcpIncidentClient:
    def __init__(
        self,
        host: str = DEFAULT_SERVICE_HOST,
        port: int = DEFAULT_TCP_PORT,
        timeout: float = 4.0,
        retries: int = 3,
        retry_delay: float = 1.5,
        log_path: str = "/lab/app/logs/tcp_client.log",
    ):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.retries = max(1, retries)
        self.retry_delay = retry_delay
        self.log_path = log_path

    # === [IE_P2 Sec 5.5] DNS-Only Host Resolution (zero hardcoded IP addresses) ===
    def resolve_host(self) -> str:
        """Resolve service hostname via OS DNS (/etc/resolv.conf -> 10.40.0.4)."""
        infos = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
        return infos[0][4][0]
    # === [/IE_P2 Sec 5.5] ===

    def connect_to_ip(self, ip: str) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.connect((ip, self.port))
        log_client_event(self.log_path, "CONNECT", host=self.host, resolved_ip=ip, port=self.port)
        return sock

    def open_connection(self) -> Tuple[socket.socket, str]:
        ip = self.resolve_host()
        log_client_event(self.log_path, "DNS_RESOLVED", host=self.host, resolved_ip=ip, port=self.port)
        return self.connect_to_ip(ip), ip

    def send_on_open_socket(self, sock: socket.socket, request: Dict[str, Any]) -> Dict[str, Any]:
        req_id = request.get("request_id")
        op = request.get("type")
        log_client_event(
            self.log_path,
            "REQ_SENT",
            operation=op,
            request_id=req_id,
            incident_id=(request.get("payload") or {}).get("incident_id"),
        )
        sock.sendall(encode_frame(request))
        resp = recv_one_frame(sock)
        if resp is None:
            raise ConnectionError("Server closed TCP connection before sending Application ACK")
        if resp.get("request_id") is not None and resp.get("request_id") != req_id:
            raise ProtocolError(
                "MISMATCHED_REQUEST_ID",
                f"Expected response for {req_id!r}, got {resp.get('request_id')!r}",
                req_id,
            )
        return resp

    # === [IE_P2 Sec 7.4, 7.5 & 10.1] Application ACK Verification & Bounded Retry Loop ===
    def execute(self, request: Dict[str, Any]) -> Tuple[str, Optional[Dict[str, Any]], Dict[str, Any]]:
        """Send a request with bounded retries preserving the exact request_id.

        Returns (outcome, response_or_none, metadata):
          outcome in {"CONFIRMED", "DEFINITE_ERROR", "UNCERTAIN"}
        """
        req_id = request["request_id"]
        op = request["type"]
        last_error: Optional[str] = None
        last_ip: Optional[str] = None

        for attempt in range(1, self.retries + 1):
            sock: Optional[socket.socket] = None
            try:
                last_ip = self.resolve_host()
                log_client_event(self.log_path, "DNS_RESOLVED", host=self.host, resolved_ip=last_ip, port=self.port)
                sock = self.connect_to_ip(last_ip)
                log_client_event(
                    self.log_path,
                    "ATTEMPT_SEND",
                    attempt=attempt,
                    max_attempts=self.retries,
                    operation=op,
                    request_id=req_id,
                    host=self.host,
                    resolved_ip=last_ip,
                )
                resp = self.send_on_open_socket(sock, request)

                if resp.get("type") == "ACK":
                    log_client_event(
                        self.log_path,
                        "ACK_RECEIVED",
                        attempt=attempt,
                        operation=op,
                        request_id=req_id,
                        duplicate=resp.get("duplicate", False),
                        server_host=resp.get("server_host"),
                        resolved_ip=last_ip,
                    )
                    return "CONFIRMED", resp, {
                        "attempts": attempt,
                        "resolved_ip": last_ip,
                        "request_id": req_id,
                    }

                if resp.get("type") == "ERROR":
                    # Definite protocol rejection -> DO NOT RETRY automatically (Section 7.5)
                    log_client_event(
                        self.log_path,
                        "DEFINITE_ERROR",
                        attempt=attempt,
                        operation=op,
                        request_id=req_id,
                        error_code=resp.get("error_code"),
                        detail=resp.get("message"),
                        resolved_ip=last_ip,
                    )
                    return "DEFINITE_ERROR", resp, {
                        "attempts": attempt,
                        "resolved_ip": last_ip,
                        "request_id": req_id,
                    }

                last_error = f"Unexpected response type: {resp.get('type')!r}"
            except socket.gaierror as exc:
                last_error = f"DNS resolution failed for {self.host}: {exc}"
                log_client_event(
                    self.log_path,
                    "DNS_ERROR",
                    attempt=attempt,
                    request_id=req_id,
                    host=self.host,
                    detail=str(exc),
                )
            except socket.timeout:
                last_error = f"Timed out after {self.timeout}s waiting for Application ACK"
                log_client_event(
                    self.log_path,
                    "TIMEOUT",
                    attempt=attempt,
                    request_id=req_id,
                    host=self.host,
                    resolved_ip=last_ip,
                )
            except (ConnectionError, OSError, FramingError, ProtocolError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                log_client_event(
                    self.log_path,
                    "COMM_ERROR",
                    attempt=attempt,
                    request_id=req_id,
                    host=self.host,
                    resolved_ip=last_ip,
                    detail=str(exc),
                )
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                    log_client_event(self.log_path, "DISCONNECT", request_id=req_id, attempt=attempt)

            if attempt < self.retries:
                log_client_event(
                    self.log_path,
                    "RETRY_SCHEDULED",
                    next_attempt=attempt + 1,
                    request_id=req_id,
                    delay_seconds=self.retry_delay,
                    reason=last_error,
                )
                time.sleep(self.retry_delay)

        log_client_event(
            self.log_path,
            "OUTCOME_UNCERTAIN",
            attempts=self.retries,
            operation=op,
            request_id=req_id,
            host=self.host,
            last_error=last_error,
        )
        return "UNCERTAIN", None, {
            "attempts": self.retries,
            "resolved_ip": last_ip,
            "request_id": req_id,
            "last_error": last_error,
        }
    # === [/IE_P2 Sec 7.4, 7.5 & 10.1] ===


def make_request_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def print_result(outcome: str, resp: Optional[Dict[str, Any]], meta: Dict[str, Any], as_json: bool) -> int:
    out = {"outcome": outcome, "meta": meta, "response": resp}
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        if outcome == "CONFIRMED" and resp is not None:
            dup_tag = " [DUPLICATE REPLAY]" if resp.get("duplicate") else ""
            print(
                f"[CONFIRMED{dup_tag}] req={meta['request_id']} attempts={meta['attempts']} "
                f"ip={meta['resolved_ip']} server={resp.get('server_host')} -> {resp.get('message')}"
            )
            data = resp.get("data") or {}
            if "incident" in data:
                inc = data["incident"]
                print(
                    f"  Incident {inc['incident_id']}: status={inc['status']} "
                    f"priority={inc['priority']} origin={inc['origin']} cat={inc['category']} "
                    f"desc={inc['description']!r}"
                )
            elif "incidents" in data:
                for inc in data["incidents"]:
                    print(
                        f"  - {inc['incident_id']} | {inc['status']:11s} | {inc['priority']:8s} | "
                        f"{inc['origin']} | {inc['category']} | {inc['description']}"
                    )
        elif outcome == "DEFINITE_ERROR" and resp is not None:
            print(
                f"[DEFINITE_ERROR] req={meta['request_id']} code={resp.get('error_code')} "
                f"-> {resp.get('message')} (not retried)"
            )
        else:
            print(
                f"[UNCERTAIN / UNCONFIRMED] req={meta['request_id']} attempts={meta['attempts']} "
                f"last_error={meta.get('last_error')}\n"
                f"  WARNING: Operation MAY or MAY NOT have committed on the server.\n"
                f"  Safe retry: re-run with --request-id {meta['request_id']}"
            )
    return 0 if outcome == "CONFIRMED" else (2 if outcome == "DEFINITE_ERROR" else 3)


def add_common_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--host", default=DEFAULT_SERVICE_HOST, help=f"Service DNS name (default: {DEFAULT_SERVICE_HOST})")
    p.add_argument("--port", type=int, default=DEFAULT_TCP_PORT, help=f"TCP port (default: {DEFAULT_TCP_PORT})")
    p.add_argument("--timeout", type=float, default=4.0, help="Per-attempt socket timeout in seconds")
    p.add_argument("--retries", type=int, default=3, help="Max bounded attempts on communication/timeout errors")
    p.add_argument("--retry-delay", type=float, default=1.5, help="Delay between retries in seconds")
    p.add_argument("--request-id", default=None, help="Explicit request_id (for repeatable idempotency tests)")
    p.add_argument("--log", default="/lab/app/logs/tcp_client.log", help="Structured client log file")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON output")


def main() -> None:
    parser = argparse.ArgumentParser(description="Hospital TCP Incident Client")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sub = sub.add_parser("submit", help="Submit a new emergency incident report")
    add_common_flags(p_sub)
    p_sub.add_argument("--incident-id", required=True)
    p_sub.add_argument("--origin", default=socket.gethostname())
    p_sub.add_argument("--category", required=True)
    p_sub.add_argument("--priority", required=True, choices=["LOW", "MEDIUM", "HIGH", "CRITICAL"])
    p_sub.add_argument("--description", required=True)

    p_st = sub.add_parser("status", help="Query status of a specific incident (GET_STATUS)")
    add_common_flags(p_st)
    p_st.add_argument("--incident-id", required=True)

    p_ls = sub.add_parser("list", help="List registered incidents (LIST)")
    add_common_flags(p_ls)
    p_ls.add_argument("--origin", default=None)
    p_ls.add_argument("--status", default=None)

    p_hold = sub.add_parser(
        "hold-session",
        help="Scenario 15 helper: keep a TCP session open across a pause, send requests before & after",
    )
    add_common_flags(p_hold)
    p_hold.add_argument("--pause", type=float, default=8.0, help="Seconds to keep TCP session open")
    p_hold.add_argument("--incident-id", default=None, help="Optional incident ID to submit after pause")

    args = parser.parse_args()
    client = TcpIncidentClient(
        host=args.host,
        port=args.port,
        timeout=args.timeout,
        retries=args.retries,
        retry_delay=args.retry_delay,
        log_path=args.log,
    )

    # === [IE_P2 Sec 11.15] Scenario 15 Helper: Hold Existing TCP Socket Open Across DNS Outage ===
    if args.cmd == "hold-session":
        sock, ip = client.open_connection()
        try:
            r1 = {"type": "LIST", "request_id": make_request_id("hold-pre"), "payload": {}}
            resp1 = client.send_on_open_socket(sock, r1)
            print(
                f"PRE_PAUSE_OK ip={ip} count={(resp1.get('data') or {}).get('count')} "
                f"server={resp1.get('server_host')}",
                flush=True,
            )
            time.sleep(args.pause)
            if args.incident_id:
                r2 = {
                    "type": "SUBMIT",
                    "request_id": args.request_id or make_request_id("hold-post"),
                    "payload": {
                        "incident_id": args.incident_id,
                        "origin": socket.gethostname(),
                        "category": "DNS_OUTAGE_TEST",
                        "priority": "MEDIUM",
                        "description": "Submitted over already-established TCP socket while DNS is stopped",
                    },
                }
            else:
                r2 = {"type": "LIST", "request_id": make_request_id("hold-post"), "payload": {}}
            resp2 = client.send_on_open_socket(sock, r2)
            print(
                f"POST_PAUSE_SAME_TCP_OK type={resp2.get('type')} op={resp2.get('operation')} "
                f"msg={resp2.get('message')}",
                flush=True,
            )
        finally:
            sock.close()
        sys.exit(0)
    # === [/IE_P2 Sec 11.15] ===

    if args.cmd == "submit":
        req_id = args.request_id or make_request_id("req-sub")
        request = {
            "type": "SUBMIT",
            "request_id": req_id,
            "payload": {
                "incident_id": args.incident_id,
                "origin": args.origin,
                "category": args.category,
                "priority": args.priority,
                "description": args.description,
            },
        }
    elif args.cmd == "status":
        req_id = args.request_id or make_request_id("req-get")
        request = {
            "type": "GET_STATUS",
            "request_id": req_id,
            "payload": {"incident_id": args.incident_id},
        }
    else:
        req_id = args.request_id or make_request_id("req-lst")
        payload: Dict[str, Any] = {}
        if args.origin:
            payload["origin"] = args.origin
        if args.status:
            payload["status"] = args.status
        request = {"type": "LIST", "request_id": req_id, "payload": payload}

    outcome, resp, meta = client.execute(request)
    sys.exit(print_result(outcome, resp, meta, args.json))


if __name__ == "__main__":
    main()
