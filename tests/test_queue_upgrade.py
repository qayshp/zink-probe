"""Exercise the scheduled capture handoff with local assets and no real services."""

import hashlib
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from unittest.mock import Mock

import pytest

from native import queue_upgrade as upgrade
from native import schedule_queue_updates as scheduler
from zink_probe import updates
from zink_probe.update_lock import environment_lock

OLD = "0.1.0rc2"
NEW = "0.1.0rc3"
WHEEL = f"zink_probe-{NEW}-py3-none-any.whl"
LAYOUTS = ("fill", "preserve-edges")


def bridge_archive(*names):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name in names:
            item = tarfile.TarInfo(name)
            if name == "link":
                item.name = "zink-ipp"
                item.type = tarfile.SYMTYPE
                item.linkname = "other"
            else:
                item.size = len(b"bridge")
            archive.addfile(item, io.BytesIO(b"bridge"))
    return stream.getvalue()


def setup_archive(*extra):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(f"wheel/{WHEEL}", b"worker")
        archive.writestr("runtime/zink-ipp.exe", b"bridge")
        archive.writestr("runtime/library.dll", b"library")
        archive.writestr("Update-SelectBridgeWindow.ps1", b"untrusted")
        for name in extra:
            archive.writestr(name, b"other")
    return stream.getvalue()


@pytest.fixture
def queue(monkeypatch, tmp_path):
    root = tmp_path / "queue updates"
    monkeypatch.setattr(scheduler, "data_root", lambda target: root)
    monkeypatch.setattr(scheduler, "configure_task", Mock())
    monkeypatch.setattr(sys, "base_prefix", "other base")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    (tmp_path / "pythonw.exe").touch()
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setattr(updates, "_open", Mock(side_effect=AssertionError("network")))
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError("process")))
    return root


def mock_release(monkeypatch, platform, worker=NEW):
    system = {"linux": "Linux", "darwin": "Darwin", "win32": "Windows"}[platform]
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(updates.platform, "system", lambda: system)
    monkeypatch.setattr(updates.platform, "machine", lambda: "AMD64")
    if platform == "win32":
        files = {"zink-windows-setup-x64.zip": setup_archive()}
    else:
        files = {updates._queue_asset(): bridge_archive("zink-ipp")}
        if worker:
            files[f"zink_probe-{worker}-py3-none-any.whl"] = b"worker"
    downloads = []

    def open_asset(url, hosts, *, accept):
        if url == updates._CANDIDATES:
            # Simulate a new release between selecting the bridge and its wheel.
            tag = f"v{worker if downloads and worker else NEW}"
            assets = [
                {
                    "name": name,
                    "state": "uploaded",
                    "size": len(payload),
                    "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
                    "browser_download_url": f"{updates._RELEASES}/download/{tag}/{name}",
                }
                for name, payload in files.items()
            ]
            release = {
                "tag_name": tag,
                "draft": False,
                "prerelease": True,
                "assets": assets,
            }
            return io.BytesIO(json.dumps([release]).encode())
        name = url.rsplit("/", 1)[1]
        downloads.append(name)
        return io.BytesIO(files[name])

    monkeypatch.setattr(updates, "_open", open_asset)
    return downloads


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
def test_partial_handoff_resumes_only_remaining_layout(queue, monkeypatch, platform):
    downloads = mock_release(monkeypatch, platform)
    scheduler.enable(queue, "queue", "candidate", OLD, LAYOUTS)
    helpers = queue / "capture-upgrade"
    handed_off = []

    def run(command, **kwargs):
        def arg(flag):
            return command[command.index(flag) + 1]

        if platform == "win32":
            assert arg("-File") == helpers / "Update-SelectBridgeWindow.ps1"
            assert arg("-ExpectedVersion") == OLD and arg("-UpgradeVersion") == NEW
            binary = arg("-NativeDirectory") / "zink-ipp.exe"
            assert binary.with_name("library.dll").read_bytes() == b"library"
            assert not (binary.parent.parent / "Update-SelectBridgeWindow.ps1").exists()
            wheel = arg("-Wheel")
            layout = {
                "ZinkProbe-Select": "fill",
                "ZinkProbe-Select-PreserveEdges": "preserve-edges",
            }[arg("-TaskName")]
        else:
            assert command[1:4] == ("-I", "-B", helpers / "upgrade_posix_capture.py")
            assert arg("--expected-version") == OLD and arg("--version") == NEW
            binary, wheel, layout = arg("--binary"), arg("--wheel"), arg("--layout")
        assert binary.read_bytes() == b"bridge"
        assert wheel.name == WHEEL and wheel.read_bytes() == b"worker"
        handed_off.append(layout)
        if len(handed_off) == 2:
            return subprocess.CompletedProcess(command, 1, "", "busy or live")
        marker = "ZINK_UPDATED" if layout == "fill" else "ZINK_CURRENT"
        return subprocess.CompletedProcess(command, 0, f"details\n{marker}\n", "")

    monkeypatch.setattr(subprocess, "run", run)
    result = scheduler.check_queue(queue)
    assert result["status"] == "deferred"
    assert result["capture"] == {
        "fill": "configured",
        "preserve-edges": {"deferred": "busy or live"},
    }
    settings = scheduler.load_settings(queue, "queue")
    assert settings["installed_version"] == OLD
    assert settings["capture_versions"] == {"fill": NEW, "preserve-edges": OLD}
    result = scheduler.check_queue(queue)
    assert result["status"] == "next_launch"
    assert result["capture"] == dict.fromkeys(LAYOUTS, "already_configured")
    assert scheduler.load_settings(queue, "queue")["installed_version"] == NEW
    assert scheduler.check_queue(queue)["status"] == "up_to_date"
    assert handed_off == ["fill", "preserve-edges", "preserve-edges"]
    assert downloads == (
        ["zink-windows-setup-x64.zip"]
        if platform == "win32"
        else [updates._queue_asset(), WHEEL]
    )
    scheduler.disable(queue, "queue")
    assert not helpers.exists()
    assert (queue / "staged" / NEW / downloads[0]).is_file()


