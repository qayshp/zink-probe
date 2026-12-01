"""Reusable local Classic Bluetooth endpoint and verified Select identity."""

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .adapter_checks import device_id
from .linux import adapter_name, normalize_address
from .saved_plan import bounded_read


@dataclass(frozen=True)
class PrinterProfile:
    transport: str
    address: str
    device_id: str
    adapter: str | None = None


def canonical_device_id(value):
    if isinstance(value, str):
        try:
            value = device_id(value)
        except argparse.ArgumentTypeError:
            pass
        else:
            if value not in ("0" * 32, "f" * 32):
                return value
    raise ValueError("Expected a valid 16-byte Select protocol device ID")


def normalize_adapter(transport, adapter):
    if adapter is None:
        return None
    return adapter_name(adapter) if transport == "linux" else normalize_address(adapter)


def load_profile(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("Printer profile must be an existing local file")
    try:
        profile = json.loads(bounded_read(path, 4096))
        fields = {"schema", "transport", "address", "device_id"}
        if (
            not isinstance(profile, dict)
            or set(profile) not in (fields, fields | {"adapter"})
            or type(profile["schema"]) is not int
            or profile["schema"] != 1
            or profile["transport"] not in ("linux", "windows")
        ):
            raise ValueError
        transport = profile["transport"]
        return PrinterProfile(
            transport,
            normalize_address(profile["address"]),
            canonical_device_id(profile["device_id"]),
            normalize_adapter(transport, profile.get("adapter")),
        )
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "Invalid Select printer profile; use zink enroll to create one"
        ) from exc


def save_profile(path, profile):
    data = {
        "schema": 1,
        "transport": profile.transport,
        "address": profile.address,
        "device_id": profile.device_id,
    }
    if profile.adapter is not None:
        data["adapter"] = profile.adapter
    path = Path(path)
    if sys.platform == "win32":
        from .windows_profile_file import open_private_windows

        fd = open_private_windows(path)
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
