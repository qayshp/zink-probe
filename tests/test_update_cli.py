import errno
import json
import os
import plistlib
from importlib.util import find_spec
from types import SimpleNamespace

import pytest

from zink_probe import queue_environment, unified_cli, update_check, update_cli
from zink_probe.update_lock import environment_lock


def test_check_and_queue_download_are_independent_of_printing(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(update_cli, "version", lambda package: "0.1.0")

    def check(target, *, installed, channel):
        assert target == "cli" and installed == "0.1.0"
        assert channel == "stable"
        return {"status": "no_release", "target": target}

    def download(target, directory, *, installed, channel):
        assert target == "queue" and installed == "0.1.1" and directory == tmp_path
        assert channel == "stable"
        return {"status": "downloaded", "path": str(directory / "queue.zip")}

    monkeypatch.setattr(update_cli.updates, "check", check)
    monkeypatch.setattr(update_cli.updates, "download", download)
    assert unified_cli.main(["update", "check"]) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["status"] == "no_release"
    assert checked["printer_access"] is False
    assert (
        unified_cli.main(
            [
                "update",
                "download",
                str(tmp_path),
                "--target",
                "queue",
                "--installed-version",
                "0.1.1",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "downloaded"


def test_lightweight_update_check_reports_checked_release(monkeypatch, capsys):
    calls = []

    def check(target, *, installed, channel):
        calls.append((target, installed, channel))
        return {
            "status": "available",
            "target": target,
            "installed_version": installed,
            "latest_version": "0.2.0rc1",
        }

    monkeypatch.setattr(update_check.updates, "check", check)
    assert (
        update_check.main(
            [
                "--target",
                "windows-setup",
                "--installed-version",
                "0.1.0rc1",
                "--channel",
                "candidate",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert calls == [("windows-setup", "0.1.0rc1", "candidate")]
    assert result == {
        "command": "update",
        "operation": "check",
        "printer_access": False,
        "target": "windows-setup",
        "installed_version": "0.1.0rc1",
        "status": "available",
        "latest_version": "0.2.0rc1",
        "ok": True,
    }


def test_lightweight_update_check_reports_errors_as_json(monkeypatch, capsys):
    def check(*args, **kwargs):
        raise update_check.updates.UpdateError("Offline")

    monkeypatch.setattr(update_check.updates, "check", check)
    assert (
        update_check.main(
            [
                "--target",
                "windows-setup",
                "--installed-version",
                "0.1.0rc1",
                "--channel",
                "candidate",
            ]
        )
        == 1
    )
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert result["error"] == "UpdateError: Offline"
    assert result["ok"] is False


def test_install_rejects_system_python_before_contacting_github(monkeypatch, capsys):
    monkeypatch.setattr(update_cli.sys, "base_prefix", update_cli.sys.prefix)
    assert unified_cli.main(["update", "install"]) == 1
    assert "virtual environment" in json.loads(capsys.readouterr().out)["error"]


def test_windows_install_refuses_the_running_console_launcher(monkeypatch, capsys):
    monkeypatch.setattr(update_cli.sys, "base_prefix", "/different/base")
    monkeypatch.setattr(update_cli.sys, "platform", "win32")
    monkeypatch.setattr(update_cli.sys.modules["__main__"], "__spec__", None)
    assert unified_cli.main(["update", "install"]) == 1
    assert (
        "python -m zink_probe.unified_cli"
        in json.loads(capsys.readouterr().out)["error"]
    )


def test_install_uses_only_the_verified_wheel(monkeypatch, capsys):
    monkeypatch.setattr(update_cli.sys, "base_prefix", "/different/base")
    monkeypatch.setattr(
        update_cli.sys.modules["__main__"],
        "__spec__",
        find_spec("zink_probe.unified_cli"),
    )
    installed_versions = iter(["0.1.0", "0.1.1"])
    monkeypatch.setattr(update_cli, "version", lambda package: next(installed_versions))

    def download(target, directory, *, installed, channel):
        assert target == "cli" and installed == "0.1.0"
        assert channel == "stable"
        wheel = directory / "zink_probe-0.1.1-py3-none-any.whl"
        wheel.write_bytes(b"test")
        return {"status": "downloaded", "path": str(wheel), "latest_version": "0.1.1"}

    def install(command, **kwargs):
        assert command[:3] == [update_cli.sys.executable, "-m", "pip"]
        assert "--no-index" in command and command[-1].endswith("py3-none-any.whl")
        assert "--require-virtualenv" in command and "--no-input" in command
        assert kwargs["env"]["PIP_CONFIG_FILE"] == os.devnull
        assert kwargs["timeout"] == 120
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(update_cli.updates, "download", download)
    monkeypatch.setattr(update_cli.subprocess, "run", install)
    assert unified_cli.main(["update", "install"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "installed"
    assert result["installed_version"] == "0.1.1"
    assert "path" not in result


@pytest.fixture
def auto_cli(monkeypatch, tmp_path, capsys):
    directory = tmp_path / ".zink-updates"
    monkeypatch.setattr(update_cli, "_update_directory", lambda: directory)
    monkeypatch.setattr(update_cli, "_require_standalone", lambda: None)
    monkeypatch.setattr(update_cli, "_require_install_invocation", lambda: None)
    monkeypatch.setattr(update_cli.sys, "base_prefix", "/other")
    monkeypatch.setattr(update_cli, "version", lambda name: "0.1.0")

    def run(*args):
        assert unified_cli.main(["update", "auto", *args]) == 0
        return json.loads(capsys.readouterr().out)

    return directory, run


def test_scheduled_update_is_opt_in_throttled_and_records_outcome(
    monkeypatch, auto_cli
):
    directory, run = auto_cli
    checked = []
    installed = []

    def download(target, destination, *, installed, channel):
        checked.append((target, installed, channel))
        # Checking the release never blocks a print command.
        with environment_lock(directory, exclusive=False) as acquired:
            assert acquired
        return {"status": "downloaded", "latest_version": "0.2.0rc1", "path": "wheel"}

    def install(result, output):
        with environment_lock(directory, exclusive=False) as acquired:
            assert not acquired
        installed.append(result["path"])
        output["status"] = "installed"

    monkeypatch.setattr(update_cli.updates, "download", download)
    monkeypatch.setattr(update_cli, "_install_wheel", install)
    assert run("run")["status"] == "disabled" and not directory.exists()
    assert not checked
    assert run("enable", "--channel", "candidate")["channel"] == "candidate"
    assert run("run")["status"] == "installed"
    assert checked == [("cli", "0.1.0", "candidate")] and installed == ["wheel"]
    assert run("status")["last_outcome"] == {
        "status": "installed",
        "latest_version": "0.2.0rc1",
    }
    assert run("run")["status"] == "throttled" and len(checked) == 1
    assert run("disable")["status"] == "disabled"
    assert run("run")["status"] == "disabled" and len(checked) == 1


def test_scheduled_update_skips_an_active_command(monkeypatch, auto_cli, capsys):
    directory, run = auto_cli
    monkeypatch.setattr(
        update_cli.updates, "download", lambda *a, **kw: pytest.fail("Busy environment")
    )
    run("enable")
    with environment_lock(directory, exclusive=False) as acquired:
        assert acquired
        with environment_lock(directory, exclusive=False) as other:
            assert other
        assert run("run")["status"] == "busy"
    with environment_lock(directory, exclusive=True) as acquired:
        assert acquired
        assert unified_cli.main(["prepare", "input.jpg", "new-output"]) == 1
        assert "environment is busy" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("command", ["submit", "reconcile"])
def test_first_opt_in_cannot_race_a_job_that_already_started(
    monkeypatch, auto_cli, capsys, command
):
    directory, run = auto_cli
    monkeypatch.setattr(update_cli, "_cli_in_venv", lambda: True)
    with update_cli.command_guard(SimpleNamespace(command=command)):
        assert not (directory / "policy.json").exists()
        assert unified_cli.main(["update", "auto", "enable"]) == 1
        assert "environment is busy" in json.loads(capsys.readouterr().out)["error"]
        assert run("run")["status"] == "busy"
    assert run("enable")["status"] == "enabled"


def test_unconfigured_read_only_environment_can_still_run_a_job(monkeypatch, auto_cli):
    directory, _ = auto_cli
    mkdir = type(directory).mkdir

    def unwriteable(path, **kwargs):
        if path == directory:
            raise OSError(errno.EROFS, "read-only filesystem")
        return mkdir(path, **kwargs)

    monkeypatch.setattr(update_cli, "_cli_in_venv", lambda: True)
    monkeypatch.setattr(type(directory), "mkdir", unwriteable)
    with update_cli.command_guard(SimpleNamespace(command="submit")):
        assert not directory.exists()


def test_scheduled_install_rechecks_consent_after_download(monkeypatch, auto_cli):
    _, run = auto_cli

    def download(*args, **kwargs):
        assert run("disable")["status"] == "disabled"
        return {"status": "downloaded", "latest_version": "0.2.0", "path": "wheel"}

    monkeypatch.setattr(update_cli.updates, "download", download)
    monkeypatch.setattr(
        update_cli,
        "_install_wheel",
        lambda *a: pytest.fail("Opt-out must prevent installation"),
    )
    run("enable")
    assert run("run")["status"] == "superseded"


def test_scheduled_update_failure_does_not_stop_cli_and_is_visible(
    monkeypatch, auto_cli
):
    _, run = auto_cli

    def download(*args, **kwargs):
        raise update_cli.updates.UpdateError("Offline")

    monkeypatch.setattr(update_cli.updates, "download", download)
    run("enable")
    output = run("run")
    assert output["status"] == "update_failed" and output["error"] == "Offline"
    assert run("status")["last_outcome"] == {
        "status": "update_failed",
        "error": "Offline",
    }
    assert run("run")["status"] == "throttled"


def test_queue_can_reserve_idle_worker_but_cannot_reuse_enabled_cli(auto_cli):
    directory, run = auto_cli
    run("enable")
    with pytest.raises(RuntimeError, match="different Python"):
        update_cli.reserve_queue_environment()
    run("disable")
    update_cli.reserve_queue_environment()
    assert queue_environment.is_queue_worker(directory)


def test_enable_refuses_reserved_queue_without_creating_policy(
    monkeypatch, tmp_path, capsys
):
    directory = tmp_path / ".zink-updates"
    directory.mkdir()
    (directory / "queue-worker").touch()
    monkeypatch.setattr(update_cli, "_update_directory", lambda: directory)
    assert unified_cli.main(["update", "auto", "enable"]) == 1
    assert "belongs to a print queue" in json.loads(capsys.readouterr().out)["error"]
    assert not (directory / "policy.json").exists()


def test_recognizes_prior_macos_and_linux_queue_worker_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(queue_environment.Path, "home", lambda: tmp_path)
    worker = (tmp_path / "My printer $test" / ".venv").resolve()
    python = worker / "bin/python"
    agents = tmp_path / "Library/LaunchAgents"
    agents.mkdir(parents=True)
    (agents / "org.zink-probe.select.fill-capture.plist").write_bytes(
        plistlib.dumps({"ProgramArguments": ["/local/bridge", str(python)]})
    )
    units = tmp_path / ".config/systemd/user"
    units.mkdir(parents=True)
    quoted_python = str(python).replace("\\", "\\\\").replace("$", "$$")
    (units / "zink-select-fill-capture.service").write_text(
        f'ExecStart="/local/bridge" "{quoted_python}" "/config.json"\n',
        encoding="utf-8",
    )
    assert queue_environment._mac_worker(worker)
    assert queue_environment._linux_worker(worker)
    assert not queue_environment._mac_worker(worker.with_name("cli"))
    assert not queue_environment._linux_worker(worker.with_name("cli"))


@pytest.mark.parametrize("generation", [False, True])
def test_recognizes_prior_windows_queue_worker_paths(tmp_path, generation):
    capture = tmp_path / "capture"
    capture.mkdir()
    (capture / "config.json").write_text(
        json.dumps({"schema": 1, "mode": "capture", "data_dir": str(capture)}),
        encoding="utf-8-sig",
    )
    parent = capture / "runtime" / "generation-id" if generation else tmp_path
    assert queue_environment._windows_worker(parent / "venv")
    assert not queue_environment._windows_worker(tmp_path / "zink-cli" / "venv")
