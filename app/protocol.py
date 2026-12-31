"""Pure-socket TCP application protocol framing, validation, and canonical hashing.

Wire format (Message Framing — Section 7.2):
    +----------------------+-----------------------------------+
    | 4-byte unsigned BE   | UTF-8 encoded JSON object         |
    | payload length (N)   | exact N bytes (1 <= N <= 1 MiB)   |
    +----------------------+-----------------------------------+

A valid framing header with invalid inner JSON/schema yields a protocol ERROR
frame while keeping the TCP connection alive for subsequent valid messages.
A corrupted framing header (length == 0 or length > MAX_MESSAGE_SIZE) causes a
controlled shutdown of that single connection without affecting other clients.
"""

from __future__ import annotations

import hashlib
import json
import re
import socket
import struct
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# === [IE_P2 Sec 5.5, 6.2, 6.3, 6.5 & 7.2] Service Name, Framing Limits & Incident State Machine ===
DEFAULT_SERVICE_HOST = "dispatch.emergency.test"  # Sec 5.5: fixed DNS service name (no static IP)
DEFAULT_TCP_PORT = 9100

HEADER_FMT = ">I"          # Sec 7.2: 4-byte big-endian unsigned length prefix
HEADER_SIZE = struct.calcsize(HEADER_FMT)
MAX_MESSAGE_SIZE = 1_048_576  # Sec 7.2: 1 MiB max frame limit to prevent OOM/abuse

VALID_OPERATIONS = frozenset({"SUBMIT", "GET_STATUS", "UPDATE", "LIST"})  # Sec 6.3
VALID_PRIORITIES = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})        # Sec 6.2
VALID_STATUSES = frozenset({"RECEIVED", "IN_PROGRESS", "RESOLVED"})        # Sec 6.2
ALLOWED_TRANSITIONS = {                                                    # Sec 6.2: strict linear flow
    "RECEIVED": "IN_PROGRESS",
    "IN_PROGRESS": "RESOLVED",
}

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")             # Sec 6.4: ID format guard
# === [/IE_P2 Sec 5.5, 6.2, 6.3, 6.5 & 7.2] ===


class FramingError(Exception):
    """Raised when the framing header itself is invalid (e.g., 0 or > MAX_MESSAGE_SIZE)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ProtocolError(Exception):
    """Raised when a properly framed message has invalid JSON, fields, or state transition."""

    def __init__(self, code: str, message: str, request_id: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.request_id = request_id


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# === [IE_P2 Sec 7.2 & 7.3] TCP Message Framing (Length-Prefixed Encoder & Per-Connection FrameBuffer) ===
def encode_frame(obj: Dict[str, Any]) -> bytes:
    """Serialize a dict as a 4-byte length-prefixed UTF-8 JSON frame."""
    body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) == 0 or len(body) > MAX_MESSAGE_SIZE:
        raise FramingError("FRAME_TOO_LARGE", f"Encoded payload size {len(body)} out of bounds")
    return struct.pack(HEADER_FMT, len(body)) + body


def encode_raw_frame(raw_body: bytes) -> bytes:
    """Wrap arbitrary raw bytes with a valid 4-byte length header (used for fault tests)."""
    return struct.pack(HEADER_FMT, len(raw_body)) + raw_body


class FrameBuffer:
    """Independent per-connection byte-stream reassembler for TCP sockets (Sections 7.2 & 7.3)."""

    def __init__(self, max_size: int = MAX_MESSAGE_SIZE):
        self._buf = bytearray()
        self.max_size = max_size

    def feed(self, chunk: bytes) -> None:
        if chunk:
            self._buf.extend(chunk)

    def has_pending_bytes(self) -> bool:
        return len(self._buf) > 0

    def pending_len(self) -> int:
        return len(self._buf)

    def extract_frames(self) -> List[bytes]:
        """Extract all complete raw frame payloads currently buffered, keeping any partial tail."""
        frames: List[bytes] = []
        while len(self._buf) >= HEADER_SIZE:
            (length,) = struct.unpack_from(HEADER_FMT, self._buf, 0)
            if length == 0:
                self._buf.clear()
                raise FramingError("INVALID_FRAME", "Zero-length frame header received")
            if length > self.max_size:
                self._buf.clear()
                raise FramingError(
                    "FRAME_TOO_LARGE",
                    f"Frame length {length} exceeds limit {self.max_size} bytes",
                )
            total = HEADER_SIZE + length
            if len(self._buf) < total:
                # Incomplete frame: wait for more bytes on this connection
                break
            payload = bytes(self._buf[HEADER_SIZE:total])
            del self._buf[:total]
            frames.append(payload)
        return frames


def recv_exact(sock: socket.socket, n: int) -> Optional[bytes]:
    """Read exactly n bytes from a blocking/timed socket; return None on clean EOF at byte 0."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            if len(buf) == 0:
                return None
            raise ConnectionError(f"Connection closed mid-frame after {len(buf)}/{n} bytes")
        buf.extend(chunk)
    return bytes(buf)


