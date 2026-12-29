"""Audit one archived Select diagnostic JSONL session offline. Print counts only."""

import argparse
import json
from collections import Counter
from pathlib import Path

from zink_probe.protocol import (
    BleAssembler,
    ProtocolError,
    RfcommParser,
    safe_config_write,
    validate_request,
)


def audit(rows, *, settings=False):
    handles = {"ble": set(), "rfcomm": set()}
    ble, rfcomm = BleAssembler(), RfcommParser()
    counts, opcodes = Counter(), Counter()
    grants = ()
    acks = observations = events = 0
    match = True
    result = None
    for row in rows:
        event = row["event"]
        if event == "result":
            if result is not None:
                raise ValueError("Use one session")
            result = row
        elif event == "observation":
            observations += 1
            match &= row["ble"] == row["rfcomm"]
        elif event == "target_event":
            events += 1
        elif event in ("connected", "disconnected"):
            handles[row["transport"]].clear()
            if ble.buffer or rfcomm.buffer:
                raise ValueError("Incomplete request at connection boundary")
        elif event == "config_write_grant":
            if not settings or grants or ble.buffer or rfcomm.buffer:
                raise ValueError("Unexpected grant")
            grants = tuple(bytes.fromhex(v) for v in row["requests"])
            if (
                len(grants) != 2
                or not all(map(safe_config_write, grants))
                or grants[0][1] != grants[1][1]
            ):
                raise ValueError("Expected one setting and its restore value")
        elif event == "config_write_revoke":
            if not grants or ble.buffer or rfcomm.buffer:
                raise ValueError("Unexpected revoke")
            grants = ()
        elif event == "frame":
            transport = row["transport"]
            active = handles[transport]
            data = bytes.fromhex(row["hex"])
            if not data or len(data) != row["length"]:
                raise ValueError("Bad length")
            if row["direction"] == "rx":
                # Match the probe's decoded feature-discovery and file-read replies.
                if row["layer"] == "message":
                    if data[0] == 0x2B and len(data) == 3:
                        active.add(data[1])
                    elif data[0] == 0x29 and len(data) >= 6 and data[2:6] == bytes(4):
                        active.discard(data[1])
                continue
            if row["direction"] != "tx" or row["layer"] != "wire":
                raise ValueError("Unexpected frame")
            if transport == "ble":
                if data == b"\x00":
                    acks += 1
                    continue
                message, _ = ble.feed(data, 0)
                messages = [] if message is None else [message]
            else:
                messages = rfcomm.feed(data)
            for message in messages:
                validate_request(message, active, grants)
                counts[transport] += 1
                opcodes[f"{message[0]:02x}"] += 1
    if not counts or grants or ble.buffer or rfcomm.buffer:
        raise ValueError("Empty or unfinished request stream")
    report = {
        "requests": dict(counts),
        "opcodes": dict(sorted(opcodes.items())),
        "settings_writes": opcodes["1c"],
        "ble_fragment_acks": acks,
        "target_events": events,
        "observations": observations,
        "status_matches": match if observations else None,
    }
    if result is not None:
        report["probe_reported_success"] = result.get("ok") is True
        for key in ("identity", "configuration", "capabilities"):
            left, right = (result.get(side, {}).get(key) for side in handles)
            if key == "capabilities":
                left, right = ((v or {}).get("raw_hex") for v in (left, right))
            if left is not None and right is not None:
                report[key + "_matches"] = left == right
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument(
        "--settings-test",
        action="store_true",
        help="also recognize recorded, time-limited settings-test grants",
    )
    args = parser.parse_args()
    try:
        with args.trace.open(encoding="utf-8") as stream:
            report = audit(map(json.loads, stream), settings=args.settings_test)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ProtocolError):
        # The protocol parser includes original message bytes in its exceptions.
        parser.error(
            "Invalid or unsupported diagnostic log, or request outside policy."
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
