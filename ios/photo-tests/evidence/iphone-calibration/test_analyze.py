"""Exercise the comparison CLI with generated images and no phone."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, HERE / "analyze.py", *args],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def test_synthetic_exports(self):
        charts = HERE.parents[3] / "experiments" / "calibration"
        for chart in (2, 3):
            with Image.open(charts / f"package-v{chart}" / "source.png") as image:
                image.save(self.root / f"{chart}.jpg", quality=100, subsampling=0)
        result = self.run_cli(
            "--export", "3", "100", "3.jpg", "--export", "2", "100", "2.jpg"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual([row["chart"] for row in rows], [2, 3])
        fields = json.loads((HERE / "results.json").read_text())[0].keys()
        for row in rows:
            data = (self.root / f"{row['chart']}.jpg").read_bytes()
            self.assertEqual(row.keys(), fields)
            self.assertEqual(row["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(row["bytes"], len(data))
            self.assertEqual(row["sampling"], 0)
            self.assertLess(row["mae"], 1)
            self.assertGreater(row["psnr"], 40)

    def test_rejects_wrong_size_and_non_jpeg(self):
        for name in ("small.jpg", "other.png"):
            Image.new("RGB", (8, 8)).save(self.root / name)
            result = self.run_cli("--export", "2", "90", name)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
