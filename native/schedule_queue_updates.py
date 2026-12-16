"""Configure a per-user schedule for verified downloads or standalone CLI updates."""

import argparse
import base64
import hashlib
import json
import os
import plistlib
import re
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

_TASK = "org.zink-probe"


def data_root(target):
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        base /= "ZinkProbe"
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/Zink Probe"
    elif sys.platform == "linux":
        base = Path.home() / ".local/state/zink-probe"
    else:
        raise ValueError("This scheduler supports Windows, macOS and systemd Linux.")
    return base / f"{target}-updates"


def ensure_private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    details = path.lstat()
    if (
        not stat.S_ISDIR(details.st_mode)
        or getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(f"Expected a regular local data directory: {path}")
    if os.name != "nt" and (details.st_uid != os.getuid() or details.st_mode & 0o077):
        raise ValueError(
            f"Update data directory needs to be private to your account: {path}"
        )


def write_result(path, value):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(json.dumps(value, indent=2).encode() + b"\n")
    source = Path(temporary.name)
    try:
        source.replace(path)
    finally:
        source.unlink(missing_ok=True)


def run_checked(*command, env=None):
    return subprocess.run(
        command, text=True, capture_output=True, env=env, timeout=30, check=True
    ).stdout


def scheduler_files(target):
    label = f"{_TASK}.{target}-updates"
    if sys.platform == "darwin":
        return (Path.home() / "Library/LaunchAgents" / f"{label}.plist",)
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    base = config_home / "systemd/user"
    return (base / f"{label}.service", base / f"{label}.timer")


def unit_argument(value):
    if any(ord(character) < 32 for character in value):
        raise ValueError("Scheduler paths cannot contain control characters.")
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("%", "%%").replace("$", "$$") + '"'


def scheduler_contents(target, command):
    if sys.platform == "darwin":
        return (
            plistlib.dumps(
                {
                    "Label": f"{_TASK}.{target}-updates",
                    "ProgramArguments": command,
                    "StartCalendarInterval": {"Hour": 12, "Minute": 15},
                    "Umask": 0o077,
                }
            ),
        )
    arguments = " ".join(map(unit_argument, command))
    return (
        f"""[Unit]
Description=Zink Probe {target} update check

[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=10min
ExecStart={arguments}
""".encode(),
        b"""[Unit]
Description=Daily Zink Probe update check

[Timer]
OnCalendar=daily
RandomizedDelaySec=15min
Persistent=true

[Install]
WantedBy=timers.target
""",
    )


def posix_task(target, command, install):
    paths = scheduler_files(target)
    contents = scheduler_contents(target, command)
    if sys.platform == "darwin":
        domain = f"gui/{os.getuid()}"
        label = f"{domain}/{paths[0].stem}"
        launchctl = "/bin/launchctl"
    if install:
        if any(path.exists() or path.is_symlink() for path in paths):
            raise ValueError(
                "An update scheduler already exists. Inspect it before replacing it."
            )
        created = []
        try:
            for path, data in zip(paths, contents, strict=True):
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as file:
                    created.append(path)
                    file.write(data)
            if sys.platform == "darwin":
                run_checked(launchctl, "bootstrap", domain, str(paths[0]))
            else:
                run_checked("systemctl", "--user", "daemon-reload")
                run_checked("systemctl", "--user", "enable", "--now", paths[-1].name)
        except (OSError, subprocess.SubprocessError):
            if sys.platform == "linux" and len(created) == len(paths):
                try:
                    run_checked(
                        "systemctl", "--user", "disable", "--now", paths[-1].name
                    )
                except (OSError, subprocess.SubprocessError):
                    pass
            for path in created:
                path.unlink(missing_ok=True)
            raise
        return

    if not all(
        path.is_file() and not path.is_symlink() and path.read_bytes() == data
        for path, data in zip(paths, contents, strict=True)
    ):
        raise ValueError(
            "The installed scheduler differs from this tool's recorded configuration."
        )
    if sys.platform == "darwin":
        try:
            state = run_checked(launchctl, "print", label)
        except subprocess.CalledProcessError:
            state = ""
        if state:
            match = re.search(r"(?m)^\s*path = (.+)$", state)
            if match is None or Path(match[1]).resolve() != paths[0].resolve():
                raise ValueError(
                    "The running update agent is loaded from a different path."
                )
        run_checked(launchctl, "disable", label)
        try:
            try:
                state = run_checked(launchctl, "print", label)
            except subprocess.CalledProcessError:
                state = ""
            if re.search(r"(?m)^\s*pid = [1-9]\d*\s*$", state):
                raise ValueError(
                    "An update check is running. Try disabling again after it completes."
                )
            if state:
                run_checked(launchctl, "bootout", label)
            paths[0].unlink()
        finally:
            run_checked(launchctl, "enable", label)
        return
    run_checked("systemctl", "--user", "disable", "--now", paths[-1].name)
    for path in paths:
        path.unlink()
    run_checked("systemctl", "--user", "daemon-reload")


def windows_task(target, root, command, install):
    identity = hashlib.sha256(str(root).casefold().encode()).hexdigest()[:12]
    data = {
        "name": f"ZinkProbe-{target}-Updates-{identity}",
        "execute": command[0],
        "arguments": subprocess.list2cmdline(command[1:]),
        "install": install,
    }
    script = r"""
$ErrorActionPreference = 'Stop'
$setup = $env:ZINK_SCHEDULER_SETUP | ConvertFrom-Json
$user = [Security.Principal.WindowsIdentity]::GetCurrent()
$task = Get-ScheduledTask -TaskPath '\' -TaskName $setup.name -ErrorAction SilentlyContinue
if ($setup.install) {
    if ($task) { throw 'The update task already exists.' }
    $action = New-ScheduledTaskAction -Execute $setup.execute -Argument $setup.arguments
    $trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours(12).AddMinutes(15))
    $principal = New-ScheduledTaskPrincipal -UserId $user.User.Value -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    Register-ScheduledTask -TaskPath '\' -TaskName $setup.name -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
} else {
    if (!$task) { throw 'The recorded update task was not found.' }
    # Task Scheduler can return the SID we registered as a short or qualified name.
    $principal = $task.Principal.UserId
    if ([string]::IsNullOrWhiteSpace($principal)) { throw 'Missing update task owner.' }
    if ($principal -notmatch '^S-1-') {
        $principal = ([Security.Principal.NTAccount]$principal).Translate([Security.Principal.SecurityIdentifier]).Value
    }
    if ($principal -ne $user.User.Value -or
        $task.Principal.LogonType -ne 'Interactive' -or $task.Principal.RunLevel -ne 'Limited' -or
        $task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ne $setup.execute -or
        $task.Actions[0].Arguments -cne $setup.arguments) {
        throw 'The update task differs from this tool''s recorded configuration.'
    }
    if ($task.State -eq 'Running') { throw 'An update check is running. Try again after it completes.' }
    Unregister-ScheduledTask -TaskPath '\' -TaskName $setup.name -Confirm:$false
}
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    shell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    run_checked(
        str(shell),
        "-NoProfile",
        "-NonInteractive",
        "-EncodedCommand",
        encoded,
        env={**os.environ, "ZINK_SCHEDULER_SETUP": json.dumps(data)},
    )


def configure_task(target, root, command, *, install):
    if sys.platform == "win32":
        windows_task(target, root, command, install)
    else:
        posix_task(target, command, install)


def load_settings(root, target):
    settings = json.loads((root / "schedule.json").read_text(encoding="utf-8"))
    if not (
        isinstance(settings, dict)
        and settings.get("target") == target
        and settings.get("platform") == sys.platform
        and isinstance(settings.get("command"), list)
        and settings["command"]
        and all(isinstance(argument, str) for argument in settings["command"])
        and settings.get("channel") in ("stable", "candidate")
        and "installed_version" in settings
    ):
        raise ValueError(
            "The saved scheduler configuration is invalid for this target."
        )
    return settings


def enable(root, target, channel, installed):
    from zink_probe import updates

    if sys.prefix == sys.base_prefix:
        raise ValueError("Use your zink-probe virtual environment to schedule updates.")
    if installed is not None:
        updates._version(installed)
    ensure_private(root)
    config_path = root / "schedule.json"
    runner = root / "check.py"
    python = Path(sys.executable)
    if sys.platform == "win32":
        python = python.with_name("pythonw.exe")
        if not python.is_file():
            raise ValueError(
                "The virtual environment needs pythonw.exe for background updates."
            )
    command = [str(python), "-I"]
    if target == "cli":
        command += ["-m", "zink_probe.unified_cli", "update", "auto", "run"]
    else:
        if runner.exists() and not runner.is_file():
            raise ValueError("The queue update helper path is not a regular file.")
        command += [str(runner), "run"]
    settings = {
        "target": target,
        "platform": sys.platform,
        "command": command,
        "channel": channel,
        "installed_version": installed,
    }
    fd = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(settings, file)
        if target == "queue":
            # Keep the helper even when the user removes the installer download.
            with runner.open("xb") as file:
                file.write(Path(__file__).read_bytes())
        try:
            configure_task(target, root, command, install=True)
        except (OSError, ValueError, subprocess.SubprocessError):
            if target == "queue":
                runner.unlink(missing_ok=True)
            raise
    except (OSError, ValueError, subprocess.SubprocessError):
        config_path.unlink(missing_ok=True)
        raise


def disable(root, target):
    settings = load_settings(root, target)
    configure_task(target, root, settings["command"], install=False)
    if target == "queue":
        (root / "check.py").unlink(missing_ok=True)
    (root / "schedule.json").unlink()


def stage(root, settings):
    from zink_probe import updates

    asset_target = "windows-setup" if sys.platform == "win32" else "queue"
    result = updates.check(
        asset_target,
        installed=settings["installed_version"],
        channel=settings["channel"],
    )
    if result["status"] != "available":
        return result
    version = result["latest_version"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}(?:rc[0-9]+)?", version):
        raise ValueError("The release version is invalid for a staging directory.")
    versions = root / "staged"
    ensure_private(versions)
    destination = versions / version
    ensure_private(destination)
    archive = destination / result["asset_name"]
    if os.path.lexists(archive):
        if (
            archive.is_symlink()
            or not archive.is_file()
            or archive.stat().st_size != result["size"]
        ):
            raise ValueError(
                "A different file occupies the staging path. Inspect it before trying again."
            )
        with archive.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != result["sha256"]:
                raise ValueError(
                    "The staged archive failed verification. Inspect it before trying again."
                )
        return {**result, "status": "already_staged", "path": str(archive)}
    return updates.download_checked(result, destination)


def reserve_worker():
    """Reserve a worker environment before its queue can accept any jobs."""
    from zink_probe import update_cli

    reserve = getattr(update_cli, "reserve_queue_environment", None)
    if reserve is not None:
        reserve()
        return
    if sys.prefix == sys.base_prefix:
        return
    directory = Path(sys.prefix) / ".zink-updates"
    ensure_private(directory)
    if os.path.lexists(directory / "policy.json"):
        raise ValueError(
            "Disable standalone CLI automatic updates or use another worker environment."
        )
    marker = directory / "queue-worker"
    if os.path.lexists(marker) and (marker.is_symlink() or not marker.is_file()):
        raise ValueError("The queue worker reservation path is not a regular file.")
    marker.touch(mode=0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("enable", "disable", "status", "run", "reserve-worker")
    )
    parser.add_argument("--target", default="queue", choices=("queue", "cli"))
    parser.add_argument("--channel", choices=("stable", "candidate"), default="stable")
    parser.add_argument("--installed-version")
    args = parser.parse_args()
    try:
        if args.action == "reserve-worker":
            reserve_worker()
            return
        root = data_root(args.target)
        if args.target == "cli" and args.action == "run":
            parser.error(
                "Run 'python -m zink_probe.unified_cli update auto run' in the standalone CLI environment."
            )
        result = {"target": args.target, "data": str(root)}
        if args.action == "enable":
            if args.target == "cli" and args.installed_version is not None:
                parser.error("--installed-version applies to queue archives only.")
            enable(root, args.target, args.channel, args.installed_version)
            result["enabled"] = True
        elif args.action == "disable":
            disable(root, args.target)
            result["enabled"] = False
        elif args.action == "status":
            result["enabled"] = (root / "schedule.json").is_file()
            if result["enabled"]:
                settings = load_settings(root, args.target)
                result["channel"] = settings["channel"]
                result["installed_version"] = settings["installed_version"]
            latest = root / "latest.json"
            if latest.is_file():
                result["last_queue_check"] = json.loads(
                    latest.read_text(encoding="utf-8")
                )
        elif (root / "schedule.json").is_file():
            ensure_private(root)
            try:
                result = stage(root, load_settings(root, args.target))
            except (OSError, ValueError) as error:
                result = {"status": "error", "message": str(error)}
            result["checked_at"] = datetime.now(timezone.utc).isoformat()
            write_result(root / "latest.json", result)
        else:
            result["status"] = "disabled"
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        parser.exit(1, f"{detail.strip()}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
