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


class PentairCloudSensor(PumpEntity, SensorEntity):
    def __init__(self, coordinator, key, description):
        super().__init__(coordinator, key, description.key, description.name)
        self.entity_description = description

    @property
    def native_value(self):
        if self.available:
            return self.entity_description.value_fn(self.pump)
        return None
