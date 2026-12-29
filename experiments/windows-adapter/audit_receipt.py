"""Check one completed queue job from four explicit, offline archive copies."""

import hashlib
import json
import sqlite3
import struct
import sys
from contextlib import closing
from pathlib import Path

from zink_probe.protocol import RfcommParser


def require(condition):
    if not condition:
        raise ValueError("Inconsistent archive")


def exchanges(lines, counts):
    incoming = RfcommParser()
    pending = None
    for line in lines:
        row = json.loads(line)
        if row["event"] != "frame":
            continue
        data = bytes.fromhex(row["hex"])
        require(
            row["transport"] == "job-stream" and data and len(data) == row["length"]
        )
        kind = row["direction"], row["layer"]
        if kind == ("tx", "wire"):
            require(pending is None and not incoming.buffer)
            outgoing = RfcommParser()
            messages = outgoing.feed(data)
            require(len(messages) == 1 and not outgoing.buffer)
            pending = messages[0]
            continue
        require(kind == ("rx", "stream_chunk"))
        for reply in incoming.feed(data):
            if reply[0] == 3:
                counts["events"] += 1
                continue
            require(pending is not None and reply[0] == pending[0] + 1)
            counts["replies"] += 1
            yield pending, reply
            pending = None
    require(pending is None and not incoming.buffer)


def mutations(db, job):
    rows = db.execute(
        "SELECT record FROM history WHERE job=? ORDER BY seq", (job["local_id"],)
    )
    last = None
    for (encoded,) in rows:
        last = json.loads(encoded)
        require(last["local_id"] == job["local_id"])
        if last["state"] == "request_pending":
            require(isinstance(last["pending"], dict))
            yield last["pending"]
    require(last == job)


def check_trace(lines, job, requests):
    counts = {"replies": 0, "events": 0, "print_starts": 0, "upload_chunks": 0}
    digest = hashlib.sha256()
    size, handle, job_id = job["bytes"], job["file_handle"], job["job_id"]
    offset, expected = 0, 0x0C
    for request, reply in exchanges(lines, counts):
        opcode = request[0]
        if opcode not in (0x0C, 0x30, 0x0E):
            continue
        require(opcode == expected)
        require(
            next(requests)
            == {
                "opcode": opcode,
                "length": len(request),
                "offset": offset,
                "sha256": hashlib.sha256(request).hexdigest(),
            }
        )
        if opcode == 0x0C:  # PrintStart
            require(request == struct.pack("<BBI", 0x0C, 1, size))
            require(reply == struct.pack("<BBH", 0x0D, handle, job_id))
            counts["print_starts"] += 1
            expected = 0x30
        elif opcode == 0x30:  # One copy of this job
            require(
                request[1:5] == struct.pack("<HBB", job_id, 3, 1) and reply == b"\x31"
            )
            expected = 0x0E
        else:
            require(request[1] == handle)
            digest.update(request[2:])
            offset += len(request) - 2
            ack, status, received, total = struct.unpack("<BBII", reply[1:])
            require(ack == handle and received == offset <= total == size)
            require(status in (1, 2) and (status != 2 or offset == size))
            counts["upload_chunks"] += 1
            if status == 2:
                expected = None
    require(expected is None and digest.hexdigest() == job["sha256"])
    require(next(requests, None) is None)
    return counts


def audit(result, preparation, frames, journal):
    try:
        for path in (result, preparation, frames, journal):
            require(path.is_file() and not path.is_symlink())
        # Immutable SQLite reads can silently ignore changes in a sidecar.
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = journal.with_name(journal.name + suffix)
            require(not sidecar.exists() and not sidecar.is_symlink())
        receipt = json.loads(result.read_bytes())
        encoding = json.loads(preparation.read_bytes())["encoding"]
        require(receipt["mode"] in ("live", "simulated"))
        require(receipt["error"] is None and receipt["close_error"] is None)
        # A standalone snapshot only. Never open the writable JobJournal.
        uri = journal.absolute().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            state, encoded = db.execute(
                "SELECT state, record FROM jobs WHERE id=?", (receipt["local_id"],)
            ).fetchone()
            job = json.loads(encoded)
            require(state == job["state"] == receipt["state"] == "completed")
            require(
                job["local_id"] == receipt["local_id"]
                and job["job_id"] == receipt["job_id"]
            )
            require(
                job["copies"] == 1 and job["pending"] is None and job["error"] is None
            )
            require(job["upload_acknowledged"] is True and job["seen_printing"] is True)
            before, after = job["baseline"], job["last_observation"]
            require(after["pages"] == before["pages"] + 1)
            require(after["calibrations"] == before["calibrations"])
            require(job["sha256"] == receipt["sha256"] == encoding["sha256"])
            size = job["bytes"]
            require(0 < size == encoding["bytes"] == receipt["jpeg_bytes"])
            require(size == receipt["acknowledged_bytes"] == job["acknowledged_bytes"])
            with frames.open(encoding="utf-8") as lines:
                counts = check_trace(lines, job, mutations(db, job))
        return {"simulated": receipt["mode"] == "simulated", **counts}
    except Exception:
        # File, protocol and SQLite exceptions can contain paths or private bytes.
        raise ValueError("Receipt audit failed. Check the archived inputs.") from None


def main(args):
    if len(args) != 4:
        print(
            "Usage: audit_receipt.py RESULT PREPARATION FRAMES JOURNAL", file=sys.stderr
        )
        return 2
    try:
        print(json.dumps(audit(*map(Path, args))))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
