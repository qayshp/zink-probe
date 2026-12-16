"""Exercise update staging and scheduler ownership without changing the host."""

import base64
import hashlib
import io
import json
import plistlib
import sys
from pathlib import Path

import pytest

from native import schedule_queue_updates as scheduler
from zink_probe import update_cli, updates


def test_linux_timer_and_service_are_owned(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    calls = []
    monkeypatch.setattr(scheduler, "run_checked", lambda *args: calls.append(args))
    command = ["/a/%n/$OWNER/my Python", "-I", "/an/update path/check.py", "run"]
    scheduler.posix_task("queue", command, True)
    service, timer = scheduler.scheduler_files("queue")
    assert 'ExecStart="/a/%%n/$$OWNER/my Python" "-I"' in service.read_text()
    assert "OnCalendar=daily" in timer.read_text()
    assert calls == [
        ("systemctl", "--user", "daemon-reload"),
        ("systemctl", "--user", "enable", "--now", timer.name),
    ]
    original = service.read_bytes()
    service.write_text("different service")
    with pytest.raises(ValueError, match="differs"):
        scheduler.posix_task("queue", command, False)
    assert service.read_text() == "different service"
    service.write_bytes(original)
    scheduler.posix_task("queue", command, False)
    assert not service.exists() and not timer.exists()
    assert calls[-2:] == [
        ("systemctl", "--user", "disable", "--now", timer.name),
        ("systemctl", "--user", "daemon-reload"),
    ]


def test_mac_agent_is_limited_to_its_label_and_path(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler.sys, "platform", "darwin")
    monkeypatch.setattr(scheduler.os, "getuid", lambda: 501, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    calls = []
    arguments = ["/some app/python", "-I", "-m", "zink_probe.unified_cli"]
    path = scheduler.scheduler_files("cli")[0]
    state = f"\n\tpath = {path}\n"

    def launchctl(*args):
        calls.append(args)
        return state if args[1] == "print" else ""

    monkeypatch.setattr(scheduler, "run_checked", launchctl)
    scheduler.posix_task("cli", arguments, True)
    contents = plistlib.loads(path.read_bytes())
    assert contents["Label"] == "org.zink-probe.cli-updates"
    assert contents["ProgramArguments"] == arguments
    assert contents["StartCalendarInterval"] == {"Hour": 12, "Minute": 15}
    state = "\n\tpath = /some other file.plist\n"
    with pytest.raises(ValueError, match="different path"):
        scheduler.posix_task("cli", arguments, False)
    assert path.is_file()
    assert calls[-1][1] == "print"
    state = f"\n\tpath = {path}\n"
    scheduler.posix_task("cli", arguments, False)
    assert not path.exists()
    assert [args[1] for args in calls] == [
        "bootstrap",
        "print",
        "print",
        "disable",
        "print",
        "bootout",
        "enable",
    ]


def test_windows_task_launches_separate_limited_helper(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    calls = []

    def run(*args, env):
        calls.append((args, env))

    monkeypatch.setattr(scheduler, "run_checked", run)
    command = [
        r"C:\path with spaces\pythonw.exe",
        "-I",
        r"C:\path with spaces\check.py",
        "run",
    ]
    scheduler.windows_task("queue", tmp_path, command, True)
    arguments, environment = calls[0]
    script = base64.b64decode(arguments[-1]).decode("utf-16-le")
    settings = json.loads(environment["ZINK_SCHEDULER_SETUP"])
    assert "Register-ScheduledTask" in script
    assert "-LogonType Interactive -RunLevel Limited" in script
    assert "Printer" not in script and "Start-ScheduledTask" not in script
    assert settings["name"].startswith("ZinkProbe-queue-Updates-")
    assert settings["execute"] == command[0]
    assert settings["arguments"] == '-I "C:\\path with spaces\\check.py" run'


@pytest.mark.skipif(sys.platform != "win32", reason="Windows account resolution")
def test_windows_removal_checks_principal_and_action(tmp_path):
    # Run the actual PowerShell branch with in-memory scheduler cmdlets. Resolve
    # real account names through Windows, without registering or removing tasks.
    from unittest.mock import patch

    command = [r"C:\standalone app\pythonw.exe", "-I", "check.py", "run"]
    with patch.object(scheduler, "run_checked") as capture:
        scheduler.windows_task("cli", tmp_path, command, False)
    args, kwargs = capture.call_args
    script = base64.b64decode(args[-1]).decode("utf-16-le")
    assert not json.loads(kwargs["env"]["ZINK_SCHEDULER_SETUP"])["install"]
    harness = (
        r"""
$ErrorActionPreference = 'Stop'
function Get-ScheduledTask {
    $owner = $user.User.Value
    $action = @{Execute=$setup.execute; Arguments=$setup.arguments}
    $t = @{State='Ready'; Actions=@($action)
           Principal=@{UserId=$owner; LogonType='Interactive'; RunLevel='Limited'}}
    switch ($case) {
        'qualified' { $t.Principal.UserId = $user.Name }
        'short' { $t.Principal.UserId = $user.Name.Split('\')[-1] }
        'foreign' { $t.Principal.UserId = 'S-1-5-19' }
        'unknown' { $t.Principal.UserId = '.\zink-missing-' + [guid]::NewGuid() }
        'missing' { $t.Principal.UserId = '' }
        'elevated' { $t.Principal.RunLevel = 'Highest' }
        'logon' { $t.Principal.LogonType = 'Password' }
        'extra' { $t.Actions += $action }
        'exe' { $action.Execute += '.other' }
        'args' { $action.Arguments += ' extra' }
        'running' { $t.State = 'Running' }
    }
    return $t
}
function Unregister-ScheduledTask {
    param($TaskPath, $TaskName, $Confirm)
    $script:removed += $TaskName
}
function Invoke-Removal {
"""
        + script
        + r"""
}
foreach ($case in 'sid','qualified','short','foreign','unknown','missing','elevated',
                   'logon','extra','exe','args','running') {
    $script:removed = @()
    $failed = $false
    try { Invoke-Removal } catch { $failed = $true }
    if ($case -in 'sid','qualified','short') {
        if ($failed -or $removed.Count -ne 1) { throw "Rejected $case" }
        Write-Output $removed[0]
    } elseif (!$failed -or $removed.Count) { throw "Unsafe removal for $case" }
}
"""
    )
    encoded = base64.b64encode(harness.encode("utf-16-le")).decode("ascii")
    output = scheduler.run_checked(*args[:-1], encoded, **kwargs)
    assert (
        output.splitlines()
        == [json.loads(kwargs["env"]["ZINK_SCHEDULER_SETUP"])["name"]] * 3
    )


def test_stages_once_and_preserves_archive_on_disable(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler.sys, "platform", "linux")
    monkeypatch.setattr(scheduler.sys, "base_prefix", "different from test prefix")
    monkeypatch.setattr(scheduler, "configure_task", lambda *args, **kwargs: None)
    queue = tmp_path / "updates"
    payload = b"candidate archive"
    info = {
        "status": "available",
        "latest_version": "0.1.0rc1",
        "asset_name": "zink-ipp-linux-x64.tar.gz",
        "size": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
    downloads = []

    def check(target, *, installed, channel):
        assert target == "queue" and installed is None and channel == "candidate"
        return info.copy()

    def download(checked, directory):
        path = directory / checked["asset_name"]
        downloads.append(path)
        path.write_bytes(payload)
        return {**checked, "status": "downloaded", "path": str(path)}

    monkeypatch.setattr(updates, "check", check)
    monkeypatch.setattr(updates, "download_checked", download, raising=False)
    scheduler.enable(queue, "queue", "candidate", None)
    command = scheduler.load_settings(queue, "queue")["command"]
    assert command[1:] == ["-I", str(queue / "check.py"), "run"]
    settings = scheduler.load_settings(queue, "queue")
    assert scheduler.stage(queue, settings)["status"] == "downloaded"
    assert scheduler.stage(queue, settings)["status"] == "already_staged"
    assert downloads == [queue / "staged" / "0.1.0rc1" / info["asset_name"]]
    downloads[0].write_bytes(payload[::-1])
    with pytest.raises(ValueError, match="Inspect it"):
        scheduler.stage(queue, settings)
    scheduler.disable(queue, "queue")
    assert not (queue / "check.py").exists()
    assert not (queue / "schedule.json").exists()
    assert downloads[0].read_bytes() == payload[::-1]


def test_stages_the_exact_verified_windows_setup_asset(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler.sys, "platform", "win32")
    monkeypatch.setattr(updates.platform, "system", lambda: "Windows")
    monkeypatch.setattr(updates.platform, "machine", lambda: "AMD64")
    package = "zink-windows-setup-x64.zip"
    payload = b"complete native archive"
    asset_url = f"{updates._RELEASES}/download/v0.1.0rc1/{package}"
    release = {
        "draft": False,
        "prerelease": True,
        "tag_name": "v0.1.0rc1",
        "assets": [
            {
                "name": package,
                "state": "uploaded",
                "size": len(payload),
                "digest": f"sha256:{hashlib.sha256(payload).hexdigest()}",
                "browser_download_url": asset_url,
            }
        ],
    }
    calls = []
    response = payload[::-1]

    def open_asset(url, hosts, *, accept):
        calls.append(url)
        if url == updates._CANDIDATES:
            return io.BytesIO(json.dumps([release]).encode())
        assert url == asset_url
        return io.BytesIO(response)

    monkeypatch.setattr(updates, "_open", open_asset)
    settings = {"installed_version": "0.0.9", "channel": "candidate"}
    with pytest.raises(updates.UpdateError, match="verification"):
        scheduler.stage(tmp_path, settings)
    staged = tmp_path / "staged" / "0.1.0rc1" / package
    assert not staged.exists()
    response = payload
    assert scheduler.stage(tmp_path, settings)["status"] == "downloaded"
    assert staged.read_bytes() == payload
    assert scheduler.stage(tmp_path, settings)["status"] == "already_staged"
    assert calls == [updates._CANDIDATES, asset_url] * 2 + [updates._CANDIDATES]


def test_status_reports_saved_configuration_and_last_check(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(scheduler.sys, "platform", "linux")
    monkeypatch.setattr(scheduler.sys, "base_prefix", "different from test prefix")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(scheduler, "configure_task", lambda *args, **kwargs: None)
    root = scheduler.data_root("queue")
    monkeypatch.setattr(scheduler.sys, "argv", ["schedule_queue_updates.py", "status"])
    scheduler.main()
    result = json.loads(capsys.readouterr().out)
    assert result["enabled"] is False and "channel" not in result
    scheduler.enable(root, "queue", "candidate", "0.1.0rc1")
    scheduler.main()
    result = json.loads(capsys.readouterr().out)
    assert result["enabled"] is True
    assert result["channel"] == "candidate"
    assert result["installed_version"] == "0.1.0rc1"
    assert "last_queue_check" not in result
    (root / "latest.json").write_text(
        json.dumps({"status": "up_to_date", "installed_version": "0.1.0rc1"}),
        encoding="utf-8",
    )
    scheduler.main()
    result = json.loads(capsys.readouterr().out)
    assert result["last_queue_check"]["status"] == "up_to_date"


def test_reserve_worker_supports_existing_wheel_without_updater(tmp_path, monkeypatch):
    monkeypatch.delattr(update_cli, "reserve_queue_environment", raising=False)
    monkeypatch.setattr(scheduler.sys, "prefix", str(tmp_path))
    directory = tmp_path / ".zink-updates"
    scheduler.ensure_private(directory)
    policy = directory / "policy.json"
    policy.write_text("{}")
    with pytest.raises(ValueError, match="Disable standalone"):
        scheduler.reserve_worker()
    marker = directory / "queue-worker"
    assert not marker.exists()
    policy.unlink()
    scheduler.reserve_worker()
    scheduler.reserve_worker()
    assert marker.is_file()
