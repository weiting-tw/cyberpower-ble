"""Flags from the S field of the D status reply."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import CyberPowerConfigEntry
from .coordinator import CyberPowerCoordinator
from .entity import CyberPowerEntity
from .protocol import Status


@dataclass(frozen=True, kw_only=True)
class CyberPowerBinarySensorDescription(BinarySensorEntityDescription):
    is_on_fn: Callable[[Status], bool | None]


def _mains_present(status: Status) -> bool | None:
    # The on-battery bit's position comes from the PowerPanel app's event
    # table. It has not yet been seen set during a real outage, so this sensor
    # is unconfirmed until one happens.
    on_battery = status.on_battery
    return None if on_battery is None else not on_battery


BINARY_SENSORS = (
    CyberPowerBinarySensorDescription(
        key="utility_power",
        device_class=BinarySensorDeviceClass.POWER,
        is_on_fn=_mains_present,
    ),
    CyberPowerBinarySensorDescription(
        key="battery_low",
        device_class=BinarySensorDeviceClass.BATTERY,
        is_on_fn=lambda s: s.battery_low,
    ),
    CyberPowerBinarySensorDescription(
        key="overload",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda s: s.overloaded,
    ),
    CyberPowerBinarySensorDescription(
        key="output",
        device_class=BinarySensorDeviceClass.POWER,
        is_on_fn=lambda s: s.output_on,
    ),
    CyberPowerBinarySensorDescription(
        key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        is_on_fn=lambda s: s.charging,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CyberPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities(
        CyberPowerBinarySensor(entry.runtime_data, description)
        for description in BINARY_SENSORS
    )


class CyberPowerBinarySensor(CyberPowerEntity, BinarySensorEntity):
    entity_description: CyberPowerBinarySensorDescription

    def __init__(
        self,
        coordinator: CyberPowerCoordinator,
        description: CyberPowerBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.is_on_fn(self.coordinator.data.status)
