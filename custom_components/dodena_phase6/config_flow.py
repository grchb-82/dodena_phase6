"""Configure and reauthenticate a phase6 parent account."""

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlowWithReload
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import AuthenticationError, Phase6Client, Phase6Error
from .const import CONF_WEEKLY_BUDGET, DOMAIN


def _credentials_schema(username: str | None = None) -> vol.Schema:
    key = (
        vol.Required(CONF_USERNAME, default=username)
        if username
        else vol.Required(CONF_USERNAME)
    )
    return vol.Schema(
        {
            key: TextSelector(),
            vol.Required(CONF_PASSWORD): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


class Phase6ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connect HA to a phase6 account."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Expose the optional family budget."""
        return Phase6OptionsFlow()

    async def async_step_user(self, user_input=None):
        """Create an entry after validating the account."""
        errors = {}
        if user_input is not None:
            try:
                account_id = await self._account_id(user_input)
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except Phase6Error:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(account_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="DODENA phase6", data=user_input)
        return self.async_show_form(
            step_id="user", data_schema=_credentials_schema(), errors=errors
        )

    async def async_step_reauth(self, entry_data):
        """Restart authentication for the existing account."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Validate replacement credentials for the same account."""
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            try:
                account_id = await self._account_id(user_input)
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except Phase6Error:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(account_id)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_credentials_schema(entry.data[CONF_USERNAME]),
            errors=errors,
        )

    async def _account_id(self, user_input: dict) -> str:
        session = async_create_clientsession(
            self.hass, auto_cleanup=False, connector_owner=False
        )
        try:
            client = Phase6Client(
                session, user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
            )
            return await client.account_id()
        finally:
            session.detach()


class Phase6OptionsFlow(OptionsFlowWithReload):
    """Set a family screen-time budget in whole minutes."""

    async def async_step_init(self, user_input=None):
        """An empty field exposes percentages without a minute budget."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        key = vol.Optional(CONF_WEEKLY_BUDGET)
        if CONF_WEEKLY_BUDGET in self.config_entry.options:
            key.description = {
                "suggested_value": self.config_entry.options[CONF_WEEKLY_BUDGET]
            }
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({key: vol.All(int, vol.Range(min=0))}),
        )
