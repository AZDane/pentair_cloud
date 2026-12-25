"""Preserve program IDs. Only a poll may report a program as running."""
from homeassistant.components.switch import SwitchEntity

from . import PumpEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities(
        PentairCloudSwitch(coordinator, key, number, program.name)
        for key, pump in coordinator.data.items()
        for number, program in pump.programs.items()
    )


class PentairCloudSwitch(PumpEntity, SwitchEntity):
    def __init__(self, coordinator, key, number, name):
        super().__init__(coordinator, key, number, f"P{number} / {name}")
        self.number = number

    @property
    def available(self):
        return super().available and self.number in self.pump.programs

    @property
    def is_on(self):
        # A request changes command metadata, never the observed switch state.
        if not self.available:
            return None
        return self.pump.programs[self.number].running

    @property
    def extra_state_attributes(self):
        return self.coordinator.command_attributes(self.key)

    async def async_turn_on(self, **kwargs):
        await self.coordinator.select_program(self.key, self.number, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.select_program(self.key, self.number, False)
