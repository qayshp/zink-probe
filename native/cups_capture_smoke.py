"""Exercise status translation in a disposable Linux CI container's CUPS spooler."""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from install_linux_capture import registration_commands, wait_for_ppd
from smoke import exchange
from validate_linux_capture import command, validate


def register_queue(queue, port, process, record_path):
    configure, enable = registration_commands(queue, port, "CI capture")
    command(*configure)
    try:
        registration_check = wait_for_ppd(queue, process=process)
    except (RuntimeError, TimeoutError) as error:
        record_path.write_text(
            json.dumps({"queue": queue, "ready": False, "error": str(error)}, indent=2)
            + "\n"
        )
        raise
    record_path.write_text(json.dumps(registration_check, indent=2) + "\n")
    command(*enable)
    return registration_check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not Path("/.dockerenv").exists() or os.environ.get("GITHUB_ACTIONS") != "true":
        parser.error("Run this only in the disposable Debian CI container.")

    root = args.output.resolve()
    data = root / "capture"
    data.mkdir(parents=True)
    for folder in ("incoming", "jobs", "spool"):
        (data / folder).mkdir()
    config = data / "config.json"
    config.write_text(
        json.dumps(
            {
                "schema": 1,
                "mode": "capture",
                "data_dir": str(data),
                "preparation_mode": "preserve-edges",
            }
        )
        + "\n"
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (root / "bridge-console.log").open("w") as trace:
        process = subprocess.Popen(
            [
                str(args.binary.resolve()),
                sys.executable,
                str(config),
                str(data / "incoming"),
                str(data / "spool"),
                str(data / "bridge.log"),
                str(port),
            ],
            stdout=trace,
            stderr=subprocess.STDOUT,
        )
        queue = "Zink_CI_Capture"
        try:
            for _ in range(40):
                if process.poll() is not None:
                    raise RuntimeError(f"Capture bridge exited: {process.returncode}")
                try:
                    if exchange(port, 11)[0] == 0:
                        break
                except OSError:
                    time.sleep(0.25)
            else:
                raise TimeoutError("Capture bridge did not start")
            registration_check = register_queue(
                queue, port, process, root / "registration-check.json"
            )
            validate(
                data,
                queue,
                None,
                port,
                root / "validation",
                bridge_pid=process.pid,
                registration_check=registration_check,
            )
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    main()
