"""Pentair Cloud with shared polling and explicit program confirmation."""
import asyncio
from datetime import timedelta
import logging
from time import monotonic

from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .pentaircloud import AuthExpired, PentairCloudHub, sign_in

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SWITCH, Platform.SENSOR, Platform.BINARY_SENSOR]


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, hub):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=60))
        self.hub = hub
        self.lock = asyncio.Lock()
        self.pending = {}
        self.result = {}
        self.last_start = {}
        self.followup = None
        entry.async_on_unload(self.cancel_followup)

    def cancel_followup(self):
        if self.followup:
            self.followup.cancel()
            self.followup = None

    def schedule_check(self):
        self.cancel_followup()
        self.followup = self.hass.loop.call_later(
            5, lambda: self.hass.async_create_task(self.async_request_refresh())
        )

    def command_attributes(self, key):
        """Describe the request separately from the last polled program."""
        attrs = {"command_status": self.result.get(key, "idle")}
        if pending := self.pending.get(key):
            number, start, _ = pending
            attrs.update(requested_program=number, requested_state="on" if start else "off")
        return attrs

    async def _async_update_data(self):
        async with self.lock:
            try:
                data = await self.hass.async_add_executor_job(self.hub.poll)
                if not data:
                    raise UpdateFailed
            except AuthExpired:
                raise ConfigEntryAuthFailed("Sign in to Pentair again") from None
            except Exception:
                raise UpdateFailed("Could not refresh pump status") from None
            for key, (number, target, deadline) in list(self.pending.items()):
                pump = data.get(key)
                program = pump.programs.get(number) if pump else None
                if pump and pump.online is True and program and program.running is target:
                    self.result[key] = "reported"
                elif monotonic() >= deadline:
                    self.result[key] = "unconfirmed"
                else:
                    self.schedule_check()
                    continue
                del self.pending[key]
            return data

    async def select_program(self, key, number, start):
        async with self.lock:
            pump = self.data.get(key)
            if not pump or number not in pump.programs:
                raise HomeAssistantError("Pump program is unavailable")
            if start:
                if not self.last_update_success or pump.online is not True:
                    raise HomeAssistantError("Refresh pump status before starting")
                if monotonic() - self.last_start.get(key, float("-inf")) < 30:
                    raise HomeAssistantError("Wait 30 seconds between program starts")
                self.last_start[key] = monotonic()
            # Stops remain possible during confirmation and the start cooldown.
            self.pending[key] = (number, start, monotonic() + 30)
            self.result[key] = "pending"
            self.async_update_listeners()
            try:
                await self.hass.async_add_executor_job(self.hub.command, key, number, start)
                self.pending[key] = (number, start, monotonic() + 30)
            except Exception as err:
                self.result[key] = "uncertain"
                self.async_update_listeners()
                if isinstance(err, AuthExpired):
                    self.config_entry.async_start_reauth(self.hass)
                raise HomeAssistantError(
                    "Command unconfirmed. Check Pentair before retrying."
                ) from None
            finally:
                self.schedule_check()


class PumpEntity(CoordinatorEntity):
    def __init__(self, coordinator, key, suffix, label):
        super().__init__(coordinator)
        self.key = key
        name = self.pump.nickname
        self._attr_name = f"Pentair {name} - {label}"
        self._attr_unique_id = f"pentair_{key}_{suffix}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"pentair_{key}")},
            "name": name, "model": "IntelliFlo3", "manufacturer": "Pentair",
        }

    @property
    def pump(self):
        return self.coordinator.data.get(self.key)

    @property
    def available(self):
        return super().available and self.pump is not None and self.pump.online is not False


async def async_setup_entry(hass, entry):
    data = entry.data
    if "password" in data:
        try:
            token = await hass.async_add_executor_job(sign_in, data["username"], data["password"])
        except AuthExpired:
            raise ConfigEntryAuthFailed("Sign in to Pentair again") from None
        except Exception:
            raise ConfigEntryNotReady("Pentair sign-in unavailable") from None
        data = {"username": data["username"], "refresh_token": token}
        hass.config_entries.async_update_entry(entry, data=data)
    hub = PentairCloudHub(data["username"], data["refresh_token"])
    coordinator = Coordinator(hass, entry, hub)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