def recv_one_frame(sock: socket.socket, max_size: int = MAX_MESSAGE_SIZE) -> Optional[Dict[str, Any]]:
    """Client helper: read a single length-prefixed JSON frame from a socket."""
    hdr = recv_exact(sock, HEADER_SIZE)
    if hdr is None:
        return None
    (length,) = struct.unpack(HEADER_FMT, hdr)
    if length == 0 or length > max_size:
        raise FramingError("FRAME_TOO_LARGE", f"Invalid incoming frame length: {length}")
    body = recv_exact(sock, length)
    if body is None:
        raise ConnectionError("Connection closed before frame body arrived")
    try:
        obj = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise ProtocolError("INVALID_JSON", f"Malformed JSON payload: {exc}") from exc
    if not isinstance(obj, dict):
        raise ProtocolError("INVALID_JSON", "Top-level JSON value must be an object")
    return obj
# === [/IE_P2 Sec 7.2 & 7.3] ===


def _require_nonempty_str(d: Dict[str, Any], key: str, max_len: int = 256, request_id: Optional[str] = None) -> str:
    val = d.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ProtocolError("INVALID_FIELDS", f"Field '{key}' must be a non-empty string", request_id)
    val = val.strip()
    if len(val) > max_len:
        raise ProtocolError("INVALID_FIELDS", f"Field '{key}' exceeds max length {max_len}", request_id)
    return val


def _require_id(d: Dict[str, Any], key: str, request_id: Optional[str] = None) -> str:
    val = _require_nonempty_str(d, key, max_len=64, request_id=request_id)
    if not ID_PATTERN.match(val):
        raise ProtocolError(
            "INVALID_ID",
            f"Field '{key}' contains invalid characters or format: {val!r}",
            request_id,
        )
    return val


