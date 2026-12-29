"""Check the historical CAL-02 RFCOMM upload offline, without contacting a printer.

Reads one explicit JSONL trace and the public JPEG. The summary describes
recorded traffic only. It cannot confirm physical output or device state.
"""

import hashlib
import json
import struct
import sys
from collections import Counter, deque
from pathlib import Path

from zink_probe.protocol import (
    ProtocolError,
    RfcommParser,
    check_response,
    validate_request,
)

JPEG = Path(__file__).resolve().parent / "package-v2" / "python.jpg"
SHA256 = "14e1530787508578341510cbdf827352a604d19b1b14039fc3cf785e26078206"
CHUNK = 998
METADATA = {
    "single_print_authorized",
    "upload_complete",
    "print_observation",
    "target_event",
    "first_print_result",
}


class AuditError(ValueError):
    """A failure safe to report without revealing private trace data."""


def require(condition, reason):
    if not condition:
        raise AuditError(reason)


def _exchanges(lines):
    """Match each complete host write to its reply, checking both RX layers."""
    rx = RfcommParser()
    messages = deque()
    request = None
    connected = None  # Before the single connection. False marks its end.
    for line in lines:
        row = json.loads(line)
        event = row["event"]
        if event != "frame":
            require("direction" not in row, "Unrecognized traffic record")
            if event == "connected":
                require(
                    connected is None and row["transport"] == "rfcomm",
                    "Expected one RFCOMM connection",
                )
                connected = True
            elif event == "disconnected":
                require(
                    connected and row["transport"] == "rfcomm", "Unexpected disconnect"
                )
                connected = False
            else:
                require(event in METADATA, "Unexpected trace record")
            continue
        data = bytes.fromhex(row["hex"])
        require(
            connected
            and row["transport"] == "rfcomm"
            and data
            and row["length"] == len(data),
            "Invalid RFCOMM frame",
        )
        kind = row["direction"], row["layer"]
        if kind == ("tx", "wire"):
            require(
                request is None and not messages and not rx.buffer,
                "Overlapping requests",
            )
            tx = RfcommParser()
            sent = tx.feed(data)
            require(
                len(sent) == 1 and not tx.buffer, "Expected one complete host write"
            )
            request = sent[0]
        elif kind == ("rx", "stream_chunk"):
            messages.extend(rx.feed(data))
        elif kind == ("rx", "message"):
            require(
                messages and messages.popleft() == data, "Inconsistent reply layers"
            )
            if data[0] == 0x03:  # Unsolicited target event, never an ACK.
                continue
            require(request is not None, "Unsolicited reply")
            check_response(request, data)
            yield request, data
            request = None
        else:
            raise AuditError("Unexpected frame direction or layer")
    require(
        connected is False and request is None and not messages and not rx.buffer,
        "Incomplete exchange",
    )


def _upload(payload):
    """Expected request and reply pairs for job 12, file handle 3 (FIRST_PRINT.md)."""
    total = len(payload)
    yield b"\x0c\x01" + struct.pack("<I", total), b"\x0d\x03\x0c\x00"
    yield b"\x30\x0c\x00\x03\x01\x01\x0dSELECT-CAL-02", b"\x31"
    for start in range(0, total, CHUNK):
        end = min(start + CHUNK, total)
        status = 2 if end == total else 1
        yield (
            b"\x0e\x03" + payload[start:end],
            struct.pack("<BBBII", 15, 3, status, end, total),
        )


def _summary(lines):
    payload = JPEG.read_bytes()
    require(
        hashlib.sha256(payload).hexdigest() == SHA256, "CAL-02 reference JPEG changed"
    )
    upload = _upload(payload)
    expected = next(upload)
    handles = set()
    counts = Counter()
    for request, reply in _exchanges(lines):
        opcode = request[0]
        counts[f"{opcode:02x}"] += 1
        if opcode in (0x0C, 0x30, 0x0E):
            require(expected == (request, reply), "Unexpected CAL-02 write or reply")
            expected = next(upload, None)
            continue
        require(not counts["0c"] or expected is None, "Interrupted CAL-02 upload")
        validate_request(request, read_handles=handles)
        if opcode == 0x2A:
            require(len(reply) == 3, "Invalid feature discovery")
            handles = {reply[1]}
        elif opcode == 0x28:
            require(
                len(reply) >= 6 and reply[1] == request[1], "Invalid capability read"
            )
            if int.from_bytes(reply[2:6], "little") == 0:
                handles.clear()
    require(expected is None, "Incomplete CAL-02 upload")
    return {
        "payload_sha256": SHA256,
        "payload_bytes": len(payload),
        "copies": 1,
        "opcode_counts": dict(counts),
        "chunks": counts["0e"],
        "last_chunk_payload": len(payload) - CHUNK * (counts["0e"] - 1),
        "all_upload_ack_offsets_verified": True,
    }


def audit(path: Path) -> dict:
    """Never follow paths embedded in the trace or include trace contents in errors."""
    try:
        require(
            path.suffix.lower() == ".jsonl"
            and not str(path).startswith(("//", "\\\\"))
            and path.is_file(),
            "Expected a local JSONL file",
        )
        with path.open(encoding="utf-8") as lines:
            return _summary(lines)
    except AuditError:
        raise
    except (OSError, KeyError, TypeError, ValueError, RecursionError, ProtocolError):
        # The protocol library includes raw bytes in some error messages.
        raise AuditError(
            "Unreadable trace, invalid exchange or disallowed request"
        ) from None


def main(args):
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print("Usage: python -B audit_cal02.py TRACE.jsonl\n" + __doc__)
        return 0 if len(args) == 1 else 2
    try:
        print(json.dumps(audit(Path(args[0])), indent=2))
    except AuditError as error:
        print(f"CAL-02 audit failed. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
