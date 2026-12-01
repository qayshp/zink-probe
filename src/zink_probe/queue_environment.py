"""Identify existing queue workers from their local installation metadata."""

import json
import os
import plistlib
import shlex
import sys
from pathlib import Path


def _matches_environment(command, prefix):
    if len(command) < 2 or not isinstance(command[1], str):
        return False
    python = Path(command[1])
    return python.is_absolute() and python.parent.parent.resolve() == prefix


def _linux_worker(prefix):
    roots = {Path.home() / ".config"}
    if os.environ.get("XDG_CONFIG_HOME"):
        roots.add(Path(os.environ["XDG_CONFIG_HOME"]))
    for root in roots:
        for service in (root / "systemd/user").glob("zink-select-*-capture.service"):
            for line in service.read_text(encoding="utf-8").splitlines():
                if line.startswith("ExecStart="):
                    args = [
                        value.replace("$$", "$").replace("%%", "%")
                        for value in shlex.split(line.removeprefix("ExecStart="))
                    ]
                    if _matches_environment(args, prefix):
                        return True
    return False


def _mac_worker(prefix):
    for agent in (Path.home() / "Library/LaunchAgents").glob(
        "org.zink-probe.select.*-capture.plist"
    ):
        with agent.open("rb") as file:
            args = plistlib.load(file).get("ProgramArguments", [])
        if _matches_environment(args, prefix):
            return True
    return False


def _windows_worker(prefix):
    if prefix.name.lower() != "venv":
        return False
    # Older installations shared root/venv. Current ones have one worker under
    # each capture/live runtime generation.
    directory = prefix.parent
    if directory.parent.name.lower() == "runtime":
        directory = directory.parent.parent
    for data in (directory, directory / "capture", directory / "live"):
        try:
            config = json.loads((data / "config.json").read_text(encoding="utf-8-sig"))
        except (FileNotFoundError, ValueError):
            continue
        if (
            isinstance(config, dict)
            and config.get("schema") == 1
            and config.get("mode") in ("capture", "live")
            and isinstance(config.get("data_dir"), str)
            and Path(config["data_dir"]).resolve() == data.resolve()
        ):
            return True
    return False


def is_queue_worker(directory):
    if os.path.lexists(directory / "queue-worker"):
        return True
    known_installs = {
        "darwin": _mac_worker,
        "linux": _linux_worker,
        "win32": _windows_worker,
    }
    inspector = known_installs.get(sys.platform)
    return inspector is not None and inspector(directory.parent.resolve())
