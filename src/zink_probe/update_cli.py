"""Manual and scheduled updates for standalone CLI installations."""

import errno
import json
import os
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from importlib.metadata import distribution, version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

from . import updates
from .queue_environment import is_queue_worker
from .update_lock import environment_lock

PACKAGE = "zink-probe"
_AUTO_INTERVAL = 24 * 60 * 60


def add_arguments(parser):
    operations = parser.add_subparsers(dest="update_command", required=True)
    check = operations.add_parser("check", help="Check a release channel")
    download = operations.add_parser("download", help="Save a verified release asset")
    for operation in (check, download):
        operation.add_argument("--target", choices=updates.TARGETS, default="cli")
        operation.add_argument(
            "--installed-version",
            help="Installed native queue release version, if known",
        )
    download.add_argument("directory", type=Path, help="Existing download directory")
    install = operations.add_parser(
        "install", help="Install the verified CLI wheel into this virtual environment"
    )
    auto = operations.add_parser("auto", help="Control updates for a standalone CLI")
    modes = auto.add_subparsers(dest="auto_command", required=True)
    enable = modes.add_parser("enable", help="Allow scheduled CLI updates")
    modes.add_parser("disable", help="Disable scheduled CLI updates")
    modes.add_parser("status", help="Show the local update configuration")
    modes.add_parser("run", help="Run a configured update if due and idle")
    for operation in (check, download, install, enable):
        operation.add_argument(
            "--channel",
            choices=updates.CHANNELS,
            default="stable",
            help="Accept prereleases only on the candidate channel",
        )


def run(args, output):
    output.update(operation=args.update_command, printer_access=False)
    if args.update_command == "auto":
        return _auto(args, output)
    if args.update_command == "install":
        return _install(output, args.channel)
    if args.target == "cli" and args.installed_version is not None:
        raise ValueError("--installed-version applies only to a native queue or setup")
    installed = version(PACKAGE) if args.target == "cli" else args.installed_version
    if args.update_command == "check":
        output.update(
            updates.check(args.target, installed=installed, channel=args.channel)
        )
        return 0
    output.update(
        updates.download(
            args.target,
            args.directory,
            installed=installed,
            channel=args.channel,
        )
    )
    return int(output["status"] in {"no_release", "asset_missing"})


def _update_directory():
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Activate the zink virtual environment first.")
    return Path(sys.prefix) / ".zink-updates"


def _cli_in_venv():
    return Path(__file__).resolve().is_relative_to(Path(sys.prefix).resolve())


def _require_standalone():
    if is_queue_worker(_update_directory()):
        raise RuntimeError(
            "This Python environment belongs to a print queue. Use a separate standalone CLI environment."
        )
    project = distribution(PACKAGE)
    installed = Path(project.locate_file("zink_probe/update_cli.py")).resolve()
    if (
        not installed.is_relative_to(Path(sys.prefix).resolve())
        or installed != Path(__file__).resolve()
    ):
        raise RuntimeError(
            "Install the CLI wheel in a separate standalone virtual environment."
        )
    direct_url = project.read_text("direct_url.json")
    if direct_url and json.loads(direct_url).get("dir_info", {}).get("editable"):
        raise RuntimeError("Scheduled updates require a wheel installation.")


def reserve_queue_environment():
    """Mark a new installer-managed worker before it can accept print jobs."""
    if sys.prefix == sys.base_prefix:
        return  # Scheduled CLI installs already refuse non-venv Python.
    directory = _update_directory()
    directory.mkdir(mode=0o700, exist_ok=True)
    with environment_lock(directory, exclusive=True) as acquired:
        if not acquired or os.path.lexists(directory / "policy.json"):
            raise RuntimeError(
                "Use a different Python environment for the print queue."
            )
        (directory / "queue-worker").touch(mode=0o600)


@contextmanager
def command_guard(args):
    if sys.prefix == sys.base_prefix or (
        args.command == "update" and args.update_command == "auto"
    ):
        yield
        return
    directory = _update_directory()
    policy = directory / "policy.json"
    exclusive = args.command == "update" and args.update_command == "install"
    # A job that starts before first opt-in must already be visible to enable/run.
    needs_guard = exclusive or args.command in ("submit", "reconcile")
    if not policy.is_file() and not (needs_guard and _cli_in_venv()):
        yield
        return
    with ExitStack() as stack:
        try:
            directory.mkdir(mode=0o700, exist_ok=True)
            acquired = stack.enter_context(
                environment_lock(directory, exclusive=exclusive)
            )
        except OSError as error:
            if policy.is_file() or error.errno not in (
                errno.EACCES,
                errno.EPERM,
                errno.EROFS,
            ):
                raise
            # An unconfigured read-only venv cannot enable or apply updates.
            yield
            return
        if not acquired:
            raise RuntimeError(
                "The CLI environment is busy. Try again after the current command completes."
            )
        yield


