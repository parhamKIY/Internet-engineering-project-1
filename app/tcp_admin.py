#!/usr/bin/env python3
"""Command Center Admin CLI for incident status transitions (UPDATE) and queries (Section 6.3).

Connects over pure TCP using DNS resolution (default: dispatch.emergency.test:9100),
never hardcoded IP addresses. Preserves request_id across retries and rejects invalid
transitions deterministically without automatic retry.
"""

from __future__ import annotations

import argparse
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from tcp_client import TcpIncidentClient, add_common_flags, make_request_id, print_result


# === [IE_P2 Sec 5.5, 6.2 & 6.3] Command Center Admin CLI (UPDATE / GET_STATUS / LIST via DNS) ===
def main() -> None:
    parser = argparse.ArgumentParser(description="Command Center Admin CLI (TCP Incident Management)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_upd = sub.add_parser("update", help="Transition incident status (RECEIVED -> IN_PROGRESS -> RESOLVED)")
    add_common_flags(p_upd)
    p_upd.add_argument("--incident-id", required=True)
    p_upd.add_argument("--status", required=True, help="Target status: IN_PROGRESS or RESOLVED")
    p_upd.add_argument("--note", default="", help="Optional operator note")

    p_st = sub.add_parser("status", help="Inspect a single incident (GET_STATUS)")
    add_common_flags(p_st)
    p_st.add_argument("--incident-id", required=True)

    p_ls = sub.add_parser("list", help="List all incidents (LIST)")
    add_common_flags(p_ls)
    p_ls.add_argument("--origin", default=None)
    p_ls.add_argument("--status", default=None)

    args = parser.parse_args()
    client = TcpIncidentClient(
        host=args.host,
        port=args.port,
        timeout=args.timeout,
        retries=args.retries,
        retry_delay=args.retry_delay,
        log_path=args.log,
    )

    if args.cmd == "update":
        req_id = args.request_id or make_request_id("req-upd")
        request = {
            "type": "UPDATE",
            "request_id": req_id,
            "payload": {
                "incident_id": args.incident_id,
                "new_status": args.status,
                "note": args.note,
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
        payload = {}
        if args.origin:
            payload["origin"] = args.origin
        if args.status:
            payload["status"] = args.status
        request = {"type": "LIST", "request_id": req_id, "payload": payload}

    outcome, resp, meta = client.execute(request)
    sys.exit(print_result(outcome, resp, meta, args.json))
# === [/IE_P2 Sec 5.5, 6.2 & 6.3] ===


if __name__ == "__main__":
    main()
