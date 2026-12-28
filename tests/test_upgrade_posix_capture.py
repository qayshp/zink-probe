"""Disposable service templates. No system queues, processes or network."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from native import upgrade_posix_capture as updater
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(
    os.name != "posix" or os.getuid() == 0,
    reason="POSIX per-user file ownership and lock semantics",
)

OLD, NEW = "0.1.0rc1", "0.1.0rc2"


def write(path, content=b""):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o600)


def worker(venv, version):
    venv.mkdir(mode=0o700)
    write(venv / "bin/python", version.encode())
    write(venv / ".zink-updates/queue-worker")
    write(venv / "pyvenv.cfg")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    def create(platform="linux", layout="fill", on_demand=True):
        home = tmp_path.resolve() / "temporary home $ %"
        root, unit = updater.service_paths(home, platform, layout)
        root.mkdir(mode=0o700, parents=True)
        for name in ("jobs", "incoming", "spool"):
            (root / name).mkdir(mode=0o700)
        write(root / "spool/queue.state", b'Job id="1" state="9"\n')
        write(
            root / "jobs/job-one/result.json",
            json.dumps(
                {
                    "state": "captured",
                    "local_id": "job-one",
                    "bluetooth_opened": False,
                    "mode": "capture",
                    "preparation_mode": layout,
                }
            ).encode(),
        )
        write(
            root / "config.json",
            json.dumps(
                {
                    "schema": 1,
                    "mode": "capture",
                    "data_dir": str(root),
                    "preparation_mode": layout,
                }
            ).encode(),
        )
        worker(home / "original", OLD)
        original = home / "zink-ipp"
        write(original, b"older")
        original.chmod(0o700)
        service = updater.Service(
            root, unit, layout, original, home / "original/bin/python", 9123, on_demand
        )
        contents, queue, uri = service.template()
        write(unit, contents)
        if on_demand and platform == "linux":
            write(unit.with_suffix(".socket"), updater.linux.socket_unit(9123).encode())
        binary = home / "download/zink-ipp"
        wheel = binary.parent / f"zink_probe-{NEW}-py3-none-any.whl"
        write(binary, b"updated")
        write(wheel)
        args = (home, platform, layout, OLD, NEW, binary, wheel)

        def fake_run(*command, timeout=20):
            prog, *params = command
            if prog == updater.mac.LAUNCHCTL and params[0] == "print":
                return f"path = {unit}"
            if prog == "/usr/bin/systemctl" and params[:2] == ["--user", "show"]:
                return f"FragmentPath={unit.parent / params[2]}\nDropInPaths="
            if prog == "/usr/bin/lpstat" and params[-1] == queue:
                return f"device for {queue}: {uri}" if "-v" in params else ""
            if Path(prog).name == "python" and params[:2] == ["-I", "-B"]:
                if params[2] == "-c":
                    return prog.read_text()
                assert prog == service.python
                assert params[2].name == "schedule_queue_updates.py"
                assert params[3:5] == ["prepare-worker", "--destination"]
                assert params[6:] == ["--wheel", wheel, "--version", NEW]
                worker(params[5], NEW)
                return ""
            if Path(prog).name == "zink-ipp" and prog != original:
                assert prog.read_bytes() == b"updated"
                return {
                    "--version": "zink-ipp 0.1",
                    "--supports-on-demand": "socket-activation-v1",
                }[params[0]]
            pytest.fail(f"Unexpected system command {command}")

        monkeypatch.setattr(updater, "run", fake_run)
        return service, args

    return create


@pytest.mark.parametrize("platform", ["darwin", "linux"])
@pytest.mark.parametrize("on_demand", [False, True])
@pytest.mark.parametrize("layout", ["fill", "preserve-edges"])
def test_next_load_only(setup, platform, on_demand, layout):
    service, args = setup(platform, layout, on_demand)
    unit, root = service.unit, service.root
    previous = unit.read_bytes()
    saved = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert updater.upgrade(*args) == "ZINK_UPDATED"
    new = updater.inspect(root, unit, layout)
    generation = new.binary.parent
    assert generation.parent == root / "runtime"
    assert new.python == generation / "venv/bin/python"
    assert new.on_demand is on_demand and new.port == service.port
    assert new.binary.read_bytes() == b"updated"
    assert new.python.read_text() == NEW
    assert (generation / "previous-service").read_bytes() == previous
    assert updater.upgrade(*args) == "ZINK_CURRENT"
    assert list((root / "runtime").iterdir()) == [generation]
    assert service.binary.read_bytes() == b"older"
    assert service.python.read_text() == OLD
    assert saved == {p: p.read_bytes() for p in saved}
    args[-2].write_bytes(b"different")
    with pytest.raises(ValueError, match="differs"):
        updater.upgrade(*args)


@pytest.mark.parametrize(
    "problem",
    [
        "live",
        "credentials",
        "incoming",
        "unresolved",
        "spool",
        "socket",
        "service",
        "linked-unit",
        "owner",
        "worker",
        "standalone",
    ],
)
def test_reject_unsafe_installation(setup, problem):
    service, args = setup()
    root, unit = service.root, service.unit
    if problem in ("live", "credentials"):
        config = root / "config.json"
        data = json.loads(config.read_text())
        data.update({"mode": "live"} if problem == "live" else {"address": "dummy"})
        write(config, json.dumps(data).encode())
    elif problem == "incoming":
        write(root / "incoming/job.rgb")
    elif problem == "unresolved":
        write(root / "jobs/job-one/result.json", b'{"state": "stopped"}')
    elif problem == "spool":
        write(root / "spool/queue.state", b'Job id="1" state="5"\n')
    elif problem == "socket":
        write(unit.with_suffix(".socket"), b"unexpected")
    elif problem == "service":
        write(unit, unit.read_bytes() + b"ExecStartPost=custom\n")
    elif problem == "linked-unit":
        target = unit.with_suffix(".real")
        unit.rename(target)
        unit.symlink_to(target)
    elif problem == "owner":
        unit.chmod(0o666)
    elif problem == "worker":
        service.python.write_text("0.3.0")
    elif problem == "standalone":
        write(service.python.parent.parent / ".zink-updates/policy.json")
    saved = unit.read_bytes()
    with pytest.raises(ValueError):
        updater.upgrade(*args)
    assert unit.read_bytes() == saved
    assert not (root / "runtime").exists()


@pytest.mark.parametrize(
    "failure",
    ["endpoint", "print", "conflict", "build", "socket", "version", "override"],
)
def test_stop_before_switch(setup, monkeypatch, failure):
    service, args = setup()
    old = service.unit.read_bytes()
    base_run = updater.run
    pending_query = 0

    def failure_run(*command, **kwargs):
        nonlocal pending_query
        if failure == "endpoint" and "-v" in command:
            return "wrong address"
        if failure == "override" and "show" in command:
            return "DropInPaths=custom.service"
        if failure == "socket" and "--supports-on-demand" in command:
            return "unsupported"
        if failure == "print" and "not-completed" in command:
            pending_query += 1
            if pending_query == 2:
                return "queue-10"
        if "prepare-worker" in command:
            if failure == "conflict":
                write(service.root / "incoming/job.rgb")
            if failure == "build":
                raise subprocess.CalledProcessError(1, command)
        if failure == "version" and "-c" in command and command[0] != service.python:
            return OLD
        return base_run(*command, **kwargs)

    monkeypatch.setattr(updater, "run", failure_run)
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        updater.upgrade(*args)
    assert service.unit.read_bytes() == old
    assert not list((service.root / "runtime").glob("*"))
    if failure == "print":
        assert pending_query == 2
    if failure == "conflict":
        assert (service.root / "incoming/job.rgb").exists()


def test_downgrade_refused_before_build(setup):
    service, args = setup()
    with pytest.raises(ValueError, match="downgrade"):
        updater.upgrade(*args[:3], NEW, OLD, *args[5:])
    assert not (service.root / "runtime").exists()


def test_atomic_switch_failure_retains_previous_service(setup, monkeypatch):
    service, args = setup("darwin")
    before = service.unit.read_bytes()

    def fail_replace(source, destination):
        assert destination == service.unit
        assert Path(source).parent == service.unit.parent
        assert Path(source).read_bytes() != before
        raise OSError("read-only")

    monkeypatch.setattr(updater.os, "replace", fail_replace)
    with pytest.raises(OSError, match="read-only"):
        updater.upgrade(*args)
    assert service.unit.read_bytes() == before
    assert list(service.unit.parent.iterdir()) == [service.unit]
    assert not list((service.root / "runtime").iterdir())


def test_changed_service_is_never_overwritten(setup, monkeypatch):
    service, args = setup()
    command = updater.run

    def concurrent_edit(*parts, **kwargs):
        if "prepare-worker" in parts:
            write(service.unit, b"custom service")
        return command(*parts, **kwargs)

    monkeypatch.setattr(updater, "run", concurrent_edit)
    with pytest.raises(ValueError):
        updater.upgrade(*args)
    assert service.unit.read_bytes() == b"custom service"


def test_concurrent_updaters_cannot_replace_same_service(setup):
    import fcntl

    service, args = setup("darwin")
    fd = os.open(service.root, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            updater.upgrade(*args)
    finally:
        os.close(fd)
    assert not (service.root / "runtime").exists()