@pytest.mark.parametrize(
    "args",
    [
        ["enable", "--apply-capture", "fill"],
        ["enable", "--apply-capture", "live", "--installed-version", OLD],
        [
            "enable",
            "--apply-capture",
            "fill",
            "--apply-capture",
            "fill",
            "--installed-version",
            OLD,
        ],
        ["enable", "--apply-capture", "fill", "--target", "cli"],
        ["run", "--apply-capture", "fill"],
    ],
)
def test_reject_invalid_opt_in(queue, monkeypatch, args):
    monkeypatch.setattr(sys, "argv", ["schedule_queue_updates.py", *args])
    with pytest.raises(SystemExit) as error:
        scheduler.main()
    assert error.value.code != 0
    scheduler.configure_task.assert_not_called()
    assert not (queue / "schedule.json").exists()


def test_no_layout_keeps_download_only(queue, monkeypatch):
    downloads = mock_release(monkeypatch, "linux")
    scheduler.enable(queue, "queue", "candidate", OLD)
    assert scheduler.check_queue(queue)["status"] == "downloaded"
    assert downloads == [updates._queue_asset()]
    assert not (queue / "capture-upgrade").exists()


def test_lock_blocks_update_and_removal(queue):
    scheduler.enable(queue, "queue", "stable", OLD, LAYOUTS)
    with environment_lock(queue, exclusive=True) as acquired:
        assert acquired
        assert scheduler.check_queue(queue)["status"] == "busy"
        with pytest.raises(ValueError, match="running"):
            scheduler.disable(queue, "queue")
        assert scheduler.configure_task.call_count == 1
    scheduler.disable(queue, "queue")
    assert scheduler.configure_task.call_count == 2


def test_refuse_changed_helper_and_leave_it_on_disable(queue):
    scheduler.enable(queue, "queue", "stable", OLD, LAYOUTS)
    base = queue / "capture-upgrade"
    helper = base / "queue_upgrade.py"
    helper.write_bytes(b"changed")
    with pytest.raises(ValueError, match="files changed"):
        scheduler.check_queue(queue)
    scheduler.disable(queue, "queue")
    assert list(base.iterdir()) == [helper]
    assert helper.read_bytes() == b"changed"


def test_refuse_unrecognized_saved_layout(queue):
    scheduler.enable(queue, "queue", "stable", OLD, LAYOUTS)
    settings = scheduler.load_settings(queue, "queue")
    settings["capture_versions"]["live"] = OLD
    scheduler.write_result(queue / "schedule.json", settings)
    with pytest.raises(ValueError, match="configuration"):
        scheduler.check_queue(queue)


@pytest.mark.parametrize("worker", [None, "0.1.0rc4"])
def test_require_matching_posix_worker(queue, monkeypatch, worker):
    downloads = mock_release(monkeypatch, "linux", worker)
    scheduler.enable(queue, "queue", "candidate", OLD, LAYOUTS)
    with pytest.raises(ValueError, match="Matching worker"):
        scheduler.check_queue(queue)
    assert downloads == [updates._queue_asset()]
    assert scheduler.load_settings(queue, "queue")["installed_version"] == OLD


@pytest.mark.parametrize(
    "stdout", ["", "ZINK_UPDATED\nfailed later", "not ZINK_CURRENT"]
)
def test_zero_exit_requires_final_confirmation(queue, monkeypatch, stdout):
    mock_release(monkeypatch, "darwin")
    scheduler.enable(queue, "queue", "candidate", OLD, ["fill"])
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout, ""),
    )
    result = scheduler.check_queue(queue)
    assert result["status"] == "deferred"
    assert "confirm" in result["capture"]["fill"]["deferred"]
    assert scheduler.load_settings(queue, "queue")["capture_versions"] == {"fill": OLD}


@pytest.mark.parametrize(
    "name",
    [
        "runtime/../escape",
        "runtime/NUL.txt",
        "runtime/ZINK-IPP.exe",
        "wheel/unrelated.whl",
    ],
)
def test_reject_unexpected_windows_entries(tmp_path, name):
    archive = tmp_path / "setup.zip"
    archive.write_bytes(setup_archive(name))
    with pytest.raises(ValueError, match="archive entry"):
        upgrade._windows_files(archive, tmp_path, WHEEL)
    assert not (tmp_path / "escape").exists()


@pytest.mark.parametrize("names", [("other",), ("link",), ("zink-ipp", "zink-ipp")])
def test_require_one_regular_bridge(tmp_path, names):
    archive = tmp_path / "bridge.tar.gz"
    archive.write_bytes(bridge_archive(*names))
    with pytest.raises(ValueError, match="archive"):
        upgrade._posix_binary(archive, tmp_path)


def test_staged_snapshot_is_verified_again(tmp_path):
    stage = tmp_path / "staged"
    stage.mkdir()
    binary = stage / "bridge.tar.gz"
    binary.write_bytes(b"edited")
    expected = {"size": 6, "sha256": hashlib.sha256(b"bridge").hexdigest()}
    with pytest.raises(ValueError, match="changed"):
        upgrade._copy_verified(binary, expected, tmp_path)
