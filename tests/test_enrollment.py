"""Exercise pairing inventory and enrollment without a Bluetooth radio."""

import asyncio
import json
import stat
import subprocess
import sys

import pytest
from test_linux_stream import ADDRESS, LOCAL, objects

from zink_probe import unified_cli as cli
from zink_probe.jobs import enrollment, linux
from zink_probe.jobs.backends import SimulatedStream
from zink_probe.jobs.printer_profile import PrinterProfile, load_profile, save_profile
from zink_probe.jobs.windows_native import paired_devices

DEVICE_ID = "ab" * 16


def invoke(capsys, *args):
    code = cli.main(list(map(str, args)))
    return code, json.loads(capsys.readouterr().out)


def forbidden(*args, **kwargs):
    raise AssertionError("Unexpected printer connection")


def test_cached_bluez_listing_is_candidate_only(monkeypatch, capsys):
    cached = objects()
    device = next(
        item["org.bluez.Device1"]
        for item in cached.values()
        if "org.bluez.Device1" in item
    )
    device.update(Name="Sprocket Select", Alias="My photo printer")
    cached["/org/bluez/hci1"] = {"org.bluez.Adapter1": {"Powered": True}}
    cached["same_select_other_radio"] = {
        "org.bluez.Device1": device | {"Adapter": "/org/bluez/hci1"}
    }
    cached["other_device"] = {
        "org.bluez.Device1": device
        | {"Address": LOCAL, "Alias": "Phone", "Name": "Phone"}
    }
    cached["not_paired"] = {
        "org.bluez.Device1": device | {"Address": LOCAL, "Paired": False}
    }
    cached["random"] = {
        "org.bluez.Device1": device | {"Address": LOCAL, "AddressType": "random"}
    }
    cached["blocked"] = {
        "org.bluez.Device1": device | {"Address": LOCAL, "Blocked": True}
    }

    async def inventory():
        return cached

    monkeypatch.setattr(linux, "managed_objects", inventory)
    monkeypatch.setattr(cli, "resolve_transport", lambda _: "linux")
    monkeypatch.setattr(enrollment, "stream_factory", forbidden)
    code, output = invoke(capsys, "enroll", "--list")
    assert code == 0 and output["read_only"]
    assert output["candidates"] == [
        {"name": "My photo printer", "address": ADDRESS, "adapter": radio}
        for radio in ("hci0", "hci1")
    ]
    code, output = invoke(capsys, "enroll", "--list", "--adapter", "hci1")
    assert code == 0 and [r["adapter"] for r in output["candidates"]] == ["hci1"]
    code, output = invoke(capsys, "enroll", "--list", "--adapter", "hci2")
    assert code == 1 and "powered Linux Bluetooth adapter" in output["error"]


@pytest.mark.parametrize("empty", [False, True])
def test_windows_search_uses_authenticated_cache_and_closes_handles(empty):
    calls = []

    class Api:
        def first(self, params, radio):
            radio._obj.value = 42
            return 71

        def next(self, finder, radio):
            return False

        def radio_info(self, radio, info):
            info._obj.address = int(LOCAL.replace(":", ""), 16)
            return 0

        def first_device(self, search, device):
            search = search._obj
            assert search.size == 40 and search.radio == 42
            assert search.authenticated == 1
            assert not (
                search.remembered
                or search.unknown
                or search.connected
                or search.inquiry
                or search.timeout_multiplier
            )
            if empty:
                return None
            device._obj.authenticated = 1
            device._obj.address = int(ADDRESS.replace(":", ""), 16)
            device._obj.name[:15] = tuple(map(ord, "Sprocket Select"))
            return 19

        def next_device(self, finder, device):
            if finder == 19 and "next-device" not in calls:
                calls.append("next-device")
                # Ignore an unauthenticated device even if the OS returns it.
                return True
            return False

        def close_device_find(self, finder):
            calls.append(finder)

        def close_radio(self, radio):
            calls.append(radio.value)

        def close_find(self, finder):
            calls.append(finder)

        def last_error(self):
            return 259

    expected = (
        []
        if empty
        else [{"name": "Sprocket Select", "address": ADDRESS, "adapter": LOCAL}]
    )
    assert paired_devices(_api=Api()) == expected
    assert calls == ([42, 71] if empty else ["next-device", 19, 42, 71])


