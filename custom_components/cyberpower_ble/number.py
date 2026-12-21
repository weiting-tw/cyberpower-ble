"""Animation speed of the current light effect."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import CyberPowerConfigEntry
from .coordinator import CyberPowerCoordinator
from .device import LightCapabilities
from .entity import CyberPowerEntity
from .protocol import ModeInfo


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CyberPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if coordinator.light_caps is not None:
        async_add_entities([CyberPowerSpeed(coordinator, coordinator.light_caps)])


class CyberPowerSpeed(CyberPowerEntity, NumberEntity):
    """Speed levels 0..speed_levels-1, which differ per mode (L5)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, coordinator: CyberPowerCoordinator, caps: LightCapabilities
    ) -> None:
        super().__init__(coordinator, "speed")
        self._caps = caps

    @property
    def _mode_info(self) -> ModeInfo | None:
        light = self.coordinator.data.light
        if light is None or light.state.mode is None:
            return None
        return self._caps.modes.get(light.state.mode)

    @property
    def available(self) -> bool:
        # A mode that reports no speed levels has nothing to set, and its
        # range would be 0..-1; unavailable says that more honestly.
        info = self._mode_info
        return super().available and info is not None and info.speed_levels > 0

    @property
    def native_max_value(self) -> float:
        info = self._mode_info
        return max(0, info.speed_levels - 1) if info else 0

    @property
    def native_value(self) -> float | None:
        light = self.coordinator.data.light
        return light.state.speed if light else None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_control_light(speed=int(value))
