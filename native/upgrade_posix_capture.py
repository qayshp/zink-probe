"""Switch a verified capture service's *next* load to a fresh runtime pair.

Invoked by the scheduler with an already verified bridge and wheel. Never reload
a supervisor, edit a queue, or replace files a running job might still use.
"""

import argparse
import filecmp
import json
import os
import plistlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from zink_probe.updates import _version

if __package__:
    from . import install_linux_capture as linux
    from . import install_macos_capture as mac
else:
    # The scheduler copies these trusted installer templates alongside this
    # helper. An isolated (-I) Python doesn't include the script directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import install_linux_capture as linux
    import install_macos_capture as mac


def run(*args, timeout=20):
    return subprocess.check_output(
        args,
        text=True,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env={**os.environ, "LC_ALL": "C"},
    ).strip()


def require_owned(path, *, directory=False):
    info = path.lstat()
    valid = stat.S_ISDIR if directory else stat.S_ISREG
    if not valid(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError(
            f"Expected an account-owned path without group or public write access: {path}"
        )


def service_paths(home, platform, layout):
    if platform == "darwin":
        base = home / "Library/Application Support/Zink Probe"
        unit = (
            home / f"Library/LaunchAgents/org.zink-probe.select.{layout}-capture.plist"
        )
    elif platform == "linux":
        base = home / ".local/share/zink-probe"
        unit = home / f".config/systemd/user/zink-select-{layout}-capture.service"
    else:
        raise ValueError("Expected macOS or Linux")
    return base / f"{layout}-capture", unit


@dataclass(frozen=True)
class Service:
    root: Path
    unit: Path
    layout: str
    binary: Path
    python: Path
    port: int
    on_demand: bool

    def template(self):
        if self.unit.suffix == ".plist":
            profile = mac.Capture(
                self.binary,
                self.python,
                self.root,
                self.unit.parent,
                self.layout,
                self.port,
                os.getuid(),
                self.on_demand,
            )
            return plistlib.dumps(profile.agent), profile.queue, profile.uri
        _, _, content, register = linux.plan(
            self.binary,
            self.python,
            self.root.parent,
            self.layout,
            self.port,
            on_demand=self.on_demand,
        )
        return content.encode(), register[0][2], linux.capture_uri(self.port)

    def check_unit(self):
        if self.unit.suffix == ".plist":
            label = f"gui/{os.getuid()}/{self.unit.stem}"
            state = run(mac.LAUNCHCTL, "print", label)
            if re.findall(r"(?m)^\s*path = (.+)$", state) != [str(self.unit)]:
                raise ValueError("Unexpected loaded LaunchAgent path")
        else:
            units = [self.unit]
            socket = self.unit.with_suffix(".socket")
            if self.on_demand:
                require_owned(socket)
                if socket.read_bytes() != linux.socket_unit(self.port).encode():
                    raise ValueError("Unexpected socket activation settings")
                units.append(socket)
            elif os.path.lexists(socket):
                raise ValueError("Unexpected socket unit")
            for unit in units:
                status = run(
                    "/usr/bin/systemctl",
                    "--user",
                    "show",
                    unit.name,
                    "--property=FragmentPath,DropInPaths",
                    "--all",
                )
                if set(status.splitlines()) != {f"FragmentPath={unit}", "DropInPaths="}:
                    raise ValueError("Unexpected systemd unit path or overrides")

    def check_idle(self, queue, uri):
        server = mac.CUPS if self.unit.suffix == ".plist" else "/run/cups/cups.sock"
        lpstat = ("/usr/bin/lpstat", "-h", server)
        if run(*lpstat, "-v", queue) != f"device for {queue}: {uri}":
            raise ValueError("Unexpected CUPS capture endpoint")
        if run(*lpstat, "-W", "not-completed", "-o", queue):
            raise ValueError("CUPS queue has outstanding jobs")
        for name in ("incoming", "jobs", "spool"):
            require_owned(self.root / name, directory=True)
        if any((self.root / "incoming").iterdir()):
            raise ValueError("Unresolved incoming raster")
        for path in (self.root / "spool").iterdir():
            require_owned(path)
            if path.name != "queue.state" or any(
                not re.search(rb'\bstate="[789]"', line)
                for line in path.read_bytes().splitlines()
                if line.startswith(b"Job ")
            ):
                raise ValueError("Unresolved native spool data")
        for job in (self.root / "jobs").iterdir():
            require_owned(job, directory=True)
            receipt = job / "result.json"
            require_owned(receipt)
            result = json.loads(receipt.read_bytes())
            if not (
                isinstance(result, dict)
                and result.get("local_id") == job.name
                and result.get("mode") == "capture"
                and result.get("preparation_mode") == self.layout
                and result.get("state") == "captured"
                and result.get("bluetooth_opened") is False
            ):
                raise ValueError("Unresolved capture job")


def inspect(root, unit, layout):
    # Parse only the variable fields. Regenerate the complete service from
    # the installer and compare before trusting any paths in the old command.
    require_owned(unit.parent, directory=True)
    require_owned(unit)
    data = unit.read_bytes()
    if unit.suffix == ".plist":
        args = plistlib.loads(data)["ProgramArguments"]
    else:
        (command,) = re.findall(r"(?m)^ExecStart=(.*)$", data.decode())
        args = [a.replace("$$", "$").replace("%%", "%") for a in shlex.split(command)]
    if len(args) not in (7, 9) or not 1024 <= int(args[6]) <= 65535:
        raise ValueError("Invalid capture service command")
    service = Service(
        root, unit, layout, Path(args[0]), Path(args[1]), int(args[6]), len(args) == 9
    )
    template, queue, uri = service.template()
    if template != data:
        raise ValueError("Service differs from the capture installer template")
    config = root / "config.json"
    require_owned(config)
    if json.loads(config.read_bytes()) != {
        "schema": 1,
        "mode": "capture",
        "data_dir": str(root),
        "preparation_mode": layout,
    }:
        raise ValueError("Unexpected capture configuration")
    if (
        not service.binary.is_absolute()
        or not service.binary.is_file()
        or not os.access(service.binary, os.X_OK)
    ):
        raise ValueError("Missing installed bridge")
    service.check_unit()
    service.check_idle(queue, uri)
    return service


def worker_version(python):
    env = python.parent.parent
    if (
        not python.is_absolute()
        or python.parent.name != "bin"
        or not re.fullmatch(r"python(?:3(?:\.\d+)?)?", python.name)
    ):
        raise ValueError("Expected a virtual environment interpreter")
    require_owned(env, directory=True)
    require_owned(env / "bin", directory=True)
    require_owned(env / ".zink-updates", directory=True)
    info = python.stat()  # venv normally symlinks to the system interpreter.
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid not in (0, os.getuid())
        or info.st_mode & 0o022
    ):
        raise ValueError("Unexpected worker interpreter owner or permissions")
    require_owned(env / "pyvenv.cfg")
    require_owned(env / ".zink-updates/queue-worker")
    if os.path.lexists(env / ".zink-updates/policy.json"):
        raise ValueError("Standalone automatic updates enabled on worker")
    return run(
        python,
        "-I",
        "-B",
        "-c",
        """
import sys
from importlib.metadata import version
from pathlib import Path
import zink_probe
if sys.prefix == sys.base_prefix or not Path(zink_probe.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
    raise SystemExit("Expected a private installed queue worker")
print(version("zink-probe"))
""",
    )


