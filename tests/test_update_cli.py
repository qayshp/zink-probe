import json
from importlib.util import find_spec
from types import SimpleNamespace

from zink_probe import unified_cli, update_cli


def test_check_and_queue_download_are_independent_of_printing(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(update_cli, "version", lambda package: "0.1.0")

    def check(target, *, installed):
        assert target == "cli" and installed == "0.1.0"
        return {"status": "no_release", "target": target}

    def download(target, directory, *, installed):
        assert target == "queue" and installed == "0.1.1" and directory == tmp_path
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

    def download(target, directory, *, installed):
        assert target == "cli" and installed == "0.1.0"
        wheel = directory / "zink_probe-0.1.1-py3-none-any.whl"
        wheel.write_bytes(b"test")
        return {"status": "downloaded", "path": str(wheel), "latest_version": "0.1.1"}

    def install(command, **kwargs):
        assert command[:3] == [update_cli.sys.executable, "-m", "pip"]
        assert "--no-index" in command and command[-1].endswith("py3-none-any.whl")
        assert kwargs["timeout"] == 120
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(update_cli.updates, "download", download)
    monkeypatch.setattr(update_cli.subprocess, "run", install)
    assert unified_cli.main(["update", "install"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "installed"
    assert result["installed_version"] == "0.1.1"
    assert "path" not in result
