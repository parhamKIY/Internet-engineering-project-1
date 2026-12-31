"""Pure-socket UDP Emergency Instruction protocol definitions and validation (Section 9).

Datagram format: single UTF-8 JSON object (<= 8192 bytes, well within Ethernet MTU).
Message types:
  - INSTRUCTION       : Command Center -> Hospital (alert_id, incident_id, destination, priority, instruction)
  - INSTRUCTION_ACK   : Hospital -> Command Center (alert_id, incident_id, receiver, status, duplicate)
  - INSTRUCTION_ERROR : Hospital -> Command Center (alert_id, receiver, error_code, message)
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, Tuple

# === [IE_P2 Sec 9.1] Independent UDP Service Port, Size Limit & Validation Schema ===
DEFAULT_UDP_PORT = 9200
MAX_DATAGRAM_SIZE = 8192

VALID_UDP_PRIORITIES = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
# === [/IE_P2 Sec 9.1] ===


class UdpProtocolError(Exception):
    def __init__(self, code: str, message: str, alert_id: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.alert_id = alert_id


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def encode_datagram(obj: Dict[str, Any]) -> bytes:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_DATAGRAM_SIZE:
        raise UdpProtocolError("DATAGRAM_TOO_LARGE", f"Datagram size {len(raw)} exceeds {MAX_DATAGRAM_SIZE}")
    return raw


def decode_datagram(raw: bytes) -> Dict[str, Any]:
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise UdpProtocolError("INVALID_JSON", f"Malformed UDP JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise UdpProtocolError("INVALID_JSON", "UDP datagram payload must be a JSON object")
    return obj


def _req_str(d: Dict[str, Any], key: str, max_len: int = 256, alert_id: str | None = None) -> str:
    v = d.get(key)
    if not isinstance(v, str) or not v.strip():
        raise UdpProtocolError("INVALID_FIELDS", f"Field '{key}' must be a non-empty string", alert_id)
    v = v.strip()
    if len(v) > max_len:
        raise UdpProtocolError("INVALID_FIELDS", f"Field '{key}' exceeds max length {max_len}", alert_id)
    return v


def _req_id(d: Dict[str, Any], key: str, alert_id: str | None = None) -> str:
    v = _req_str(d, key, max_len=64, alert_id=alert_id)
    if not ID_PATTERN.match(v):
        raise UdpProtocolError("INVALID_ID", f"Invalid identifier '{key}': {v!r}", alert_id)
    return v


# === [IE_P2 Sec 9.1] INSTRUCTION Required Fields Validation (6 mandatory fields) ===
def validate_instruction(msg: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Validate incoming INSTRUCTION datagram. Returns (alert_id, normalized_fields)."""
    mtype = msg.get("type")
    if not isinstance(mtype, str) or mtype.strip().upper() != "INSTRUCTION":
        raise UdpProtocolError("UNKNOWN_TYPE", f"Expected type INSTRUCTION, got {mtype!r}")

    raw_aid = msg.get("alert_id") if isinstance(msg.get("alert_id"), str) else None
    alert_id = _req_id(msg, "alert_id", alert_id=raw_aid)
    incident_id = _req_id(msg, "incident_id", alert_id=alert_id)
    destination = _req_str(msg, "destination", max_len=128, alert_id=alert_id).lower()
    priority = _req_str(msg, "priority", max_len=16, alert_id=alert_id).upper()
    if priority not in VALID_UDP_PRIORITIES:
        raise UdpProtocolError(
            "INVALID_FIELDS",
            f"Invalid priority {priority!r}; allowed: {sorted(VALID_UDP_PRIORITIES)}",
            alert_id,
        )
    instruction = _req_str(msg, "instruction", max_len=2048, alert_id=alert_id)
    norm = {
        "alert_id": alert_id,
        "incident_id": incident_id,
        "destination": destination,
        "priority": priority,
        "instruction": instruction,
    }
    return alert_id, norm
# === [/IE_P2 Sec 9.1] ===


# === [IE_P2 Sec 9.4] Canonical Instruction Hash for Duplicate/Conflict Detection ===
def instruction_hash(norm: Dict[str, Any]) -> str:
    """Deterministic SHA-256 over immutable instruction semantics (excludes attempt/timestamp)."""
    canonical = json.dumps(norm, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
# === [/IE_P2 Sec 9.4] ===


# === [IE_P2 Sec 9.1 & 9.2] UDP INSTRUCTION, INSTRUCTION_ACK & INSTRUCTION_ERROR Builders ===
def make_instruction_msg(
    alert_id: str,
    incident_id: str,
    destination: str,
    priority: str,
    instruction: str,
    sender_host: str,
    attempt: int,
) -> Dict[str, Any]:
    return {
        "type": "INSTRUCTION",
        "alert_id": alert_id,
        "incident_id": incident_id,
        "destination": destination.lower(),
        "priority": priority.upper(),
        "instruction": instruction,
        "sender_host": sender_host,
        "attempt": attempt,
        "timestamp": utc_now_iso(),
    }


def make_instruction_ack(
    alert_id: str,
    incident_id: str,
    receiver: str,
    receiver_host: str,
    duplicate: bool = False,
) -> Dict[str, Any]:
    return {
        "type": "INSTRUCTION_ACK",
        "alert_id": alert_id,
        "incident_id": incident_id,
        "receiver": receiver.lower(),
        "receiver_host": receiver_host,
        "status": "ACCEPTED",
        "duplicate": duplicate,
        "message": (
            f"Duplicate instruction {alert_id} recognized; ACK resent without re-execution"
            if duplicate
            else f"Instruction {alert_id} received and executed once"
        ),
        "timestamp": utc_now_iso(),
    }


def make_instruction_error(
    alert_id: str | None,
    receiver: str,
    receiver_host: str,
    error_code: str,
    message: str,
) -> Dict[str, Any]:
    return {
        "type": "INSTRUCTION_ERROR",
        "alert_id": alert_id,
        "receiver": receiver.lower(),
        "receiver_host": receiver_host,
        "error_code": error_code,
        "message": message,
        "timestamp": utc_now_iso(),
    }
# === [/IE_P2 Sec 9.1 & 9.2] ===