# === [IE_P2 Sec 6.2, 6.3, 6.4 & 6.5] Request Schema & Operation Validation ===
def parse_and_validate_request(raw_body: bytes) -> Tuple[str, str, Dict[str, Any]]:
    """Parse a framed payload and strictly validate operation, request_id, and payload schema.

    Returns (operation, request_id, normalized_payload).
    """
    try:
        text = raw_body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProtocolError("INVALID_JSON", f"Payload is not valid UTF-8: {exc}", None) from exc

    try:
        msg = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProtocolError("INVALID_JSON", f"Malformed JSON: {exc.msg}", None) from exc

    if not isinstance(msg, dict):
        raise ProtocolError("INVALID_JSON", "Request must be a JSON object", None)

    raw_req_id = msg.get("request_id")
    req_id_hint = raw_req_id if isinstance(raw_req_id, str) else None
    request_id = _require_id(msg, "request_id", request_id=req_id_hint)

    op = msg.get("type")
    if not isinstance(op, str) or not op.strip():
        raise ProtocolError("UNKNOWN_TYPE", "Missing or invalid 'type' field", request_id)
    op = op.strip().upper()
    if op not in VALID_OPERATIONS:
        raise ProtocolError("UNKNOWN_TYPE", f"Unsupported message type: {op!r}", request_id)

    payload = msg.get("payload")
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ProtocolError("INVALID_FIELDS", "Field 'payload' must be a JSON object", request_id)

    if op == "SUBMIT":
        incident_id = _require_id(payload, "incident_id", request_id)
        origin = _require_nonempty_str(payload, "origin", max_len=64, request_id=request_id)
        category = _require_nonempty_str(payload, "category", max_len=64, request_id=request_id)
        priority = _require_nonempty_str(payload, "priority", max_len=16, request_id=request_id).upper()
        if priority not in VALID_PRIORITIES:
            raise ProtocolError(
                "INVALID_FIELDS",
                f"Invalid priority {priority!r}; allowed: {sorted(VALID_PRIORITIES)}",
                request_id,
            )
        description = _require_nonempty_str(payload, "description", max_len=4096, request_id=request_id)
        norm = {
            "incident_id": incident_id,
            "origin": origin,
            "category": category,
            "priority": priority,
            "description": description,
        }
        return op, request_id, norm

    if op == "GET_STATUS":
        incident_id = _require_id(payload, "incident_id", request_id)
        return op, request_id, {"incident_id": incident_id}

    if op == "UPDATE":
        incident_id = _require_id(payload, "incident_id", request_id)
        new_status = _require_nonempty_str(payload, "new_status", max_len=32, request_id=request_id).upper()
        if new_status not in VALID_STATUSES:
            raise ProtocolError(
                "INVALID_TRANSITION",
                f"Unknown target status {new_status!r}; allowed: {sorted(VALID_STATUSES)}",
                request_id,
            )
        note_raw = payload.get("note", "")
        if not isinstance(note_raw, str):
            raise ProtocolError("INVALID_FIELDS", "Optional field 'note' must be a string", request_id)
        note = note_raw.strip()
        if len(note) > 1024:
            raise ProtocolError("INVALID_FIELDS", "Field 'note' exceeds max length 1024", request_id)
        return op, request_id, {
            "incident_id": incident_id,
            "new_status": new_status,
            "note": note,
        }

    # LIST
    norm_list: Dict[str, Any] = {}
    if "origin" in payload and payload["origin"] is not None:
        norm_list["origin"] = _require_nonempty_str(payload, "origin", max_len=64, request_id=request_id)
    if "status" in payload and payload["status"] is not None:
        st = _require_nonempty_str(payload, "status", max_len=32, request_id=request_id).upper()
        if st not in VALID_STATUSES:
            raise ProtocolError("INVALID_FIELDS", f"Invalid status filter {st!r}", request_id)
        norm_list["status"] = st
    return op, request_id, norm_list
# === [/IE_P2 Sec 6.2, 6.3, 6.4 & 6.5] ===


# === [IE_P2 Sec 7.6] Canonical SHA-256 Payload Hash for Duplicate/Conflict Detection ===
def canonical_payload_hash(operation: str, normalized_payload: Dict[str, Any]) -> str:
    """Deterministic SHA-256 fingerprint of an operation + normalized payload for conflict checks."""
    canonical = json.dumps(
        {"type": operation, "payload": normalized_payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
# === [/IE_P2 Sec 7.6] ===


# === [IE_P2 Sec 6.3, 6.5 & 7.4] Application-Layer ACK & ERROR Response Builders ===
def make_ack(
    request_id: str,
    operation: str,
    message: str,
    data: Dict[str, Any],
    server_host: str,
    duplicate: bool = False,
) -> Dict[str, Any]:
    return {
        "type": "ACK",
        "request_id": request_id,
        "operation": operation,
        "duplicate": duplicate,
        "message": message,
        "data": data,
        "server_host": server_host,
        "timestamp": utc_now_iso(),
    }


def make_error(
    request_id: Optional[str],
    error_code: str,
    message: str,
    server_host: str,
) -> Dict[str, Any]:
    return {
        "type": "ERROR",
        "request_id": request_id,
        "error_code": error_code,
        "message": message,
        "server_host": server_host,
        "timestamp": utc_now_iso(),
    }
# === [/IE_P2 Sec 6.3, 6.5 & 7.4] ===
