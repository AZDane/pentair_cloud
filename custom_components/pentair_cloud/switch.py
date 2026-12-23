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
        if not self.available or self.key in self.coordinator.pending:
            return None
        return self.pump.programs[self.number].running

    @property
    def extra_state_attributes(self):
        attrs = {"command_status": self.coordinator.result.get(self.key, "idle")}
        if pending := self.coordinator.pending.get(self.key):
            attrs.update(requested_program=pending[0], requested_state="on" if pending[1] else "off")
        return attrs

    async def async_turn_on(self, **kwargs):
        await self.coordinator.select_program(self.key, self.number, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.select_program(self.key, self.number, False)
