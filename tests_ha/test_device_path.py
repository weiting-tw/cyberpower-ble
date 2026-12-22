"""Real CyberPowerUps + coordinator; only establish_connection is faked.

The fake client answers each written command with a reply captured from a
GX150C2M, so device.py, protocol.py, the connect closure in __init__.py and
the coordinator all run for real. No Bluetooth is touched.
"""

from __future__ import annotations

import asyncio
import re
from unittest.mock import patch

from bleak.backends.device import BLEDevice

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.cyberpower_ble import protocol as p
from custom_components.cyberpower_ble.device import CyberPowerUps as RealUps

from test_smoke import (  # noqa: F401  (_env is the autouse fixture)
    ADDRESS, L4, L7_PULSE, P2, P4, P9, STATUS, _entry, _env, _service_info,
)


class FakeClient:
    def __init__(self, disconnected_cb, log):
        self.is_connected = True
        # Real clients expose the GATT table; device.py checks the write size.
        from types import SimpleNamespace
        self.services = SimpleNamespace(get_characteristic=lambda _u: SimpleNamespace(max_write_without_response_size=244))
        self._notify = None
        self._disconnected_cb = disconnected_cb
        self.log = log
        self.leds_on = True

    async def start_notify(self, uuid, cb):
        assert uuid == p.CMD_CHAR_UUID
        self._notify = cb

    def _reply(self, cmd: str) -> bytes:
        fixed = {"D": STATUS, "P2": P2, "P4": P4, "P9": P9, "L4:0": L4, "L7:0,0": L7_PULSE}
        if cmd in fixed:
            return fixed[cmd]
        if cmd.startswith("L5:0,"):
            return b"#I5J8\r"
        if cmd == "L1":
            return b"#1\r" if self.leds_on else b"#0\r"
        if cmd.startswith("M1:"):
            self.leds_on = cmd == "M1:1"
            return b"#0\r"
        if cmd.startswith(("M2:", "M3:")):
            return b"#0\r"
        raise AssertionError(f"unexpected command {cmd!r}")

    async def write_gatt_char(self, uuid, data, response=False):
        assert uuid == p.CMD_CHAR_UUID and response is False
        cmd = data.decode("ascii")
        assert cmd.endswith("\r")
        cmd = cmd[:-1]
        self.log.append(cmd)
        reply = self._reply(cmd)
        asyncio.get_running_loop().call_soon(self._notify, None, bytearray(reply))

    async def disconnect(self):
        self.log.append("<disconnect>")
        self.is_connected = False
        self._disconnected_cb(self)


async def test_real_device_path(hass: HomeAssistant):
    log: list[str] = []
    clients: list[FakeClient] = []
    connect_args: list[dict] = []
    adv_callbacks: list = []

    async def fake_establish(client_class, device, name, disconnected_callback=None,
                             ble_device_callback=None, **kw):
        connect_args.append(
            {"cls": client_class.__name__, "address": device.address, "name": name,
             "latest": ble_device_callback().address}
        )
        client = FakeClient(disconnected_callback, log)
        clients.append(client)
        return client

    def fake_register(hass_, cb, matcher, mode):
        adv_callbacks.append((cb, dict(matcher), mode))
        return lambda: None

    entry = _entry(hass)
    with (
        patch("custom_components.cyberpower_ble.CyberPowerUps", RealUps),
        patch("custom_components.cyberpower_ble.establish_connection", fake_establish),
        patch("homeassistant.components.bluetooth.async_register_callback", fake_register),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        assert connect_args == [{
            "cls": "BleakClientWithServiceCache", "address": ADDRESS,
            "name": "GX150C2M", "latest": ADDRESS,
        }]
        # One-time reads, then the first poll with the light.
        assert log[:3] == ["P4", "P2", "P9"]
        assert log[3] == "L4:0"
        assert log[4:14] == [f"L5:0,{m}" for m in range(1, 11)]
        assert log[14:] == ["D", "L1", "L7:0,0"]

        assert hass.states.get("sensor.gx150c2m_output_voltage").state == "116.7"
        assert hass.states.get("light.gx150c2m_leds").attributes["effect"] == "Pulse"
        assert hass.states.get("number.gx150c2m_effect_speed").attributes["max"] == 4

        cb, matcher, mode = adv_callbacks[0]
        assert matcher == {"address": ADDRESS, "connectable": True}
        assert str(mode).lower().endswith("passive")
        cb(_service_info(), None)  # newer BLEDevice from an advertisement

        # Light write: previews then one save, then an immediate re-read.
        log.clear()
        await hass.services.async_call(
            "light", "turn_on",
            {"entity_id": "light.gx150c2m_leds", "effect": "Solid", "brightness": 128,
             "hs_color": (120, 50)},
            blocking=True,
        )
        assert log[0] == "M2:0,0G9Z" + str(p.checksum("M2:0,0G9Z"))
        assert log[1] == "M2:0,0L40Z" + str(p.checksum("M2:0,0L40Z"))
        assert re.fullmatch(r"M2:0,0A120(,120){7}B50(,50){7}C100(,100){7}Z\d+", log[2])
        assert log[3] == "M3:1"
        assert log[4:] == ["D", "L1", "L7:0,0"]

        # Turning the light off sends only M1:0 (the LEDs), then re-reads.
        log.clear()
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": "light.gx150c2m_leds"}, blocking=True
        )
        assert log == ["M1:0", "D", "L1", "L7:0,0"]
        assert hass.states.get("light.gx150c2m_leds").state == "off"

        # Link drops: the next poll reconnects through establish_connection.
        await clients[-1].disconnect()
        log.clear()
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
        assert len(connect_args) == 2
        assert log[0] == "D"
        assert entry.runtime_data.last_update_success

        log.clear()
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert log == ["<disconnect>"]
        assert not clients[-1].is_connected


async def test_real_device_failed_setup_releases_the_link(hass: HomeAssistant):
    log: list[str] = []
    clients: list[FakeClient] = []

    async def fake_establish(client_class, device, name, disconnected_callback=None,
                             ble_device_callback=None, **kw):
        client = FakeClient(disconnected_callback, log)
        original = client._reply

        def no_status(cmd):  # status never parses: first refresh fails
            return b"#0\r" if cmd == "D" else original(cmd)

        client._reply = no_status
        clients.append(client)
        return client

    entry = _entry(hass)
    with (
        patch("custom_components.cyberpower_ble.CyberPowerUps", RealUps),
        patch("custom_components.cyberpower_ble.establish_connection", fake_establish),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert log[-1] == "<disconnect>"
    assert not clients[-1].is_connected
