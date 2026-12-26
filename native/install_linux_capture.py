"""Install a per-user, capture-only Linux IPP service. Never enables Bluetooth.

System CUPS registration is a separate displayed lpadmin command, which may
require administrator authorization. No sudo, password handling or live mode.
"""

import argparse
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path


def capture_uri(port, *, backend_options=True):
    # CUPS 2.4 then uses Print-Job and honors the synchronous raster rejection,
    # instead of polling after a failed Send-Document.
    uri = f"ipp://127.0.0.1:{port}/ipp/print"
    return uri + "?version=1.0" if backend_options else uri


def registration_commands(queue, port, description):
    lpadmin = shutil.which("lpadmin") or "/usr/sbin/lpadmin"
    # CUPS uses the full URI for the capability query during -m everywhere.
    # Let it build the PPD from the bare IPP URI, then set the backend option.
    return [
        [
            lpadmin,
            "-p",
            queue,
            "-v",
            capture_uri(port, backend_options=False),
            "-m",
            "everywhere",
            "-o",
            "printer-is-shared=false",
            "-o",
            "printer-error-policy=abort-job",
            "-D",
            description,
        ],
        [lpadmin, "-p", queue, "-v", capture_uri(port), "-E"],
    ]


def wait_for_ppd(queue, *, timeout=30.0, interval=0.25, process=None):
    """Wait until CUPS has loaded the PPD that lpadmin -m everywhere builds.

    CUPS builds an IPP Everywhere PPD in a background thread, so the first
    lpadmin command can return before the queue has filters. Until the PPD is
    loaded, lpstat does not report a PPD interface for the queue.
    """
    if timeout <= 0 or interval <= 0:
        raise ValueError("PPD wait timeout and interval must be positive")
    lpstat = shutil.which("lpstat") or "/usr/sbin/lpstat"
    started = time.monotonic()
    attempts = 0
    while True:
        if process is not None and process.poll() is not None:
            raise RuntimeError(
                "Capture bridge exited during queue registration with exit code "
                f"{process.returncode}"
            )
        remaining = timeout - (time.monotonic() - started)
        if remaining <= 0:
            break
        attempts += 1
        try:
            listing = subprocess.check_output(
                [lpstat, "-l", "-p", queue],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=remaining,
                env={**os.environ, "LC_ALL": "C"},
            )
        except subprocess.TimeoutExpired:
            break
        except (OSError, subprocess.CalledProcessError):
            listing = ""
        interface = next(
            (
                line.split(": ", 1)[1]
                for line in listing.splitlines()
                if line.startswith("\tInterface: ") and line.rstrip().endswith(".ppd")
            ),
            None,
        )
        elapsed = time.monotonic() - started
        if interface is not None:
            return {
                "check": "lpstat -l -p reports a PPD interface",
                "interface": interface,
                "ready": True,
                "attempts": attempts,
                "elapsed_seconds": round(elapsed, 3),
                "timeout_seconds": timeout,
            }
        if elapsed >= timeout:
            break
        time.sleep(min(interval, timeout - elapsed))
    raise TimeoutError(
        f"CUPS did not load the PPD for {queue} within {timeout:g} "
        f"seconds after {attempts} checks; inspect the CUPS error log"
    )


def unit_quote(value):
    value = str(value)
    if any(ord(c) < 32 for c in value):
        raise ValueError("Service arguments cannot contain control characters")
    return (
        '"'
        + value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("%", "%%")
        .replace("$", "$$")
        + '"'
    )


def socket_unit(port):
    return f"""[Unit]
Description=HP Sprocket Select loopback capture socket

[Socket]
ListenStream=127.0.0.1:{port}
Accept=no

[Install]
WantedBy=sockets.target
"""


def plan(binary, python, root, layout, port, *, on_demand=False):
    if layout not in ("fill", "preserve-edges") or not 1024 <= port <= 65535:
        raise ValueError("Invalid capture layout or port")
    root = root.expanduser().resolve() / f"{layout}-capture"
    name = f"zink-select-{layout}-capture.service"
    queue = "HP_Sprocket_Select_" + (
        "Preserve_Edges_Capture" if layout == "preserve-edges" else "Borderless_Capture"
    )
    command = [
        str(binary.resolve()),
        str(python.absolute()),
        str(root / "config.json"),
        str(root / "incoming"),
        str(root / "spool"),
        str(root / "bridge.log"),
        str(port),
    ]
    if on_demand:
        command.extend(["--on-demand", "60"])
    unit = f"""[Unit]
Description=HP Sprocket Select {layout} CAPTURE ONLY
StartLimitIntervalSec=60
StartLimitBurst=3

[Service]
Type=simple
ExecStart={" ".join(unit_quote(x) for x in command)}
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
"""
    if not on_demand:
        unit += "\n[Install]\nWantedBy=default.target\n"
    register = registration_commands(
        queue, port, f"HP Sprocket Select ({layout}) (capture)"
    )
    return root, name, unit, register


