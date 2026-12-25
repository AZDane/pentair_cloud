"""Platform for binary sensor integration."""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.helpers.entity import EntityCategory
from . import PumpEntity
from .pentaircloud import Pump

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PentairBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describes a Pentair binary sensor and how to read its state."""

    value_fn: Callable[[Pump], bool | None]


BINARY_SENSOR_TYPES: tuple[PentairBinarySensorEntityDescription, ...] = (
    PentairBinarySensorEntityDescription(
        key="alarm",
        name="Alarm",
        device_class=BinarySensorDeviceClass.PROBLEM,
        # s20 (alarm_code) is the authoritative fault bitfield: 0 = no fault.
        # The numeric code is also exposed separately as the "Alarm code" sensor.
        value_fn=lambda device: (
            device.alarm_code != 0 if device.alarm_code is not None else None
        ),
    ),
    PentairBinarySensorEntityDescription(
        key="online",
        name="Connectivity",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.online,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities(
        PentairCloudBinarySensor(coordinator, key, description)
        for key in coordinator.data
        for description in BINARY_SENSOR_TYPES
    )
    async_add_entities(CommandPendingSensor(coordinator, key) for key in coordinator.data)


class CommandPendingSensor(PumpEntity, BinarySensorEntity):
    """Waiting for a poll to confirm the most recent request for this pump."""

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "command_pending", "Command pending")

    @property
    def is_on(self):
        return self.key in self.coordinator.pending

    @property
    def extra_state_attributes(self):
        return self.coordinator.command_attributes(self.key)


class PentairCloudBinarySensor(PumpEntity, BinarySensorEntity):
    def __init__(self, coordinator, key, description):
        super().__init__(coordinator, key, description.key, description.name)
        self.entity_description = description

    @property
    def is_on(self):
        if self.available:
            return self.entity_description.value_fn(self.pump)
        return None

    @property
    def available(self):
        if self.entity_description.key == "online":
            return self.coordinator.last_update_success and self.pump is not None
        return super().available

    @property
    def extra_state_attributes(self):
        if self.available and self.entity_description.key == "alarm":
            return {"alarm_code": self.pump.alarm_code}
        return None
