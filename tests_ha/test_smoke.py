"""Smoke test: run the integration in a test Home Assistant with a fake UPS.

Nothing here touches Bluetooth. CyberPowerUps is replaced by FakeUps, which
answers with the real protocol parsers fed replies in a GX150C2M's format
(made-up readings).
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from bleak.backends.device import BLEDevice

from homeassistant import config_entries
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.cyberpower_ble import protocol as p
from custom_components.cyberpower_ble.const import DOMAIN
from custom_components.cyberpower_ble.device import Light, LightCapabilities

ADDRESS = "AA:BB:CC:DD:EE:FF"
STATUS = bytes.fromhex(
    "23493132302e304f3132302e304c3132423130305632372e304636302e304836302e"
    "30523630433051312e304a3830453830538084c088805700000d"
)
L7_PULSE = b"#A200,0,0,0,0,0,0,0B100,100,100,100,100,100,100,0C100,0,0,0,0,0,0,0G10H0I1K0L80Z111\r"
L4 = bytes.fromhex("2341333630423130314331303147ff2cf84c38310d")
P9 = bytes.fromhex("23d9d3d08080820d")
P2 = b"#1500,1000,120,57,63,12.5\r"
P4 = b"#GX150C2M,CR02602A4T14,TEST00000000,CyberPower Systems Inc.,,\r"


class FakeUps:
    instances: list[FakeUps] = []

    def __init__(self, device, connector=None, on_disconnect=None):
        self.address = device.address
        self.calls: list = []
        self.light_on = True
        self.fail_status = False
        FakeUps.instances.append(self)

    def set_ble_device(self, device):
        self.calls.append("set_ble_device")

    async def read_status(self):
        if self.fail_status:
            raise TimeoutError
        return p.parse_status(STATUS)

    async def read_device_info(self):
        return p.parse_device_info(P4, P2), p.supports_leds(P9)

    async def read_light_capabilities(self):
        zone = p.parse_zone_info(L4)
        # Mode 3 (Disco) pretends to have no colors and no speed.
        modes = {
            m: p.ModeInfo(False, 0, 0) if m == 3 else p.ModeInfo(False, 5, 8)
            for m in zone.modes
        }
        return LightCapabilities(zone=zone, modes=modes)

    async def read_light(self):
        self.calls.append("read_light")
        return Light(on=self.light_on, state=p.parse_light(L7_PULSE))

    async def set_power(self, on):
        self.calls.append(("power", on))
        self.light_on = on

    async def set_light(self, **kw):
        self.calls.append(("light", kw))

    async def disconnect(self):
        self.calls.append("disconnect")


@pytest.fixture(autouse=True)
def _env(hass: HomeAssistant, enable_custom_integrations):
    FakeUps.instances.clear()
    # Pretend the bluetooth stack is up; its functions are patched below.
    hass.config.components.update({"bluetooth", "bluetooth_adapters"})
    ble = BLEDevice(ADDRESS, "GX150C2M", None)
    with (
        patch("custom_components.cyberpower_ble.CyberPowerUps", FakeUps),
        patch(
            "homeassistant.components.bluetooth.async_ble_device_from_address",
            return_value=ble,
        ),
        patch(
            "homeassistant.components.bluetooth.async_register_callback",
            return_value=lambda: None,
        ),
    ):
        yield


def _entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title="GX150C2M", data={CONF_ADDRESS: ADDRESS}
    )
    entry.add_to_hass(hass)
    return entry


def _service_info(address=ADDRESS, mfr=True):
    return BluetoothServiceInfoBleak(
        name="GX150C2M",
        address=address,
        rssi=-60,
        manufacturer_data={p.MANUFACTURER_ID: b"\x01"} if mfr else {76: b"\x02"},
        service_data={},
        service_uuids=[],
        source="local",
        device=BLEDevice(address, "GX150C2M", None),
        advertisement=None,
        connectable=True,
        time=0,
        tx_power=None,
    )


async def test_setup_entities_and_unload(hass: HomeAssistant):
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    def state(eid):
        s = hass.states.get(eid)
        assert s is not None, eid
        return s

    assert state("sensor.gx150c2m_input_voltage").state == "120.0"
    assert state("sensor.gx150c2m_input_voltage").attributes["unit_of_measurement"] == "V"
    assert state("sensor.gx150c2m_load").state == "12"
    assert state("sensor.gx150c2m_output_power").state == "120.0"
    assert state("sensor.gx150c2m_battery_level").state == "100"
    assert state("sensor.gx150c2m_runtime").state == "60"
    assert state("binary_sensor.gx150c2m_utility_power").state == "on"
    assert state("binary_sensor.gx150c2m_output").state == "on"
    assert state("binary_sensor.gx150c2m_battery_low").state == "off"
    assert state("binary_sensor.gx150c2m_overload").state == "off"
    assert state("binary_sensor.gx150c2m_charging").state == "off"

    reg = er.async_get(hass)
    for eid in (
        "sensor.gx150c2m_input_frequency",
        "sensor.gx150c2m_output_frequency",
        "sensor.gx150c2m_output_current",
        "sensor.gx150c2m_battery_voltage",
    ):
        assert reg.async_get(eid).disabled_by is er.RegistryEntryDisabler.INTEGRATION, eid
        assert hass.states.get(eid) is None

    light = state("light.gx150c2m_leds")
    assert light.state == "on"
    assert light.attributes["effect"] == "Pulse"
    assert light.attributes["brightness"] == 255
    assert tuple(light.attributes["hs_color"]) == (200.0, 100.0)
    assert len(light.attributes["effect_list"]) == 10

    speed = state("number.gx150c2m_effect_speed")
    assert speed.state == "1"
    assert speed.attributes["max"] == 4

    [device] = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.connections == {(dr.CONNECTION_BLUETOOTH, ADDRESS)}
    assert (device.manufacturer, device.model, device.sw_version, device.serial_number) == (
        "CyberPower", "GX150C2M", "CR02602A4T14", "TEST00000000"
    )

    ups = FakeUps.instances[-1]
    ups.calls.clear()
    await hass.services.async_call(
        "light", "turn_on",
        {"entity_id": "light.gx150c2m_leds", "effect": "Solid", "brightness": 128,
         "hs_color": (120, 50)},
        blocking=True,
    )
    # Already on: no M1. One set_light with the target mode's color count.
    assert ups.calls[0] == ("light", {
        "mode": 9, "brightness": 40, "hue_saturation": (120.0, 50.0), "color_count": 8,
    })
    assert "read_light" in ups.calls  # re-read right after the write

    ups.calls.clear()
    await hass.services.async_call(
        "light", "turn_on",
        {"entity_id": "light.gx150c2m_leds", "effect": "Disco", "hs_color": (10, 10)},
        blocking=True,
    )
    assert ups.calls[0] == ("light", {
        "mode": 3, "brightness": None, "hue_saturation": (10.0, 10.0), "color_count": 0,
    })

    ups.calls.clear()
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": "light.gx150c2m_leds"}, blocking=True
    )
    assert ups.calls[0] == ("power", False)
    assert ups.calls[1][0] == "light"  # set_light with no settings: a no-op in device.py
    assert hass.states.get("light.gx150c2m_leds").state == "off"

    ups.calls.clear()
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.gx150c2m_leds", "brightness": 1},
        blocking=True,
    )
    assert ups.calls[0] == ("power", True)
    assert ups.calls[1] == ("light", {
        "mode": None, "brightness": 1, "hue_saturation": None, "color_count": 8,
    })

    ups.calls.clear()
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.gx150c2m_effect_speed", "value": 3}, blocking=True,
    )
    assert ups.calls[0] == ("light", {"speed": 3})

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert "disconnect" in ups.calls
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_failed_first_refresh_disconnects_and_retries(hass: HomeAssistant):
    entry = _entry(hass)
    orig = FakeUps.__init__

    def failing(self, *a, **kw):
        orig(self, *a, **kw)
        self.fail_status = True

    with patch.object(FakeUps, "__init__", failing):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "disconnect" in FakeUps.instances[-1].calls
    await hass.config_entries.async_unload(entry.entry_id)


async def test_no_ble_device_is_not_ready(hass: HomeAssistant):
    entry = _entry(hass)
    with patch(
        "homeassistant.components.bluetooth.async_ble_device_from_address",
        return_value=None,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    await hass.config_entries.async_unload(entry.entry_id)


async def test_user_flow_lists_only_cyberpower(hass: HomeAssistant):
    other = "11:22:33:44:55:66"
    with patch(
        "custom_components.cyberpower_ble.config_flow.async_discovered_service_info",
        return_value=[_service_info(), _service_info(other, mfr=False)],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        options = result["data_schema"].schema[CONF_ADDRESS].container
        assert list(options) == [ADDRESS]
        with patch("custom_components.cyberpower_ble.async_setup_entry", return_value=True):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {CONF_ADDRESS: ADDRESS}
            )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "GX150C2M"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    assert result["result"].unique_id == ADDRESS

    # Discovered again later: already configured.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=_service_info()
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_with_nothing_found(hass: HomeAssistant):
    with patch(
        "custom_components.cyberpower_ble.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_bluetooth_discovery_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=_service_info()
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "bluetooth_confirm"
    with patch("custom_components.cyberpower_ble.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "GX150C2M"
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
