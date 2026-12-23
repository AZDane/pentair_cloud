"""Sign in once and store only the username and renewable credential."""
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from .const import DOMAIN
from .pentaircloud import AuthExpired, CloudError, sign_in


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_reauth(self, entry_data):
        return await self.async_step_user()

    async def async_step_user(self, user_input=None):
        reauth = self.source == config_entries.SOURCE_REAUTH
        entry = self._get_reauth_entry() if reauth else None
        errors = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            if entry and username != entry.data["username"]:
                return self.async_abort(reason="wrong_account")
            if not entry:
                self._async_abort_entries_match({CONF_USERNAME: username})
            try:
                refresh = await self.hass.async_add_executor_job(
                    sign_in, username, user_input[CONF_PASSWORD]
                )
            except AuthExpired:
                errors["base"] = "invalid_auth"
            except CloudError:
                errors["base"] = "cannot_connect"
            else:
                data = {"username": username, "refresh_token": refresh}
                if entry:
                    return self.async_update_reload_and_abort(entry, data=data)
                return self.async_create_entry(title="Pentair Cloud", data=data)
        schema = vol.Schema({
            vol.Required(CONF_USERNAME, default=entry.data["username"] if entry else ""): str,
            vol.Required(CONF_PASSWORD): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
