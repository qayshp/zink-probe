"""Capture service planning, registration wait and installation; no system changes."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

NATIVE = Path(__file__).resolve().parents[1] / "native"
spec = importlib.util.spec_from_file_location(
    "install_linux_capture", NATIVE / "install_linux_capture.py"
)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

smoke_spec = importlib.util.spec_from_file_location(
    "cups_capture_smoke", NATIVE / "cups_capture_smoke.py"
)
smoke = importlib.util.module_from_spec(smoke_spec)
sys.path.insert(0, str(NATIVE))
try:
    smoke_spec.loader.exec_module(smoke)
finally:
    sys.path.remove(str(NATIVE))
validator = sys.modules["validate_linux_capture"]


@pytest.fixture
def fake_clock(monkeypatch):
    now = 0.0
    sleeps = []

    def monotonic():
        return now

    def sleep(seconds):
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    monkeypatch.setattr(installer.time, "monotonic", monotonic)
    monkeypatch.setattr(installer.time, "sleep", sleep)
    return sleeps


def test_plan_is_capture_only_and_separates_profiles(tmp_path):
    plans = [
        installer.plan(
            tmp_path / "binary", tmp_path / "venv/python", tmp_path, mode, port
        )
        for mode, port in (("fill", 8631), ("preserve-edges", 8632))
    ]
    assert not list(tmp_path.iterdir())
    assert plans[0][0] != plans[1][0] and plans[0][1] != plans[1][1]
    for root, name, unit, register in plans:
        assert "capture" in name and root.name.endswith("capture")
        assert "NoNewPrivileges=yes" in unit
        assert "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6" in unit
        assert "AF_BLUETOOTH" not in unit
        configure, enable = register
        assert "printer-error-policy=abort-job" in configure
        assert "printer-is-shared=false" in configure
        assert "-d" not in configure and "-d" not in enable
        assert "-E" not in configure and "-E" in enable
        base = configure[configure.index("-v") + 1]
        assert base.endswith("/ipp/print")
        assert enable[enable.index("-v") + 1] == base + "?version=1.0"


def test_wait_for_ppd_polls_until_interface_is_ready(monkeypatch, fake_clock):
    calls = []
    listings = iter(
        [
            "printer Zink_CI_Capture now printing. enabled since Thu 01 Jan 1970.\n",
            "printer Zink_CI_Capture is idle. enabled since Thu 01 Jan 1970.\n"
            "\tInterface: /etc/cups/ppd/Zink_CI_Capture.ppd\n",
        ]
    )

    def fake_check_output(command, **kwargs):
        calls.append((command, kwargs))
        return next(listings)

    monkeypatch.setattr(installer.subprocess, "check_output", fake_check_output)
    result = installer.wait_for_ppd("Zink_CI_Capture", timeout=1.0, interval=0.25)
    assert result == {
        "check": "lpstat -l -p reports a PPD interface",
        "interface": "/etc/cups/ppd/Zink_CI_Capture.ppd",
        "ready": True,
        "attempts": 2,
        "elapsed_seconds": 0.25,
        "timeout_seconds": 1.0,
    }
    assert fake_clock == [0.25]
    assert calls[0][0][1:] == ["-l", "-p", "Zink_CI_Capture"]
    assert calls[0][1]["env"]["LC_ALL"] == "C"


def test_wait_for_ppd_timeout_is_bounded(monkeypatch, fake_clock):
    checks = 0

    def fake_check_output(command, **kwargs):
        nonlocal checks
        checks += 1
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(installer.subprocess, "check_output", fake_check_output)
    with pytest.raises(TimeoutError, match="within 1 seconds after 4 checks"):
        installer.wait_for_ppd("Zink_CI_Capture", timeout=1.0, interval=0.25)
    assert checks == 4
    assert fake_clock == [0.25, 0.25, 0.25, 0.25]


def test_wait_for_ppd_bounds_hung_lpstat(monkeypatch, fake_clock):
    limits = []

    def hang(command, **kwargs):
        limits.append(kwargs["timeout"])
        if len(limits) == 1:
            return ""
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(installer.subprocess, "check_output", hang)
    with pytest.raises(TimeoutError, match="within 1 seconds after 2 checks"):
        installer.wait_for_ppd("Zink_CI_Capture", timeout=1.0, interval=0.25)
    assert limits == [1.0, 0.75]


def test_wait_for_ppd_stops_if_bridge_exits(monkeypatch):
    class ExitedProcess:
        returncode = 9

        def poll(self):
            return self.returncode

    monkeypatch.setattr(
        installer.subprocess,
        "check_output",
        lambda *a, **kw: pytest.fail("No check should run after the bridge exits"),
    )
    with pytest.raises(RuntimeError, match="exited during queue registration"):
        installer.wait_for_ppd("Zink_CI_Capture", process=ExitedProcess())


def test_smoke_registers_queue_after_waiting_for_ppd(tmp_path, monkeypatch):
    events = []
    configure = ["lpadmin", "configure"]
    enable = ["lpadmin", "enable"]
    check = {
        "check": "lpstat -l -p reports a PPD interface",
        "interface": "/etc/cups/ppd/Zink_CI_Capture.ppd",
        "ready": True,
        "attempts": 2,
        "elapsed_seconds": 0.25,
        "timeout_seconds": 30.0,
    }
    process = object()

    def fake_wait(queue, *, process):
        events.append(("wait", queue, process))
        return check

    monkeypatch.setattr(
        smoke, "registration_commands", lambda q, p, d: (configure, enable)
    )
    monkeypatch.setattr(
        smoke, "command", lambda *args: events.append(("command", args))
    )
    monkeypatch.setattr(smoke, "wait_for_ppd", fake_wait)
    record_path = tmp_path / "registration-check.json"
    result = smoke.register_queue("Zink_CI_Capture", 8632, process, record_path)
    assert result is check
    assert events == [
        ("command", tuple(configure)),
        ("wait", "Zink_CI_Capture", process),
        ("command", tuple(enable)),
    ]
    assert json.loads(record_path.read_text()) == check


def test_smoke_records_ppd_wait_failure(tmp_path, monkeypatch):
    events = []
    configure = ["lpadmin", "configure"]
    enable = ["lpadmin", "enable"]
    monkeypatch.setattr(
        smoke, "registration_commands", lambda q, p, d: (configure, enable)
    )
    monkeypatch.setattr(smoke, "command", lambda *args: events.append(args))

    def fail_wait(queue, *, process):
        raise TimeoutError("CUPS did not load the PPD")

    monkeypatch.setattr(smoke, "wait_for_ppd", fail_wait)
    record_path = tmp_path / "registration-check.json"
    with pytest.raises(TimeoutError, match="did not load"):
        smoke.register_queue("Zink_CI_Capture", 8632, None, record_path)
    assert events == [tuple(configure)]
    assert json.loads(record_path.read_text()) == {
        "queue": "Zink_CI_Capture",
        "ready": False,
        "error": "CUPS did not load the PPD",
    }


def test_validator_requires_ready_registration_check(tmp_path):
    with pytest.raises(ValueError, match="Registration check"):
        smoke.validate(
            tmp_path,
            "Zink_CI_Capture",
            None,
            8632,
            tmp_path / "output",
            registration_check={"ready": False},
        )
    assert not (tmp_path / "output").exists()


def test_service_argument_escaping_preserves_literal_paths():
    assert installer.unit_quote('/a %n/$HOME/"x"') == '"/a %%n/$$HOME/\\"x\\""'
    with pytest.raises(ValueError, match="control"):
        installer.unit_quote("/tmp/path\nExecStart=bad")


def test_on_demand_queue_leaves_boot_listening_to_systemd(tmp_path):
    _, _, service, _ = installer.plan(
        tmp_path / "binary", tmp_path / "python", tmp_path, "fill", 8765, on_demand=True
    )
    assert '"--on-demand" "60"' in service
    assert "[Install]" not in service
    unit = installer.socket_unit(8765)
    assert "ListenStream=127.0.0.1:8765" in unit
    assert "Accept=no" in unit and "WantedBy=sockets.target" in unit


@pytest.mark.parametrize("layout,port", [("live", 8632), ("fill", 0), ("fill", 65536)])
def test_invalid_plan_rejected(tmp_path, layout, port):
    with pytest.raises(ValueError):
        installer.plan(tmp_path / "binary", tmp_path / "python", tmp_path, layout, port)
    assert not list(tmp_path.iterdir())


def test_existing_capture_data_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(installer.sys, "platform", "linux")
    data = tmp_path / "preserve-edges-capture"
    data.mkdir()
    marker = data / "config.json"
    marker.write_text("keep existing data")
    monkeypatch.setattr(
        installer.subprocess,
        "run",
        lambda *a, **kw: pytest.fail("No process should run"),
    )
    with pytest.raises(ValueError, match="already exists"):
        installer.install(
            tmp_path / "binary",
            tmp_path / "python",
            tmp_path,
            "preserve-edges",
            8632,
            tmp_path / "units",
        )
    assert marker.read_text() == "keep existing data"


@pytest.mark.parametrize(
    "extra", [{"mode": "live"}, {"mode": "capture", "address": "00:11:22:33:44:55"}]
)
def test_validator_refuses_hardware_even_with_optimized_python(tmp_path, extra):
    (tmp_path / "config.json").write_text(
        json.dumps({"data_dir": str(tmp_path), **extra})
    )
    result = subprocess.run(
        [
            sys.executable,
            "-O",
            str(
                Path(__file__).resolve().parents[1] / "native/validate_linux_capture.py"
            ),
            "--root",
            str(tmp_path),
            "--output",
            str(tmp_path / "output"),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Requires capture mode" in result.stderr
    assert not (tmp_path / "output").exists()


def test_validator_records_registration_check(tmp_path, monkeypatch):
    root = (tmp_path / "capture").resolve()
    root.mkdir()
    for folder in ("incoming", "jobs", "spool"):
        (root / folder).mkdir()
    (root / "config.json").write_text(
        json.dumps({"mode": "capture", "data_dir": str(root)})
    )
    queue = "Zink_CI_Capture"
    port = 8632
    check = {
        "check": "lpstat -l -p reports a PPD interface",
        "interface": "/etc/cups/ppd/Zink_CI_Capture.ppd",
        "ready": True,
        "attempts": 2,
        "elapsed_seconds": 0.25,
        "timeout_seconds": 30.0,
    }
    state = {"jobs": [], "cups": iter([9, 9, 8])}
    original_read_bytes = Path.read_bytes
    cmdline = Path("/proc") / str(os.getpid()) / "cmdline"

    def fake_read_bytes(path):
        if path == cmdline:
            return (
                b"\0".join(
                    [
                        b"zink-ipp",
                        b"python",
                        os.fsencode(root / "config.json"),
                        b"incoming",
                        b"spool",
                        b"bridge.log",
                        str(port).encode(),
                    ]
                )
                + b"\0"
            )
        return original_read_bytes(path)

    def fake_command(*args):
        if args == ("lpstat", "-v", queue):
            return f"device for {queue}: {validator.capture_uri(port)}"
        if args == ("lpstat", "-W", "not-completed", "-o", queue):
            return ""
        if args == ("lpstat", "-W", "all", "-l", "-o", queue):
            return ""
        if args[0] == "lp":
            title = args[args.index("-t") + 1]
            number = len(state["jobs"]) + 1
            job_state = 8 if number == 3 else 9
            state["jobs"].append({"number": number, "title": title, "state": job_state})
            if number <= 2:
                job = root / "jobs" / f"capture-{number}"
                job.mkdir()
                (job / "result.json").write_text(
                    json.dumps({"state": "captured", "bluetooth_opened": False})
                )
            if number == 1:
                (root / "incoming" / "first.rgb").write_bytes(b"raw")
            return f"request id is {queue}-{number} (1 file(s))\n"
        raise AssertionError(f"Unexpected command: {args}")

    def fake_exchange(port_arg, version, *, attrs=None, resource=None):
        if port_arg == 631:
            return 0, {"job-state": [next(state["cups"]).to_bytes(4, "big")]}
        current = state["jobs"][-1] if state["jobs"] else None
        if version == 10:
            return 0, {
                "job-state": [job["state"].to_bytes(4, "big") for job in state["jobs"]],
                "job-id": [job["number"].to_bytes(4, "big") for job in state["jobs"]],
            }
        if version == 9:
            assert current is not None
            return 0, {
                "job-name": [current["title"].encode()],
                "job-state": [current["state"].to_bytes(4, "big")],
            }
        raise AssertionError(version)

    monkeypatch.setattr(validator, "command", fake_command)
    monkeypatch.setattr(validator, "exchange", fake_exchange)
    monkeypatch.setattr(Path, "read_bytes", fake_read_bytes)
    output = root / "validation"
    smoke.validate(
        root,
        queue,
        None,
        port,
        output,
        bridge_pid=os.getpid(),
        registration_check=check,
    )
    report = json.loads((output / "validation.json").read_text())
    assert report["registration_check"] == check
    assert report["cups_job_states_in_submission_order"] == [9, 9, 8]
