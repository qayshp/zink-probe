import json
import runpy
import shutil
import sqlite3
import struct
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pytest

from zink_probe import ipp_worker

SCRIPT = Path(__file__).parents[1] / "experiments/windows-adapter/audit_receipt.py"
main = runpy.run_path(str(SCRIPT))["main"]


@pytest.fixture(scope="module")
def simulated_job(tmp_path_factory):
    pytest.importorskip("PIL")
    root = tmp_path_factory.mktemp("simulation")
    config = root / "config.json"
    config.write_text(
        json.dumps({"schema": 1, "mode": "simulated", "data_dir": str(root)})
    )
    key = str(uuid4())
    raster = root / "incoming" / f"{key}.rgb"
    raster.parent.mkdir()
    raster.write_bytes(b"ZRGB" + struct.pack(">II", 64, 96) + bytes(64 * 96 * 3))
    code, result = ipp_worker.process(config, raster, key, 5)
    assert code == 0 and result["payload_bytes_match"]
    job = root / "jobs" / key
    return (
        job / "result.json",
        job / "preparation.json",
        job / "frames.jsonl",
        root / "jobs.sqlite",
    )


@pytest.fixture
def archive(simulated_job, tmp_path):
    return [
        shutil.copyfile(path, tmp_path / ("private #" + path.name))
        for path in simulated_job
    ]


def test_cross_checks_fragmented_replies_events_and_journal(archive, tmp_path, capsys):
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert main(archive) == 0
    out, err = capsys.readouterr()
    report = json.loads(out)
    assert set(report) == {
        "simulated",
        "print_starts",
        "replies",
        "events",
        "upload_chunks",
    }
    assert report["simulated"] is True and report["print_starts"] == 1
    assert report["replies"] == report["events"] > report["upload_chunks"] > 1
    assert err == ""
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


def rejected(archive, capsys):
    assert main(archive) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err == "Receipt audit failed. Check the archived inputs.\n"


@pytest.mark.parametrize(
    "fault", ["overlap", "pending", "partial", "reply", "length", "magic", "ack"]
)
def test_rejects_uncorrelated_or_damaged_wire(archive, capsys, fault):
    frames = archive[2]
    rows = [json.loads(line) for line in frames.read_text().splitlines()]
    first = next(i for i, row in enumerate(rows) if row.get("direction") == "tx")
    if fault == "overlap":
        rows.insert(first, rows[first])
    elif fault == "pending":
        rows.append(rows[first])
    elif fault == "partial":
        rows.append(dict(rows[first], direction="rx", hex="4850", length=2))
    elif fault == "reply":
        rows[first] = dict(rows[first], hex="48502b01012c", length=6)
    elif fault == "length":
        rows[first]["length"] += 1
    elif fault == "magic":
        rows[first] = dict(rows[first], hex=b"private".hex(), length=7)
    else:
        # The simulator coalesces an event with each short FileWrite reply.
        ack = next(
            row
            for row in rows
            if row.get("direction") == "rx" and "48502b010b0f" in row["hex"]
        )
        ack["hex"] = ack["hex"][:-8] + "00000000"
    frames.write_text("".join(json.dumps(row) + "\n" for row in rows))
    rejected(archive, capsys)


@pytest.mark.parametrize(
    "fault", ["missing", "result", "preparation", "history", "journal"]
)
def test_rejects_inconsistent_archive_without_leaking_inputs(archive, capsys, fault):
    result, preparation, _, journal = archive
    if fault == "missing":
        journal.unlink()
    elif fault == "result":
        result.write_text(
            json.dumps(dict(json.loads(result.read_bytes()), error="private"))
        )
    elif fault == "preparation":
        preparation.write_text(json.dumps({"encoding": {"sha256": "private"}}))
    else:
        with closing(sqlite3.connect(journal)) as db:
            if fault == "history":
                db.execute("DELETE FROM history WHERE record LIKE '%request_pending%'")
            else:
                db.execute("UPDATE jobs SET state='private'")
            db.commit()
    rejected(archive, capsys)
    if fault == "missing":
        assert not journal.exists()


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_requires_standalone_snapshot(archive, capsys, suffix):
    journal = archive[-1]
    journal.with_name(journal.name + suffix).touch()
    rejected(archive, capsys)


def test_no_automatic_discovery_or_echo_of_extra_arguments(capsys):
    assert main([]) == main(["private"] * 5) == 2
    out, err = capsys.readouterr()
    assert not out and "private" not in err