def install(binary, python, root, layout, port, unit_directory, *, on_demand=False):
    if sys.platform != "linux":
        raise ValueError("Installation requires Linux with a systemd user session")
    root, name, unit, register = plan(
        binary, python, root, layout, port, on_demand=on_demand
    )
    unit_path = unit_directory.expanduser().absolute() / name
    socket_path = unit_path.with_suffix(".socket")
    if any(p.exists() or p.is_symlink() for p in (root, unit_path, socket_path)):
        raise ValueError(
            "Capture data or service already exists; preserve and inspect it"
        )
    subprocess.run(
        ["systemctl", "--user", "show-environment"], check=True, capture_output=True
    )
    version = subprocess.check_output([str(binary.resolve()), "--version"], text=True)
    if not version.startswith("zink-ipp "):
        raise ValueError("Expected the project's zink-ipp executable")
    if on_demand:
        probe = subprocess.run(
            [str(binary.resolve()), "--supports-on-demand"],
            capture_output=True,
            text=True,
        )
        if probe.returncode or probe.stdout.strip() != "socket-activation-v1":
            raise ValueError("This bridge needs a newer build for --on-demand.")
    subprocess.run(
        [str(python.absolute()), "-c", "import PIL, zink_probe.ipp_worker"], check=True
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
    subprocess.run(
        [
            str(python.absolute()),
            "-I",
            str(Path(__file__).with_name("schedule_queue_updates.py").resolve()),
            "reserve-worker",
        ],
        check=True,
    )
    old_umask = os.umask(0o077)
    try:
        root.mkdir(parents=True)
        for directory in ("incoming", "jobs", "spool"):
            (root / directory).mkdir()
        (root / "config.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "mode": "capture",
                    "data_dir": str(root),
                    "preparation_mode": layout,
                },
                indent=2,
            )
            + "\n"
        )
        unit_path.parent.mkdir(parents=True, exist_ok=True)
        with unit_path.open("x") as file:
            file.write(unit)
        if on_demand:
            with socket_path.open("x") as file:
                file.write(socket_unit(port))
    finally:
        os.umask(old_umask)
    # Failures deliberately retain data/configuration for inspection. No overwrite
    # or automated live-mode conversion/replay is available in this installer.
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    target = socket_path.name if on_demand else name
    subprocess.run(["systemctl", "--user", "enable", "--now", target], check=True)
    if on_demand:
        subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", target], check=True
        )
    else:
        for _ in range(40):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            raise TimeoutError(
                f"Capture listener failed to start; inspect journalctl --user -u {name}"
            )
    print(
        json.dumps(
            {"service": name, "data": str(root), "mode": "capture", "port": port}
        )
    )
    print(
        "Next, register this capture endpoint with system CUPS (may need administrator authorization):"
    )
    for command in register:
        print(shlex.join(command))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument(
        "--root", type=Path, default=Path.home() / ".local/share/zink-probe"
    )
    parser.add_argument(
        "--unit-directory", type=Path, default=Path.home() / ".config/systemd/user"
    )
    parser.add_argument(
        "--layout", choices=("fill", "preserve-edges"), default="preserve-edges"
    )
    parser.add_argument("--port", type=int, default=8632)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument(
        "--on-demand",
        action="store_true",
        help="Let systemd hold the listener and run the bridge as needed.",
    )
    args = parser.parse_args()
    if args.plan_only:
        root, name, unit, register = plan(
            args.binary,
            args.python,
            args.root,
            args.layout,
            args.port,
            on_demand=args.on_demand,
        )
        print(
            json.dumps(
                {
                    "root": str(root),
                    "service": name,
                    "unit": unit,
                    **(
                        {"socket_unit": socket_unit(args.port)}
                        if args.on_demand
                        else {}
                    ),
                    "register": register,
                },
                indent=2,
            )
        )
    else:
        install(
            args.binary,
            args.python,
            args.root,
            args.layout,
            args.port,
            args.unit_directory,
            on_demand=args.on_demand,
        )
