"""Feed a fixed JPEG directly to the verified Windows capture listener."""

import hashlib
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw


def main(root, port, layout, phase):
    if not (
        __debug__
        and os.name == "nt"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    ):
        raise SystemExit(
            "Requires an unoptimized Python on a disposable Windows runner"
        )
    trial = Path(os.environ["ZINK_TRIAL"])
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
    from smoke import attribute, exchange, wait_job

    # The caller also checks the scheduled action, process and port ownership.
    config = json.loads((root / "config.json").read_text(encoding="utf-8-sig"))
    assert root.is_relative_to(Path(os.environ["TEMP"]).resolve())
    assert root.name == config["mode"] == "capture"
    assert not config.get("address") and not config.get("device_id")
    assert config["preparation_mode"] == layout and Path(config["data_dir"]) == root
    assert layout in {"fill", "preserve-edges"} and phase in {1, 2, 3}
    assert 1024 <= port <= 65535
    source = trial / f"{layout}-control.jpg"
    if phase == 1:
        image = Image.new("RGB", (128, 192), (20, 90, 180))
        ImageDraw.Draw(image).rectangle((14, 5, 79, 81), fill=(220, 80, 20))
        with source.open("xb") as output:
            image.save(output, format="JPEG", quality=100, subsampling=0)
    jobs = root / "jobs"
    before = set(jobs.iterdir())
    assert len(before) == 2 * phase - 1
    status, reply = exchange(
        port,
        2,
        attrs=attribute(0x49, "document-format", "image/jpeg"),
        job_attrs=attribute(0x23, "print-quality", 5),
        payload=source.read_bytes(),
    )
    assert (
        status < 0x100
        and wait_job(port, int.from_bytes(reply["job-id"][0], "big")) == 9
    )
    (job,) = set(jobs.iterdir()) - before
    result = json.loads((job / "result.json").read_bytes())
    assert result["state"] == "captured" and result["bluetooth_opened"] is False
    assert result["preparation_mode"] == layout and "capture_tag" not in result
    assert result["ipp_quality"] == 5 and result["encoding"]["sampling"] == "4:4:4"
    data = (job / "image.jpg").read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    assert result["sha256"] == digest
    reference = trial / f"{layout}-reference.jpg"
    if phase == 1:
        with reference.open("xb") as output:
            output.write(data)
    assert reference.read_bytes() == data, "Fixed IPP input produced a different JPEG"
    assert not list(root.rglob("frames.jsonl"))
    print(layout, "direct capture", phase, "JPEG SHA256", digest, "Bluetooth closed")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), int(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
