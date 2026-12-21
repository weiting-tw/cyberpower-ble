"""device.py connection behaviour against a fake BLE client (needs bleak)."""

import asyncio
import sys

import pytest

pytest.importorskip("bleak")

from conftest import COMPONENT  # noqa: E402

sys.path.insert(0, str(COMPONENT))
import device as dv  # noqa: E402
from bleak.exc import BleakError  # noqa: E402

p = dv.p


class FakeChar:
    max_write_without_response_size = 244


class FakeServices:
    def get_characteristic(self, uuid):
        return FakeChar()


class FakeClient:
    def __init__(self, replies=None, notify_error=None):
        self.is_connected = True
        self.services = FakeServices()
        self.replies = dict(replies or {})
        self.notify_error = notify_error
        self.written = []
        self.callback = None

    async def start_notify(self, uuid, callback):
        if self.notify_error:
            raise self.notify_error
        self.callback = callback

    async def write_gatt_char(self, uuid, data, response):
        self.written.append(data)
        reply = self.replies.get(data.rstrip(b"\r").decode())
        if reply is not None:
            asyncio.get_running_loop().call_soon(self.callback, None, bytearray(reply))

    async def disconnect(self):
        self.is_connected = False


def make(clients):
    made = []

    async def connector(device, disconnected):
        client = clients.pop(0)
        client.disconnected = disconnected
        made.append(client)
        return client

    class Device:
        address = "AA:BB"

    return dv.CyberPowerUps(Device(), connector=connector), made


def test_failed_notify_does_not_leave_the_link_open():
    ups, made = make([FakeClient(notify_error=BleakError("characteristic not found"))])
    with pytest.raises(BleakError):
        asyncio.run(ups.send("D"))
    assert made[0].is_connected is False


def test_timeout_drops_the_link_so_a_late_reply_cannot_answer_the_next_command():
    async def run():
        first = FakeClient()  # never answers
        second = FakeClient({"L1": b"#1"})
        ups, made = make([first, second])
        with pytest.raises(TimeoutError):
            await ups.send("D", timeout=0.05)
        assert first.is_connected is False
        assert await ups.send("L1") == b"#1"
        assert made == [first, second]

    asyncio.run(run())


def test_no_reconnect_after_disconnect():
    async def run():
        ups, made = make([FakeClient({"L1": b"#1"}), FakeClient()])
        await ups.send("L1")
        await ups.disconnect()
        with pytest.raises(BleakError):
            await ups.send("L1")
        assert len(made) == 1

    asyncio.run(run())


def test_stale_disconnect_callback_keeps_the_current_link():
    async def run():
        old, current = FakeClient({"L1": b"#1"}), FakeClient({"L1": b"#1"})
        ups, made = make([old, current])
        await ups.send("L1")
        old.is_connected = False  # link dropped; next send reconnects
        await ups.send("L1")
        old.disconnected(old)  # late callback from the old client
        await ups.send("L1")
        assert made == [old, current]

    asyncio.run(run())


def test_rejected_preview_is_discarded():
    async def run():
        client = FakeClient({"M2:0,0G9Z31": b"#0", "M2:0,0L40Z79": b"#-3", "M3:0": b"#0"})
        ups, _ = make([client])
        with pytest.raises(dv.CommandRejected):
            await ups.set_light(mode=9, brightness=40)
        assert client.written[-1] == b"M3:0\r"
        assert b"M3:1\r" not in client.written

    asyncio.run(run())


def _send_long_command(write_size):
    async def run():
        client = FakeClient()
        FakeChar.max_write_without_response_size = write_size
        try:
            ups, _ = make([client])
            with pytest.raises((p.ProtocolError, TimeoutError)):
                await ups.send(p.light_preview(p.color_params(0, 0, 8)), timeout=0.05)
            return client.written
        finally:
            FakeChar.max_write_without_response_size = 244

    return asyncio.run(run())


def test_command_longer_than_a_known_write_size_is_not_written():
    assert _send_long_command(40) == []


def test_unknown_write_size_does_not_block_the_command():
    # 20 is bleak's placeholder before the MTU is known (and on old BlueZ).
    assert len(_send_long_command(20)) == 1



class DroppingClient(FakeClient):
    """Answers the mode preview, then the link drops on the next write."""

    async def write_gatt_char(self, uuid, data, response):
        if data.startswith(b"M2:0,0L"):
            self.is_connected = False
            raise BleakError("disconnected")
        await super().write_gatt_char(uuid, data, response)


def test_lost_link_during_preview_does_not_reconnect_to_discard():
    async def run():
        client = DroppingClient({"M2:0,0G9Z31": b"#0"})
        ups, made = make([client, FakeClient()])
        with pytest.raises(BleakError):
            await ups.set_light(mode=9, brightness=40)
        assert made == [client]
        assert b"M3:0\r" not in client.written

    asyncio.run(run())
