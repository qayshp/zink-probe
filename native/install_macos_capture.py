"""Plan, install, or remove a local macOS capture queue and its user LaunchAgent."""

import argparse
import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

CUPS = "/private/var/run/cupsd"
LAUNCHCTL = "/bin/launchctl"


@dataclass(frozen=True)
class Capture:
    binary: Path
    python: Path
    root: Path
    agents: Path
    layout: str
    port: int
    uid: int
    on_demand: bool = False

    @property
    def name(self):
        return "Preserve Edges" if self.layout == "preserve-edges" else "Borderless"

    @property
    def queue(self):
        return f"Zink_Select_{self.name.replace(' ', '_')}_Capture"

    @property
    def label(self):
        return f"org.zink-probe.select.{self.layout}-capture"

    @property
    def domain(self):
        return f"gui/{self.uid}"

    @property
    def service(self):
        return f"{self.domain}/{self.label}"

    @property
    def plist(self):
        return self.agents / f"{self.label}.plist"

    @property
    def uri(self):
        return f"ipp://127.0.0.1:{self.port}/ipp/print"

    @property
    def config(self):
        return dict(
            schema=1,
            mode="capture",
            data_dir=str(self.root),
            preparation_mode=self.layout,
        )

    @property
    def agent(self):
        paths = [
            self.binary,
            self.python,
            self.root / "config.json",
            self.root / "incoming",
            self.root / "spool",
            self.root / "bridge.log",
        ]
        agent = {
            "Label": self.label,
            "ProgramArguments": [*map(str, paths), str(self.port)],
            "ThrottleInterval": 10,
            "Umask": 0o077,
            "StandardErrorPath": str(self.root / "launch-error.log"),
        }
        if self.on_demand:
            agent["ProgramArguments"].extend(["--on-demand", "60"])
            agent["Sockets"] = {
                "IPP": {
                    "SockNodeName": "127.0.0.1",
                    "SockServiceName": str(self.port),
                    "SockFamily": "IPv4",
                    "SockType": "stream",
                }
            }
        else:
            agent.update(RunAtLoad=True, KeepAlive={"SuccessfulExit": False})
        return agent

    @property
    def registration(self):
        return [
            "/usr/sbin/lpadmin",
            "-h",
            CUPS,
            "-p",
            self.queue,
            "-E",
            "-v",
            self.uri,
            "-m",
            "everywhere",
            "-o",
            "printer-is-shared=false",
            "-o",
            "printer-error-policy=abort-job",
            "-D",
            f"HP Sprocket Select ({self.name}) (capture)",
        ]


def command(*args, check=True):
    return subprocess.run(
        args,
        check=check,
        capture_output=True,
        text=True,
        timeout=25,
        env={**os.environ, "LC_ALL": "C"},
    )


def queue_uri(capture):
    result = command("/usr/bin/lpstat", "-h", CUPS, "-v")
    prefix = f"device for {capture.queue}: "
    return next(
        (
            line.removeprefix(prefix)
            for line in result.stdout.splitlines()
            if line.startswith(prefix)
        ),
        None,
    )


def service_status(capture):
    return command(LAUNCHCTL, "print", capture.service, check=False)


def wait_for_listener(capture):
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        if capture.on_demand:
            # Wake an inactive socket before confirming which bridge holds it.
            try:
                with socket.create_connection(("127.0.0.1", capture.port), timeout=0.5):
                    pass
            except OSError:
                time.sleep(0.25)
                continue
        status = service_status(capture)
        pid = re.search(r"^\s*pid = ([0-9]+)\s*$", status.stdout, re.MULTILINE)
        if pid:
            listener = command(
                "/usr/sbin/lsof",
                "-nP",
                "-a",
                "-p",
                pid[1],
                f"-iTCP:{capture.port}",
                "-sTCP:LISTEN",
                "-Fn",
                check=False,
            )
            addresses = {
                line[1:]
                for line in listener.stdout.splitlines()
                if line.startswith("n")
            }
            if addresses == {f"127.0.0.1:{capture.port}"}:
                return
        time.sleep(0.25)
    raise TimeoutError(
        f"Capture listener did not start. Check {capture.root / 'launch-error.log'}."
    )


def remove(capture, *, remove_queue=True):
    with capture.plist.open("rb") as file:
        if plistlib.load(file) != capture.agent:
            raise ValueError("LaunchAgent does not match this capture installation.")
    if json.loads((capture.root / "config.json").read_text()) != capture.config:
        raise ValueError(
            "Saved configuration does not match this capture installation."
        )
    running = service_status(capture)
    if running.returncode == 0:
        paths = [
            Path(line.strip().removeprefix("path = ")).resolve()
            for line in running.stdout.splitlines()
            if line.strip().startswith("path = ")
        ]
        if paths != [capture.plist.resolve()]:
            raise ValueError("Loaded LaunchAgent has a different property-list path.")
    uri = queue_uri(capture) if remove_queue else None
    if uri not in (None, capture.uri):
        raise ValueError("Existing CUPS queue has a different endpoint.")
    if uri:
        pending = command(
            "/usr/bin/lpstat", "-h", CUPS, "-W", "not-completed", "-o", capture.queue
        )
        if pending.stdout.strip():
            raise ValueError("Wait for active capture jobs before removing this queue.")
        command("/usr/sbin/lpadmin", "-h", CUPS, "-x", capture.queue)
    if running.returncode == 0:
        command(LAUNCHCTL, "bootout", capture.service)
    capture.plist.unlink()


