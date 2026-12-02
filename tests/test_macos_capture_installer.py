import plistlib
import socket
import subprocess
from dataclasses import replace

import pytest

from native import install_macos_capture as installer


@pytest.fixture
def capture(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return installer.Capture(
        tmp_path / "native runtime/zink-ipp",
        tmp_path / "private env/bin/python",
        tmp_path / "private data",
        tmp_path / "LaunchAgents",
        "preserve-edges",
        port,
        501,
    )


@pytest.fixture
def system(monkeypatch, capture):
    state = {"loaded": False, "uri": None, "fail": False, "pending": ""}
    monkeypatch.setattr(installer, "wait_for_listener", lambda target: None)

    def command(*args, check=True):
        result = subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == installer.LAUNCHCTL:
            if args[1] == "print" and args[2] == capture.service:
                result.returncode = 0 if state["loaded"] else 1
                result.stdout = f"path = {capture.plist}\npid = 123\n"
            elif args[1] == "bootstrap":
                state["loaded"] = True
            elif args[1] == "bootout":
                state["loaded"] = False
        elif args == tuple(capture.registration):
            state["uri"] = capture.uri
            if state["fail"]:
                raise subprocess.CalledProcessError(1, args, stderr="injected failure")
        elif args[0] == "/usr/sbin/lpadmin" and "-x" in args:
            state["uri"] = None
        elif args[0] == "/usr/bin/lpstat":
            if "-v" in args and state["uri"]:
                result.stdout = f"device for {capture.queue}: {state['uri']}\n"
            elif "-W" in args:
                result.stdout = state["pending"]
        elif args[1] == "--version":
            result.stdout = "zink-ipp test\n"
        return result

    monkeypatch.setattr(installer, "command", command)
    return state


def test_installs_then_removes_only_owned_capture(capture, system):
    installer.install(capture)
    assert system["loaded"]
    assert system["uri"] == capture.uri
    assert capture.config == {
        "schema": 1,
        "mode": "capture",
        "data_dir": str(capture.root),
        "preparation_mode": "preserve-edges",
    }
    plist = plistlib.loads(capture.plist.read_bytes())
    assert plist["ProgramArguments"][1] == str(capture.python)
    assert plist["Umask"] == 0o077
    assert "printer-is-shared=false" in capture.registration
    assert "-d" not in capture.registration
    receipt = capture.root / "jobs" / "existing-result"
    receipt.write_text("private")
    with pytest.raises(ValueError, match="already exists"):
        installer.install(capture)
    system["uri"] = "ipp://example.test/ipp/print"
    with pytest.raises(ValueError, match="different endpoint"):
        installer.remove(capture)
    system["uri"] = capture.uri
    system["pending"] = "active"
    with pytest.raises(ValueError, match="active capture"):
        installer.remove(capture)
    system["pending"] = ""
    installer.remove(capture)
    assert not capture.plist.exists()
    assert not system["loaded"] and system["uri"] is None
    assert receipt.read_text() == "private"


def test_registration_failure_rolls_back_but_preserves_diagnostics(capture, system):
    system["fail"] = True
    with pytest.raises(ValueError, match="injected failure.*rolled back"):
        installer.install(capture)
    assert not capture.plist.exists()
    assert not system["loaded"] and system["uri"] is None
    assert (capture.root / "config.json").is_file()


def test_on_demand_is_socket_activated_and_rejects_old_binary(capture, system):
    demand = replace(capture, on_demand=True)
    assert demand.agent["ProgramArguments"][-2:] == ["--on-demand", "60"]
    assert demand.agent["Sockets"]["IPP"]["SockNodeName"] == "127.0.0.1"
    assert demand.agent["Sockets"]["IPP"]["SockServiceName"] == str(demand.port)
    assert "RunAtLoad" not in demand.agent and "KeepAlive" not in demand.agent
    with pytest.raises(ValueError, match="newer build"):
        installer.install(demand)
    assert not demand.root.exists() and not demand.plist.exists()


def test_does_not_remove_queue_appearing_during_launch(monkeypatch, capture, system):
    def queue_appeared(target):
        system["uri"] = target.uri

    monkeypatch.setattr(installer, "wait_for_listener", queue_appeared)
    with pytest.raises(ValueError, match="queue appeared"):
        installer.install(capture)
    assert system["uri"] == capture.uri
    assert not capture.plist.exists()
    assert not system["loaded"]


def test_remove_matches_launchctl_canonical_plist(monkeypatch, capture, system):
    installer.install(capture)
    alias = capture.agents.with_name("LinkedAgents")
    try:
        alias.symlink_to(capture.agents, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Cannot create a test directory link: {error}")
    original = installer.service_status
    monkeypatch.setattr(installer, "service_status", lambda target: original(capture))
    installer.remove(replace(capture, agents=alias))
    assert not capture.plist.exists()
    assert not system["loaded"] and system["uri"] is None
