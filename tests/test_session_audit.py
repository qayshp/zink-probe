"""Synthetic diagnostic archives. Never open a connection."""

import json
import runpy
import sys
from pathlib import Path

import pytest

from zink_probe.protocol import ProtocolError, encode_rfcomm

SCRIPT = runpy.run_path(str(Path(__file__).parents[1] / "experiments/audit_session.py"))
audit, main = SCRIPT["audit"], SCRIPT["main"]


def frame(data, transport="ble", *, rx=False):
    return {
        "event": "frame",
        "transport": transport,
        "direction": "rx" if rx else "tx",
        "layer": "message" if rx else "wire",
        "length": len(data),
        "hex": data.hex(),
    }


def test_aggregate_counts_and_recorded_outcome_are_separate():
    request = encode_rfcomm(b"\x04\x01")
    entries = [
        frame(b"\x01\x04"),
        frame(b"\x82\x01"),
        frame(b"\0"),
        frame(request[:3], "rfcomm"),
        frame(request[3:] + request, "rfcomm"),
    ]
    assert audit(entries)["status_matches"] is None
    result = audit(
        entries
        + [
            {"event": "observation", "ble": 1, "rfcomm": 2},
            {
                "event": "result",
                "ok": False,
                "ble": {"identity": "private"},
                "rfcomm": {"identity": "private"},
            },
        ]
    )
    assert result["requests"] == {"ble": 1, "rfcomm": 2}
    assert result["ble_fragment_acks"] == 1
    assert result["identity_matches"] and "private" not in json.dumps(result)
    assert result["status_matches"] is result["probe_reported_success"] is False


def test_reads_require_current_handle_on_same_transport():
    tx = frame(b"\x81\x28\x03\x01")
    opened = frame(b"\x2b\x03\x02", rx=True)
    closed = frame(b"\x29\x03" + bytes(4), rx=True)
    assert audit([opened, tx, closed])["opcodes"] == {"28": 1}
    for previous in (
        [],
        [dict(opened, transport="rfcomm")],
        [opened, closed],
        [opened, {"event": "disconnected", "transport": "ble"}],
    ):
        with pytest.raises(ProtocolError):
            audit([*previous, tx])


def test_only_recognize_explicit_grants_in_settings_archives():
    grant = {"event": "config_write_grant", "requests": ["1c010300", "1c010500"]}
    write = frame(bytes.fromhex("811c010300"))
    revoke = {"event": "config_write_revoke"}
    rows = [grant, write, revoke]
    with pytest.raises(ValueError):
        audit(rows)
    assert audit(rows, settings=True)["settings_writes"] == 1
    for invalid in (
        [grant, write],
        [*rows, write],
        [write],
        [grant, frame(bytes.fromhex("811c010a00")), revoke],
        [grant, frame(bytes.fromhex("810c0100000000")), revoke],
    ):
        with pytest.raises((ValueError, ProtocolError)):
            audit(invalid, settings=True)


@pytest.mark.parametrize(
    "bad",
    [
        frame(b"\x01\x04"),
        frame(b"HP+", "rfcomm"),
        frame(b"\x81\x04\x01") | {"length": 4},
    ],
)
def test_truncated_diagnostic(bad):
    with pytest.raises(ValueError):
        audit([frame(b"\x81\x04\x01"), bad])


def test_cli_suppresses_error_bytes_and_paths(tmp_path, monkeypatch, capsys):
    path = tmp_path / "private-session.jsonl"
    raw = b"\x81\x0cprivate"
    path.write_text(json.dumps(frame(raw)), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["audit_session.py", str(path)])
    with pytest.raises(SystemExit) as failure:
        main()
    output = capsys.readouterr()
    assert failure.value.code == 2 and not output.out
    assert raw[1:].hex() not in output.err and str(path) not in output.err
