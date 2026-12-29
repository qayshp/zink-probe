"""Compare explicit JPEG exports with the tracked CAL-02 and CAL-03 rasters."""

import argparse
import hashlib
import json
import math
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageStat, JpegImagePlugin

CHARTS = Path(__file__).resolve().parents[4] / "experiments" / "calibration"


def measure(chart: int, quality: int, path: Path) -> dict:
    data = path.read_bytes()
    with (
        Image.open(CHARTS / f"package-v{chart}" / "source.png") as source,
        Image.open(BytesIO(data), formats=["JPEG"]) as jpeg,
    ):
        if jpeg.size != source.size:
            raise ValueError(f"expected {source.size} pixels, got {jpeg.size}")
        diff = ImageChops.difference(jpeg.convert("RGB"), source.convert("RGB"))
        stats = ImageStat.Stat(diff)
        mse = sum(x * x for x in stats.rms) / 3
        return {
            "chart": chart,
            "quality": quality,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": jpeg.size,
            "sampling": JpegImagePlugin.get_sampling(jpeg),
            "components": jpeg.layer,
            "progressive": bool(jpeg.info.get("progressive")),
            "mae": sum(stats.mean) / 3,
            "max_error": max(high for _, high in diff.getextrema()),
            "psnr": 10 * math.log10(255**2 / mse) if mse else None,
            "quantization_ranges": {
                str(key): [min(table), max(table)]
                for key, table in jpeg.quantization.items()
            },
            "exif_srgb": jpeg.getexif().get_ifd(34665).get(40961),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export",
        action="append",
        required=True,
        nargs=3,
        metavar=("CHART", "QUALITY", "JPEG"),
        help="repeat once per chart (2 or 3) and selected quality (90, 95, 100)",
    )
    rows = {}
    for chart, quality, filename in parser.parse_args().export:
        if chart not in ("2", "3") or quality not in ("90", "95", "100"):
            parser.error("use chart 2 or 3 and quality 90, 95 or 100")
        key = int(chart), int(quality)
        if key in rows:
            parser.error(f"duplicate CAL-0{chart} quality {quality}")
        try:
            rows[key] = measure(*key, Path(filename))
        except OSError:
            parser.error(
                f"cannot read CAL-0{chart} reference or quality {quality} JPEG"
            )
        except ValueError as exc:
            parser.error(str(exc))
    print(json.dumps([rows[key] for key in sorted(rows)], indent=2))


if __name__ == "__main__":
    main()
