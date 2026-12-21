"""CyberPower UPS over Bluetooth LE: status sensors and the LED light bar."""

from __future__ import annotations

from collections.abc import Callable

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .coordinator import CyberPowerCoordinator
from .device import CyberPowerUps

# All four are always forwarded so that unloading is symmetric; the light and
# number platforms simply add nothing when the UPS has no LEDs.
PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SENSOR,
]

CyberPowerConfigEntry = ConfigEntry[CyberPowerCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: CyberPowerConfigEntry) -> bool:
    address: str = entry.data[CONF_ADDRESS]
    ble_device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        raise ConfigEntryNotReady(
            f"No Bluetooth adapter or proxy in range of {address} can connect to it"
        )

    async def connect(
        device: BLEDevice, disconnected: Callable[[BleakClient], None]
    ) -> BleakClient:
        # bleak-retry-connector retries through whichever adapter or ESPHome
        # proxy currently hears the UPS best; ble_device_callback lets a retry
        # switch to a newer route instead of hammering a stale one.
        return await establish_connection(
            BleakClientWithServiceCache,
            device,
            entry.title,
            disconnected_callback=disconnected,
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                hass, address, connectable=True
            )
            or device,
        )

    # No on_disconnect handler: the next poll reconnects by itself, and
    # unloading also fires the disconnect callback, where a reconnect would be
    # wrong.
    ups = CyberPowerUps(ble_device, connector=connect)
    # Registered before the first refresh on purpose: Home Assistant runs the
    # on-unload callbacks when setup fails too. The UPS takes one connection at
    # a time, so a connection left open by a failed attempt would make every
    # retry fail.
    entry.async_on_unload(ups.disconnect)

    coordinator = CyberPowerCoordinator(hass, entry, ups)
    await coordinator.async_config_entry_first_refresh()

    @callback
    def _advertised(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        ups.set_ble_device(service_info.device)

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _advertised,
            bluetooth.BluetoothCallbackMatcher(address=address, connectable=True),
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )

    async def _stop(event: Event) -> None:
        await ups.disconnect()

    # Config entries are not unloaded at shutdown, so close the link here too
    # (Home Assistant's own led_ble does the same) rather than leave the UPS's
    # only connection slot to whatever the adapter does on exit.
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop))

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CyberPowerConfigEntry) -> bool:
    # The disconnect itself is the on-unload callback registered above.
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