class EnrollmentStream(SimulatedStream):
    def __init__(self, fault):
        super().__init__()
        self.device_id = DEVICE_ID
        self.enrollment_fault = fault
        if fault == "wrong_model":
            self.model = 0
        if fault == "invalid_id":
            self.device_id = "0" * 32

    def _respond(self, request):
        if request == b"\x04\x0b" and self.enrollment_fault != "wrong_address":
            return b"\x05\x0b" + bytes.fromhex(ADDRESS.replace(":", ""))[::-1]
        if request == b"\x04\x06" and self.enrollment_fault == "invalid_frame":
            return b"\x05\x06" + bytes.fromhex(DEVICE_ID) + b"\x00"
        return super()._respond(request)

    async def open(self):
        if self.enrollment_fault == "timeout":
            await asyncio.sleep(1)
        if self.enrollment_fault == "unpaired":
            raise ConnectionError("Printer is not paired; use Bluetooth settings")
        await super().open()


@pytest.mark.parametrize(
    "fault,diagnostic",
    [
        (None, None),
        ("wrong_model", "Select identity not confirmed"),
        ("wrong_address", "does not match"),
        ("invalid_id", "valid 16-byte"),
        ("invalid_frame", "Invalid or unavailable Select device_id"),
        ("timeout", "timed out"),
        ("unpaired", "not paired"),
    ],
)
@pytest.mark.parametrize("transport,adapter", [("linux", "hci0"), ("windows", LOCAL)])
def test_enrollment_is_bounded_read_only_and_redacts_identity(
    tmp_path, monkeypatch, capsys, fault, diagnostic, transport, adapter
):
    stream = EnrollmentStream(fault)
    deadline = 0.05 if fault == "timeout" else 2

    def factory(selected_transport, selected_adapter):
        assert (selected_transport, selected_adapter) == (transport, adapter)

        def connect(address, *, timeout):
            assert address == ADDRESS and timeout == deadline
            return stream

        return connect

    monkeypatch.setattr(enrollment, "stream_factory", factory)
    monkeypatch.setattr(cli, "resolve_transport", lambda _: transport)
    path = tmp_path / "private.json"
    code, output = invoke(
        capsys,
        "enroll",
        "--address",
        ADDRESS,
        "--output",
        path,
        "--adapter",
        adapter,
        "--timeout",
        deadline,
    )
    assert stream.closed and not stream.mutations
    assert DEVICE_ID not in json.dumps(output) and ADDRESS not in json.dumps(output)
    assert "log" not in output
    if fault is None:
        assert code == 0 and output["identity_verified"] and output["read_only"]
        assert load_profile(path) == PrinterProfile(
            transport, ADDRESS, DEVICE_ID, adapter
        )
        assert stream.requests == [
            b"\x0a\x02",
            b"\x24\x00\x10",
            b"\x04\x09",
            b"\x04\x0b",
            b"\x04\x06",
        ]
    else:
        assert code == 1 and not path.exists() and diagnostic in output["error"]
        assert b"\x04\x06" not in stream.requests or fault in (
            "invalid_id",
            "invalid_frame",
        )


def test_profile_is_private_and_never_overwrites(tmp_path):
    path = tmp_path / "device.json"
    profile = PrinterProfile("windows", ADDRESS, DEVICE_ID, LOCAL)
    save_profile(path, profile)
    original = path.read_bytes()
    assert load_profile(path) == profile
    assert json.loads(original) == {
        "schema": 1,
        "transport": "windows",
        "address": ADDRESS,
        "adapter": LOCAL,
        "device_id": DEVICE_ID,
    }
    if sys.platform == "win32":
        reply = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "$acl = Get-Acl -LiteralPath 'device.json'; "
                "$acl.AreAccessRulesProtected; "
                "$acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]) "
                "| ForEach-Object { $_.IdentityReference.Value }",
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )
        assert set(reply.stdout.strip().lower().splitlines()) == {
            "true",
            "s-1-3-4",
            "s-1-5-18",
        }
    else:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        save_profile(path, PrinterProfile("linux", ADDRESS, "12" * 16))
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "key,value",
    [
        ("schema", True),
        ("schema", 2),
        ("device_id", 0),
        ("device_id", "f" * 32),
        ("transport", "simulated"),
        ("adapter", "hci0"),
        ("extra", "unexpected"),
    ],
)
def test_profile_rejects_invalid_metadata(tmp_path, key, value):
    path = tmp_path / "device.json"
    contents = {
        "schema": 1,
        "transport": "windows",
        "address": ADDRESS,
        "device_id": DEVICE_ID,
    }
    path.write_text(json.dumps(contents | {key: value}), encoding="utf-8")
    with pytest.raises(ValueError, match="use zink enroll"):
        load_profile(path)
