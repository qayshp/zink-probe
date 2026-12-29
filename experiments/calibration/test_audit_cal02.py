"""Synthetic RFCOMM trace tests. No sender, private log or hardware required."""

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import audit_cal02


def wire(data):
    if len(data) <= 255:
        return b"HP+\x01" + bytes([len(data)]) + data
    return b"HP+\x02" + struct.pack("<H", len(data)) + data


def frame(direction, layer, data):
    return dict(
        event="frame",
        transport="rfcomm",
        direction=direction,
        layer=layer,
        hex=data.hex(),
        length=len(data),
    )


def transcript(pairs):
    yield dict(event="connected", transport="rfcomm", identity="PRIVATE")
    for request, reply in pairs:
        yield frame("tx", "wire", wire(request))
        yield frame("rx", "stream_chunk", wire(reply))
        yield frame("rx", "message", reply)
    yield dict(event="disconnected", transport="rfcomm")


def upload():
    data = audit_cal02.JPEG.read_bytes()
    yield struct.pack("<BBI", 12, 1, 117204), bytes([13, 3, 12, 0])
    yield bytes([48, 12, 0, 3, 1, 1, 13]) + b"SELECT-CAL-02", bytes([49])
    for n in range(118):
        chunk = data[n * 998 : (n + 1) * 998]
        position = n * 998 + len(chunk)
        ack = struct.pack("<BBBII", 15, 3, 1 if n < 117 else 2, position, 117204)
        yield bytes([14, 3]) + chunk, ack


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "PRIVATE.jsonl"
        self.pairs = list(upload())

    def save(self, rows):
        self.path.write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
        )

    def reject(self, rows):
        self.save(rows)
        with self.assertRaises(audit_cal02.AuditError):
            audit_cal02.audit(self.path)

    def test_public_evidence_and_split_coalesced_rx(self):
        rows = list(transcript(self.pairs))
        event = bytes([3, 1, 0, 7])
        stream = wire(event) + wire(self.pairs[0][1])
        rows[2:3] = [
            frame("rx", "stream_chunk", stream[:3]),
            frame("rx", "stream_chunk", stream[3:]),
            frame("rx", "message", event),
        ]
        self.save(rows)
        before = self.path.read_bytes()
        report = audit_cal02.audit(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        evidence = audit_cal02.JPEG.with_name("first-print-evidence.json")
        public = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(report.pop("opcode_counts"), {"0c": 1, "30": 1, "0e": 118})
        self.assertEqual(
            report,
            {
                key: public[key]
                for key in (
                    "payload_bytes",
                    "payload_sha256",
                    "copies",
                    "chunks",
                    "last_chunk_payload",
                    "all_upload_ack_offsets_verified",
                )
            },
        )

    def test_reads_require_a_live_discovered_handle(self):
        discover = (b"\x2a", b"\x2b\x07\x01")
        read = (b"\x28\x07\x01", b"\x29\x07" + bytes(4))
        self.save(transcript([discover, read, *self.pairs]))
        self.assertEqual(audit_cal02.audit(self.path)["opcode_counts"]["28"], 1)
        for prefix in ([read], [discover, read, read], [(b"\x1c\x04\x00", b"\x1d")]):
            self.reject(transcript(prefix + self.pairs))

    def test_order_duplicates_missing_and_interleaved_requests(self):
        start, props, *chunks = self.pairs
        for pairs in (
            [props, start, *chunks],
            [start, *self.pairs],
            self.pairs[:-1],
            [*self.pairs, chunks[-1]],
            [start, (b"\x2c", b"\x2d"), props, *chunks],
        ):
            self.reject(transcript(pairs))

    def test_changed_payload_properties_handles_offsets_status_and_total(self):
        for index, side, byte in [
            (0, 0, 1),
            (0, 1, 2),
            (1, 0, 5),
            (2, 0, 1),
            (2, 0, 123),
            (2, 1, 1),
            (2, 1, 2),
            (2, 1, 3),
            (2, 1, 7),
            (-1, 1, 2),
        ]:
            with self.subTest(index=index, side=side, byte=byte):
                pairs = self.pairs.copy()
                pair = list(pairs[index])
                changed = bytearray(pair[side])
                # Swap the two legal ACK statuses to test premature/late completion.
                changed[byte] ^= 3 if side == 1 and byte == 2 and index != 0 else 1
                pair[side] = bytes(changed)
                pairs[index] = tuple(pair)
                self.reject(transcript(pairs))

    def test_mismatched_reply_layers_overlaps_and_incomplete_frames(self):
        rows = list(transcript(self.pairs))
        self.reject(rows[:3] + [frame("rx", "message", b"\x0d")] + rows[4:])
        self.reject(rows[:2] + [rows[4]] + rows[2:4] + rows[5:])
        self.reject(rows[:-1] + [frame("tx", "wire", b"HP+"), rows[-1]])
        self.reject(rows[:-2] + [rows[-1]])
        self.reject(rows + rows[:1] + rows[-1:])
        self.reject(rows + [{"event": "gatt_write_request"}])

    def test_private_errors_and_embedded_paths(self):
        self.save(transcript(self.pairs))
        pointer = self.path.with_name("result.jsonl")
        pointer.write_text(json.dumps({"log": str(self.path)}), encoding="utf-8")
        errors = io.StringIO()
        with redirect_stdout(errors), redirect_stderr(errors):
            self.assertNotEqual(audit_cal02.main([]), 0)
            self.assertNotEqual(audit_cal02.main([str(pointer)]), 0)
            self.save(transcript([(b"\x10PRIVATE", b"\x11"), *self.pairs]))
            self.assertNotEqual(audit_cal02.main([str(self.path)]), 0)
            self.assertNotEqual(
                audit_cal02.main([str(self.path.with_name("PRIVATE-missing.jsonl"))]), 0
            )
        self.assertNotIn("PRIVATE", errors.getvalue())
        self.assertNotIn(b"PRIVATE".hex(), errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
