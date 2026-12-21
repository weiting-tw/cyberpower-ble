"""Shared base for every entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import CyberPowerCoordinator


class CyberPowerEntity(CoordinatorEntity[CyberPowerCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CyberPowerCoordinator, key: str) -> None:
        super().__init__(coordinator)
        address = coordinator.ups.address
        info = coordinator.info
        self._attr_translation_key = key
        self._attr_unique_id = f"{address}_{key}"
        # The Bluetooth address is what the config entry is keyed on, so the
        # device is identified by that connection alone.
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, address)},
            manufacturer="CyberPower",
            model=info.model or None,
            name=coordinator.config_entry.title,
            sw_version=info.firmware or None,
            serial_number=info.serial or None,
        )
