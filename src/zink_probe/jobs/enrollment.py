"""Select enrollment over an already-paired Windows or Linux Classic link."""

import asyncio
import re

from ..probe import negotiate, require_select
from ..protocol import ATTRIBUTES, ProtocolError, check_response, decode_fields
from .backends import stream_factory
from .diagnostics import ReadOnlySession
from .printer_profile import PrinterProfile, canonical_device_id


async def paired_selects(transport, adapter, timeout):
    async with asyncio.timeout(timeout):
        if transport == "linux":
            from .linux import managed_objects, paired_devices

            devices = paired_devices(await managed_objects(), adapter)
        else:
            from .windows import _cached_call
            from .windows_native import paired_devices

            devices = await _cached_call(lambda: paired_devices(adapter))

    def select_name(name):
        return re.search(r"sprocket[\s_-]*select|\bhpispsle\b", name, re.IGNORECASE)

    candidates = {
        (device["address"], device["adapter"]): {
            key: device[key] for key in ("name", "address", "adapter")
        }
        for device in devices
        if select_name(device["name"]) or select_name(device.get("reported_name", ""))
    }
    return [candidates[key] for key in sorted(candidates)]


async def _identity_field(session, tag, size):
    name, _ = ATTRIBUTES[tag]
    request = bytes((4, tag))
    try:
        reply = await session.exchange(request)
        check_response(request, reply)
        if len(reply) != size + 2 or reply[1] != tag:
            raise ProtocolError
        return decode_fields(reply, identity=True)[name]
    except ProtocolError:
        # Protocol errors can contain a raw identity frame. Keep it out of stdout.
        raise ProtocolError(f"Invalid or unavailable Select {name} reply") from None


async def enroll_printer(transport, address, adapter, timeout):
    factory = stream_factory(transport, adapter)
    stream = factory(address, timeout=min(15, timeout))
    session = ReadOnlySession(stream, timeout=min(15, timeout))
    try:
        async with asyncio.timeout(timeout):
            await stream.open()  # Native stream rechecks the exact OS pairing.
            try:
                setup = await negotiate(session, "rfcomm")
            except ProtocolError:
                raise ProtocolError("Select session negotiation failed") from None
            if setup.get("connection_setup") != "accepted":
                raise ProtocolError("Select session negotiation rejected")
            require_select({"super_model": await _identity_field(session, 9, 2)})
            if await _identity_field(session, 11, 6) != address:
                raise ProtocolError(
                    "Printer-reported Bluetooth address does not match the selected pairing"
                )
            identity = canonical_device_id(await _identity_field(session, 6, 16))
    finally:
        await session.close()
    if stream.close_error:
        raise ConnectionError("The Bluetooth session did not close cleanly")
    return PrinterProfile(transport, address, identity, adapter)
