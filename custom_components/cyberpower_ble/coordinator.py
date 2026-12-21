"""Polling, and the one place that turns UPS errors into Home Assistant errors."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from bleak_retry_connector import BLEAK_RETRY_EXCEPTIONS

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, LIGHT_EVERY, UPDATE_INTERVAL
from .device import CommandRejected, CyberPowerUps, Light, LightCapabilities
from .protocol import DeviceInfo, ProtocolError, Status, UnsafeCommandError

if TYPE_CHECKING:
    from . import CyberPowerConfigEntry

_LOGGER = logging.getLogger(__name__)

# What a failed exchange with the UPS can raise: bleak-retry-connector's list
# of what a dropping link throws (BleakError, TimeoutError, and the
# AttributeError/EOFError/BrokenPipeError bleak raises mid-disconnect), plus a
# reply that is not what the command expects.
UPS_ERRORS = (*BLEAK_RETRY_EXCEPTIONS, ProtocolError, CommandRejected, UnsafeCommandError)


@dataclass(frozen=True)
class UpsData:
    status: Status
    light: Light | None  # None when the UPS has no LEDs


class CyberPowerCoordinator(DataUpdateCoordinator[UpsData]):
    """Reads the UPS every few seconds and carries every light write."""

    info: DeviceInfo
    light_caps: LightCapabilities | None

    def __init__(
        self, hass: HomeAssistant, entry: CyberPowerConfigEntry, ups: CyberPowerUps
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
            # Status and Light are frozen dataclasses, so an unchanged reading
            # compares equal and skips writing every entity's state again.
            always_update=False,
        )
        self.ups = ups
        self._polls_until_light = 0  # read the light on the first poll
        # A light change is a sequence (M1, several M2 previews, M3), and a
        # poll is one too (D, L1, L7). device.py only serializes single
        # commands, so without this two writes could interleave (one's M3:0
        # discard throwing away the other's previews), and a poll overlapping a
        # write could read L1 before the write's M1 and then reset the light
        # countdown, so the refresh after the write would skip the light.
        self._lock = asyncio.Lock()

    async def _async_setup(self) -> None:
        """Read what never changes once, during the first refresh."""
        try:
            self.info, has_leds = await self.ups.read_device_info()
            self.light_caps = (
                await self.ups.read_light_capabilities() if has_leds else None
            )
        except UPS_ERRORS as err:
            raise UpdateFailed(f"Could not read the UPS's details: {err}") from err

    async def _async_update_data(self) -> UpsData:
        async with self._lock:
            try:
                status = await self.ups.read_status()
                light = self.data.light if self.data else None
                if self.light_caps is not None:
                    if self._polls_until_light <= 0:
                        light = await self.ups.read_light()
                        self._polls_until_light = LIGHT_EVERY
                    self._polls_until_light -= 1
            except UPS_ERRORS as err:
                raise UpdateFailed(f"Could not read the UPS: {err}") from err
        return UpsData(status=status, light=light)

    async def async_control_light(
        self, *, power: bool | None = None, **settings: Any
    ) -> None:
        """Switch the LEDs and/or change their setting, then re-read the light.

        ``settings`` are the keyword arguments of CyberPowerUps.set_light.
        Uses async_refresh rather than async_request_refresh: the latter's
        debounce is longer than the poll interval, so the entity would show the
        old state until the next poll anyway. The lock is released before the
        refresh, which takes it again inside _async_update_data.
        """
        async with self._lock:
            try:
                if power is not None:
                    await self.ups.set_power(power)
                await self.ups.set_light(**settings)
            except UPS_ERRORS as err:
                raise HomeAssistantError(f"The UPS did not take the change: {err}") from err
            finally:
                self._polls_until_light = 0
        await self.async_refresh()
