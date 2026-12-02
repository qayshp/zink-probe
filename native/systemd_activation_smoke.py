"""Exercise a private capture bridge across two real systemd socket activations."""

import argparse
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from install_linux_capture import plan, socket_unit
from PIL import Image
from smoke import attribute, exchange, wait_job


def systemctl(*args, check=True):
    return subprocess.run(
        ["systemctl", "--user", *args],
        text=True,
        stdout=subprocess.PIPE,
        timeout=30,
        check=check,
    ).stdout.strip()


def status(unit):
    output = systemctl(
        "show", "--property=ActiveState,MainPID,Result,InvocationID", unit
    )
    return dict(line.split("=", 1) for line in output.splitlines())


def wait_idle(service):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        state = status(service)
        if state["ActiveState"] == "inactive" and state["MainPID"] == "0":
            assert state["Result"] == "success", state
            return
        if state["ActiveState"] == "failed":
            raise RuntimeError(f"{service} failed: {state}")
        time.sleep(0.5)
    raise TimeoutError(f"{service} did not exit after the configured idle period")


def receipts(jobs):
    snapshot = {}
    for job in jobs.iterdir():
        result = json.loads((job / "result.json").read_text())
        assert result["state"] == "captured" and result["bluetooth_opened"] is False
        assert result["local_id"] == job.name
        assert result["capture_tag"] not in snapshot
        snapshot[result["capture_tag"]] = (
            (job / "result.json").read_bytes(),
            hashlib.sha256((job / "image.jpg").read_bytes()).hexdigest(),
        )
    return snapshot


def capture(port, color, tag):
    image = io.BytesIO()
    Image.new("RGB", (64, 96), color).save(image, format="JPEG")
    attrs = attribute(0x49, "document-format", "image/jpeg")
    attrs += attribute(0x42, "job-name", "ZinkCapture-" + tag)
    result, values = exchange(port, 2, attrs=attrs, payload=image.getvalue())
    assert result < 0x100, (result, values)
    job_id = int.from_bytes(values["job-id"][0], "big")
    assert wait_job(port, job_id) == 9
    return job_id


def run(binary, output):
    output.mkdir(parents=True, mode=0o700)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    data, _, unit, _ = plan(
        binary, Path(sys.executable), output, "preserve-edges", port, on_demand=True
    )
    data.mkdir(mode=0o700)
    for child in ("incoming", "spool", "jobs"):
        (data / child).mkdir()
    (data / "config.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "mode": "capture",
                "data_dir": str(data),
                "preparation_mode": "preserve-edges",
            }
        )
    )

    # Runtime-only units avoid persistent installation, CUPS and every existing queue.
    unit_dir = Path(os.environ["XDG_RUNTIME_DIR"]) / "systemd/user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    prefix = "zink-ci-" + uuid4().hex
    service_path = unit_dir / (prefix + ".service")
    socket_path = unit_dir / (prefix + ".socket")
    created = []
    report = []
    try:
        for path, contents in ((service_path, unit), (socket_path, socket_unit(port))):
            with path.open("x") as stream:
                created.append(path)
                stream.write(contents)
        systemctl("daemon-reload")
        systemctl("start", socket_path.name)
        previous = {}
        for color in ("red", "blue"):
            assert systemctl("is-active", socket_path.name) == "active"
            dormant = status(service_path.name)
            assert dormant["ActiveState"] == "inactive" and dormant["MainPID"] == "0", (
                dormant
            )
            tag = uuid4().hex
            job_id = capture(port, color, tag)
            active = status(service_path.name)
            assert active["ActiveState"] == "active" and int(active["MainPID"]) > 0, (
                active
            )
            invocation = active["InvocationID"]
            assert invocation and invocation not in {
                row["invocation"] for row in report
            }
            wait_idle(service_path.name)
            current = receipts(data / "jobs")
            assert set(current) == set(previous) | {tag}, current.keys()
            assert all(current[old] == saved for old, saved in previous.items())
            previous = current
            report.append(
                {
                    "ipp_job": job_id,
                    "pid": int(active["MainPID"]),
                    "invocation": invocation,
                }
            )
        assert systemctl("is-active", socket_path.name) == "active"
        assert len({digest for _, digest in previous.values()}) == 2
        result = {
            "activations": report,
            "capture_receipts": 2,
            "bluetooth_opened": False,
        }
        (output / "systemd-result.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result))
    finally:
        if len(created) == 2:
            systemctl("stop", socket_path.name, service_path.name, check=False)
        for path in created:
            path.unlink()
        if created:
            systemctl("daemon-reload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.binary.resolve(), args.output.resolve())
