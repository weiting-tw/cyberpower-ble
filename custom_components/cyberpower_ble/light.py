"""The UPS's LED light bar, on models that have one (P9 feature bit 46)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import CyberPowerConfigEntry
from .coordinator import CyberPowerCoordinator
from .device import Light, LightCapabilities
from .entity import CyberPowerEntity
from .protocol import MODE_NAMES
from .util import ha_to_ups_brightness, ups_to_ha_brightness


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CyberPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if coordinator.light_caps is not None:
        async_add_entities([CyberPowerLight(coordinator, coordinator.light_caps)])


class CyberPowerLight(CyberPowerEntity, LightEntity):
    # HS only: colors go out as hue 0-360 and saturation 0-100, exactly what
    # the UPS stores. Modes without colors simply report no hs_color.
    _attr_supported_color_modes = {ColorMode.HS}
    _attr_color_mode = ColorMode.HS
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(
        self, coordinator: CyberPowerCoordinator, caps: LightCapabilities
    ) -> None:
        super().__init__(coordinator, "leds")
        self._caps = caps
        # Only the modes this zone reports as supported (L4) become effects.
        self._modes = {MODE_NAMES[m]: m for m in caps.zone.modes}
        self._attr_effect_list = list(self._modes)

    @property
    def _light(self) -> Light | None:
        return self.coordinator.data.light

    def _color_count(self, mode: int | None) -> int:
        info = self._caps.modes.get(mode) if mode is not None else None
        return info.color_count if info else 0

    @property
    def available(self) -> bool:
        return super().available and self._light is not None

    @property
    def is_on(self) -> bool | None:
        return self._light.on if self._light else None

    @property
    def brightness(self) -> int | None:
        level = self._light.state.brightness if self._light else None
        if level is None:
            return None
        return ups_to_ha_brightness(level, self._caps.zone.brightness_max)

    @property
    def effect(self) -> str | None:
        mode = self._light.state.mode if self._light else None
        return MODE_NAMES[mode] if mode in self._caps.zone.modes else None

    @property
    def hs_color(self) -> tuple[float, float] | None:
        if not self._light:
            return None
        state = self._light.state
        # Every LED gets the same color when set from here, so the first one
        # stands for all of them.
        if self._color_count(state.mode) and state.hues and state.saturations:
            return (float(state.hues[0]), float(state.saturations[0]))
        return None

    async def async_turn_on(self, **kwargs: Any) -> None:
        light = self._light
        current = light.state.mode if light else None
        mode = self._modes.get(kwargs.get(ATTR_EFFECT))
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        await self.coordinator.async_control_light(
            # M1 only when the LEDs are actually off: an extra M1:1 is a
            # wasted round trip on every brightness or color change.
            power=True if not (light and light.on) else None,
            mode=mode,
            brightness=(
                None
                if brightness is None
                else ha_to_ups_brightness(brightness, self._caps.zone.brightness_max)
            ),
            hue_saturation=kwargs.get(ATTR_HS_COLOR),
            # The color goes with the mode being switched to, not the old one;
            # a mode without colors ignores it.
            color_count=self._color_count(mode if mode is not None else current),
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        # M1:0 switches the LEDs off. It does not touch the UPS's output.
        await self.coordinator.async_control_light(power=False)
