"""Configure and reauthenticate a phase6 parent account."""

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlowWithReload
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import AuthenticationError, Phase6Client, Phase6Error
from .const import CONF_BOOK_LIMITS, CONFIG_ENTRY_MINOR_VERSION, DOMAIN, book_option_key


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
    MINOR_VERSION = CONFIG_ENTRY_MINOR_VERSION

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Expose daily limits per vocabulary collection."""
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
    """Choose one collection and set or clear its daily maximum."""

    def __init__(self) -> None:
        self._selected_key = ""
        self._selected_label = ""

    async def async_step_init(self, user_input=None):
        """Offer the collections discovered in the latest family snapshot."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None or coordinator.data is None:
            return self.async_abort(reason="no_collections")
        collections: dict[str, tuple[str, list[str]]] = {}
        for learner in coordinator.data.learners.values():
            for key, snapshot in learner.books.items():
                _, names = collections.setdefault(
                    book_option_key(key), (snapshot.book.name, [])
                )
                names.append(learner.learner.name)
        labels = {
            key: f"{title} · {', '.join(names)}"
            for key, (title, names) in collections.items()
        }
        if not labels:
            return self.async_abort(reason="no_collections")
        if user_input is not None:
            key = user_input["collection"]
            if key not in labels:
                return self.async_abort(reason="collection_unavailable")
            self._selected_key = key
            self._selected_label = labels[key]
            return await self.async_step_daily_limit()
        options = [
            {"value": key, "label": labels[key]}
            for key in sorted(labels, key=lambda key: labels[key].casefold())
        ]
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required("collection"): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_daily_limit(self, user_input=None):
        """Save the maximum for the selected collection."""
        options = dict(self.config_entry.options)
        limits = dict(options.get(CONF_BOOK_LIMITS, {}))
        if user_input is not None:
            if "limit" in user_input:
                limits[self._selected_key] = user_input["limit"]
            else:
                limits.pop(self._selected_key, None)
            options[CONF_BOOK_LIMITS] = limits
            return self.async_create_entry(data=options)
        field = vol.Optional("limit")
        if self._selected_key in limits:
            field.description = {"suggested_value": limits[self._selected_key]}
        return self.async_show_form(
            step_id="daily_limit",
            description_placeholders={"collection": self._selected_label},
            data_schema=vol.Schema({field: vol.All(int, vol.Range(min=0))}),
        )