def install(capture):
    if (
        capture.root.exists()
        or capture.root.is_symlink()
        or capture.plist.exists()
        or capture.plist.is_symlink()
    ):
        raise ValueError(
            "Capture data or LaunchAgent already exists. Choose a fresh data path."
        )
    command(LAUNCHCTL, "print", capture.domain)
    if service_status(capture).returncode == 0 or queue_uri(capture) is not None:
        raise ValueError("A service or queue already uses the requested name.")
    if not command(str(capture.binary), "--version").stdout.startswith("zink-ipp "):
        raise ValueError("Expected the project's zink-ipp executable.")
    if capture.on_demand:
        probe = command(str(capture.binary), "--supports-on-demand", check=False)
        if probe.returncode or probe.stdout.strip() != "socket-activation-v1":
            raise ValueError("This bridge needs a newer build for --on-demand.")
    command(str(capture.python), "-c", "import PIL, zink_probe.ipp_worker")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", capture.port))
    command(
        str(capture.python),
        "-I",
        str(Path(__file__).with_name("schedule_queue_updates.py").resolve()),
        "reserve-worker",
    )
    original_umask = os.umask(0o077)
    registration_attempted = False
    try:
        capture.root.mkdir(parents=True)
        for directory in ("incoming", "jobs", "spool"):
            (capture.root / directory).mkdir()
        (capture.root / "config.json").write_text(
            json.dumps(capture.config, indent=2) + "\n"
        )
        capture.agents.mkdir(parents=True, exist_ok=True)
        with capture.plist.open("xb") as file:
            plistlib.dump(capture.agent, file)
    finally:
        os.umask(original_umask)
    try:
        command(LAUNCHCTL, "bootstrap", capture.domain, str(capture.plist))
        wait_for_listener(capture)
        if queue_uri(capture) is not None:
            raise ValueError("A CUPS queue appeared with the requested name.")
        registration_attempted = True
        command(*capture.registration)
        if queue_uri(capture) != capture.uri:
            raise ValueError("Could not verify the registered loopback endpoint.")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        try:
            remove(capture, remove_queue=registration_attempted)
        except (OSError, ValueError, subprocess.SubprocessError) as rollback:
            raise ValueError(
                f"Installation failed ({describe(exc)}). Cleanup is incomplete ({describe(rollback)}). Data: {capture.root}."
            ) from exc
        raise ValueError(
            f"Installation failed ({describe(exc)}). Queue and agent rolled back. Diagnostic data: {capture.root}."
        ) from exc


def describe(error):
    return (getattr(error, "stderr", None) or str(error)).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("plan", "install", "remove"), default="plan", nargs="?"
    )
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.home() / "Library/Application Support/Zink Probe",
    )
    parser.add_argument(
        "--layout", choices=("fill", "preserve-edges"), default="preserve-edges"
    )
    parser.add_argument("--port", type=int)
    parser.add_argument(
        "--on-demand",
        action="store_true",
        help="Let launchd hold the listener and run the bridge as needed.",
    )
    args = parser.parse_args()
    port = (
        args.port
        if args.port is not None
        else 8632
        if args.layout == "preserve-edges"
        else 8631
    )
    if not 1024 <= port <= 65535:
        parser.error("Use an unprivileged port in 1024…65535.")
    capture = Capture(
        args.binary.expanduser().absolute(),
        args.python.expanduser().absolute(),
        args.root.expanduser().resolve() / f"{args.layout}-capture",
        Path.home() / "Library/LaunchAgents",
        args.layout,
        port,
        os.getuid() if hasattr(os, "getuid") else -1,
        args.on_demand,
    )
    if args.action != "plan":
        if sys.platform != "darwin" or capture.uid <= 0:
            parser.error(
                "Run this as the logged-in Mac user from Terminal. Do not use sudo."
            )
        try:
            (install if args.action == "install" else remove)(capture)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            parser.exit(1, f"{describe(error)}\n")
    print(
        json.dumps(
            {
                "action": args.action,
                "mode": "capture",
                "queue": capture.queue,
                "endpoint": capture.uri,
                "data": str(capture.root),
                "plist": str(capture.plist),
                "agent": capture.agent,
                "registration": capture.registration,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
