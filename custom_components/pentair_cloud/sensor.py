"""Platform for sensor integration."""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfPower,
    UnitOfPressure,
    UnitOfVolumeFlowRate,
)
from homeassistant.helpers.entity import EntityCategory
from . import PumpEntity
from .pentaircloud import Pump

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PentairSensorEntityDescription(SensorEntityDescription):
    """Describes a Pentair sensor and how to read its value from a device."""

    value_fn: Callable[[Pump], float | int | None]


SENSOR_TYPES: tuple[PentairSensorEntityDescription, ...] = (
    PentairSensorEntityDescription(
        key="power",
        name="Power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.power_watts,
    ),
    PentairSensorEntityDescription(
        key="speed",
        name="Speed",
        icon="mdi:speedometer",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.motor_speed_pct,
    ),
    PentairSensorEntityDescription(
        key="flow",
        name="Flow",
        icon="mdi:water-pump",
        native_unit_of_measurement=UnitOfVolumeFlowRate.GALLONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.flow_gpm,
    ),
    PentairSensorEntityDescription(
        key="pressure",
        name="Pressure",
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.PSI,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.pressure_psi,
    ),
    PentairSensorEntityDescription(
        key="alarm_code",
        name="Alarm code",
        icon="mdi:alert-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.alarm_code,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities(
        PentairCloudSensor(coordinator, key, description)
        for key in coordinator.data
        for description in SENSOR_TYPES
    )
    async_add_entities(
        sensor(coordinator, key)
        for key in coordinator.data
        for sensor in (ActiveProgramSensor, RequestedProgramSensor)
    )


def _program_label(pump: Pump, number: int) -> str:
    """Keep the slot identifiable even if the program disappears during a write."""
    program = pump.programs.get(number)
    if program and program.name != str(number):
        return f"P{number} - {program.name}"
    return f"P{number}"


class ActiveProgramSensor(PumpEntity, SensorEntity):
    """One pump-wide observation so automations need not combine switch updates."""

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "active_program", "Active program")

    @property
    def _active_number(self):
        if not self.available:
            return None
        return next((n for n, p in self.pump.programs.items() if p.running), None)

    @property
    def native_value(self):
        if not self.available or not self.pump.programs:
            return None
        if (number := self._active_number) is not None:
            return _program_label(self.pump, number)
        if any(p.running is None for p in self.pump.programs.values()):
            return None
        return "No active program"

    @property
    def extra_state_attributes(self):
        return {
            **self.coordinator.command_attributes(self.key),
            "program_number": self._active_number,
        }


class RequestedProgramSensor(PumpEntity, SensorEntity):
    """Target of an outstanding start or stop, independent of pump feedback."""

    def __init__(self, coordinator, key):
        super().__init__(coordinator, key, "requested_program", "Requested program")

    @property
    def native_value(self):
        if not self.available:
            return None
        if pending := self.coordinator.pending.get(self.key):
            return _program_label(self.pump, pending[0])
        return "No request"

    @property
    def extra_state_attributes(self):
        return self.coordinator.command_attributes(self.key)


class PentairCloudSensor(PumpEntity, SensorEntity):
    def __init__(self, coordinator, key, description):
        super().__init__(coordinator, key, description.key, description.name)
        self.entity_description = description

    @property
    def native_value(self):
        if self.available:
            return self.entity_description.value_fn(self.pump)
        return None