def prepare(service, directory, binary, wheel, version):
    new = replace(
        service, binary=directory / "zink-ipp", python=directory / "venv/bin/python"
    )
    shutil.copyfile(binary, new.binary)
    new.binary.chmod(0o700)
    if not run(new.binary, "--version").startswith("zink-ipp "):
        raise ValueError("Unexpected bridge executable")
    if (
        new.on_demand
        and run(new.binary, "--supports-on-demand") != "socket-activation-v1"
    ):
        raise ValueError("The new bridge lacks socket activation support")
    run(
        service.python,
        "-I",
        "-B",
        Path(__file__).with_name("schedule_queue_updates.py"),
        "prepare-worker",
        "--destination",
        directory / "venv",
        "--wheel",
        wheel,
        "--version",
        version,
        timeout=180,
    )
    if worker_version(new.python) != version:
        raise ValueError("New worker version mismatch")
    return new


def upgrade(home, platform, layout, expected, version, binary, wheel):
    import fcntl

    if os.getuid() == 0 or layout not in ("fill", "preserve-edges"):
        raise ValueError("Use your non-root user account and a capture layout")
    if _version(version) < _version(expected):
        raise ValueError("Cannot downgrade a capture service")
    root, unit = service_paths(home.resolve(), platform, layout)
    if unit.resolve() != unit or root.resolve() != root:
        raise ValueError("Unexpected link in capture installation")
    require_owned(root, directory=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        service = inspect(root, unit, layout)
        installed = worker_version(service.python)
        if installed == version:
            if not filecmp.cmp(service.binary, binary, shallow=False):
                raise ValueError("Installed bridge differs from this release")
            return "ZINK_CURRENT"
        if installed != expected:
            raise ValueError("Installed worker version changed")
        if wheel.name != f"zink_probe-{version}-py3-none-any.whl":
            raise ValueError("Wrong worker wheel for capture upgrade")
        runtime = root / "runtime"
        runtime.mkdir(exist_ok=True, mode=0o700)
        require_owned(runtime, directory=True)
        directory = Path(tempfile.mkdtemp(dir=runtime, prefix=f"{version}-"))
        try:
            new = prepare(service, directory, binary, wheel, version)
            previous = service.template()[0]
            with (directory / "previous-service").open("xb") as backup:
                backup.write(previous)
                backup.flush()
                os.fsync(backup.fileno())
            temp_fd, name = tempfile.mkstemp(dir=unit.parent)
            temp = Path(name)
            try:
                with os.fdopen(temp_fd, "wb") as output:
                    output.write(new.template()[0])
                    output.flush()
                    os.fsync(output.fileno())
                if (
                    worker_version(service.python) != expected
                    or inspect(root, unit, layout) != service
                    or unit.read_bytes() != previous
                ):
                    raise ValueError("Capture service changed during update")
                os.replace(temp, unit)
            finally:
                temp.unlink(missing_ok=True)
        except Exception:
            # Never delete a runtime if its service file could be in use.
            if unit.is_file() and unit.read_bytes() == service.template()[0]:
                shutil.rmtree(directory)
            raise
    finally:
        os.close(fd)
    return "ZINK_UPDATED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", required=True, choices=("fill", "preserve-edges"))
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--wheel", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(
            upgrade(
                Path.home(),
                sys.platform,
                args.layout,
                args.expected_version,
                args.version,
                args.binary,
                args.wheel,
            )
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        plistlib.InvalidFileException,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"Capture upgrade stopped: {error}\n")


if __name__ == "__main__":
    main()
