"""Measurements from the D status reply."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import CyberPowerConfigEntry
from .coordinator import CyberPowerCoordinator
from .entity import CyberPowerEntity
from .protocol import Status


@dataclass(frozen=True, kw_only=True)
class CyberPowerSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Status], float | None]
    state_class: SensorStateClass = SensorStateClass.MEASUREMENT


SENSORS = (
    CyberPowerSensorDescription(
        key="input_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda s: s.input_voltage,
    ),
    CyberPowerSensorDescription(
        key="output_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda s: s.output_voltage,
    ),
    CyberPowerSensorDescription(
        key="input_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.input_frequency,
    ),
    CyberPowerSensorDescription(
        key="output_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.output_frequency,
    ),
    CyberPowerSensorDescription(
        key="load",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda s: s.load,
    ),
    CyberPowerSensorDescription(
        key="output_current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.output_current,
    ),
    CyberPowerSensorDescription(
        key="battery_level",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda s: s.battery_level,
    ),
    CyberPowerSensorDescription(
        key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_registry_enabled_default=False,
        value_fn=lambda s: s.battery_voltage,
    ),
    CyberPowerSensorDescription(
        key="runtime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda s: s.runtime,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CyberPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        CyberPowerSensor(coordinator, description) for description in SENSORS
    ]
    # Watts are derived from the load percentage and the rated power (P2), so
    # without a rating there is nothing to show.
    if coordinator.info.rated_watts:
        entities.append(CyberPowerOutputPower(coordinator, coordinator.info.rated_watts))
    async_add_entities(entities)


class CyberPowerSensor(CyberPowerEntity, SensorEntity):
    entity_description: CyberPowerSensorDescription

    def __init__(
        self, coordinator: CyberPowerCoordinator, description: CyberPowerSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value_fn(self.coordinator.data.status)


class CyberPowerOutputPower(CyberPowerEntity, SensorEntity):
    """Load (% of rated watts) turned into watts.

    Only as precise as the load reading, which is a whole percent: on a 1000 W
    unit every step is 10 W.
    """

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: CyberPowerCoordinator, rated_watts: int) -> None:
        super().__init__(coordinator, "output_power")
        self._rated_watts = rated_watts

    @property
    def native_value(self) -> float | None:
        load = self.coordinator.data.status.load
        return None if load is None else load * self._rated_watts / 100