def _require_install_invocation():
    if is_queue_worker(_update_directory()):
        raise RuntimeError(
            "This Python environment belongs to a print queue. Use the queue setup workflow to update it."
        )
    if sys.platform == "win32":
        main = sys.modules.get("__main__")
        spec = getattr(main, "__spec__", None)
        if getattr(spec, "name", None) != "zink_probe.unified_cli":
            raise RuntimeError(
                "On Windows, use python -m zink_probe.unified_cli update install "
                "so the zink.exe launcher can be replaced."
            )


def _install(output, channel):
    _require_install_invocation()
    with TemporaryDirectory(prefix="zink-update-") as directory:
        result = updates.download(
            "cli", Path(directory), installed=version(PACKAGE), channel=channel
        )
        _report(output, result)
        if result["status"] != "downloaded":
            return int(result["status"] in {"no_release", "asset_missing"})
        _install_wheel(result, output)
    return 0


def _report(output, result):
    output.update({key: value for key, value in result.items() if key != "path"})


def _install_wheel(result, output):
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--require-virtualenv",
            "--no-input",
            "install",
            "--no-index",
            result["path"],
        ],
        env={**os.environ, "PIP_CONFIG_FILE": os.devnull},
        capture_output=True,
        text=True,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if process.returncode:
        output["status"] = "install_failed"
        raise RuntimeError(process.stderr.strip() or "pip could not install the wheel")
    output["status"] = "installed"
    output["installed_version"] = version(PACKAGE)
    if output["installed_version"] != result["latest_version"]:
        output["status"] = "installation_unverified"
        raise RuntimeError(
            "The installed CLI version did not match the verified wheel."
        )


def _policy(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not (
        isinstance(value, dict)
        and value.get("channel") in updates.CHANNELS
        and type(value.get("last_attempt")) is int
        and value["last_attempt"] >= 0
        and isinstance(value.get("attempt"), str)
    ):
        raise ValueError(
            "Invalid automatic update settings. Disable and re-enable automatic updates."
        )
    return value


def _write_state(path, value):
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.write_text(json.dumps(value) + "\n", encoding="utf-8")
        temporary.replace(path)


def _auto(args, output):
    directory = _update_directory()
    path = directory / "policy.json"
    mode = args.auto_command
    output["auto_command"] = mode
    if mode == "enable":
        _require_standalone()
        directory.mkdir(mode=0o700, exist_ok=True)
    if not directory.exists():
        output["status"] = "disabled"
        return 0
    if mode == "run":
        try:
            _auto_run(directory, path, output)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            output.update(status="update_failed", error=str(error))
        return 0  # Scheduled work never carries a printer-operation exit status.
    with environment_lock(directory, exclusive=mode != "status") as acquired:
        if not acquired:
            raise RuntimeError("The CLI environment is busy. Try again later.")
        if mode == "enable":
            _require_standalone()
            policy = {"channel": args.channel, "last_attempt": 0, "attempt": ""}
            _write_state(path, policy)
        elif mode == "disable":
            path.unlink(missing_ok=True)
            (directory / "last-outcome.json").unlink(missing_ok=True)
            policy = None
        else:
            policy = _policy(path)
    output["status"] = "enabled" if policy else "disabled"
    if policy:
        output.update(channel=policy["channel"], last_attempt=policy["last_attempt"])
        try:
            outcome = json.loads(
                (directory / "last-outcome.json").read_text(encoding="utf-8")
            )
        except (FileNotFoundError, ValueError):
            outcome = None
        if isinstance(outcome, dict) and outcome.get("attempt") == policy["attempt"]:
            output["last_outcome"] = {
                key: value for key, value in outcome.items() if key != "attempt"
            }
    return 0


def _auto_run(directory, path, output):
    with environment_lock(directory, exclusive=True) as acquired:
        if not acquired:
            output["status"] = "busy"
            return
        policy = _policy(path)
        if policy is None:
            output["status"] = "disabled"
            return
        now = int(time())
        if policy["last_attempt"] and policy["last_attempt"] > now - _AUTO_INTERVAL:
            output["status"] = "throttled"
            return
        _require_install_invocation()
        _require_standalone()
        installed = version(PACKAGE)
        policy.update(last_attempt=now, attempt=uuid4().hex)
        _write_state(path, policy)

    try:
        _auto_install(directory, path, policy, installed, output)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        output.update(status="update_failed", error=str(error))
    try:
        if _policy(path) == policy:
            outcome = {
                key: output[key]
                for key in ("status", "latest_version", "error")
                if key in output
            }
            outcome["attempt"] = policy["attempt"]
            _write_state(directory / "last-outcome.json", outcome)
    except (OSError, ValueError):
        pass  # The recorded state is advisory; report the actual outcome.


def _auto_install(directory, path, policy, installed, output):
    # Let print commands continue while GitHub and the download are in progress.
    with TemporaryDirectory(prefix="zink-update-") as download_dir:
        result = updates.download(
            "cli", Path(download_dir), installed=installed, channel=policy["channel"]
        )
        _report(output, result)
        if result["status"] != "downloaded":
            return
        with environment_lock(directory, exclusive=True) as acquired:
            if not acquired:
                output["status"] = "busy"
                return
            if _policy(path) != policy or version(PACKAGE) != installed:
                output["status"] = "superseded"
                return
            _require_standalone()
            _install_wheel(result, output)
