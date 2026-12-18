"""Set up DODENA phase6 for Home Assistant."""

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .client import Phase6Client
from .const import CONFIG_ENTRY_MINOR_VERSION, DOMAIN
from .coordinator import Phase6ConfigEntry, Phase6Coordinator

PLATFORMS = [Platform.SENSOR]


async def async_migrate_entry(hass: HomeAssistant, entry: Phase6ConfigEntry) -> bool:
    """Retire the minute allocation sensor created by version 0.1.0."""
    if entry.version != 1:
        return False
    if entry.minor_version < CONFIG_ENTRY_MINOR_VERSION:
        registry = entity_registry.async_get(hass)
        for entity in entity_registry.async_entries_for_config_entry(
            registry, entry.entry_id
        ):
            identity = entity.unique_id.split("/")
            if (
                entity.domain == "sensor"
                and entity.platform == DOMAIN
                and len(identity) == 3
                and identity[0] == entry.entry_id
                and identity[2] == "screen_minutes"
            ):
                registry.async_remove(entity.entity_id)
        options = dict(entry.options)
        options.pop("weekly_budget_minutes", None)
        hass.config_entries.async_update_entry(
            entry, minor_version=CONFIG_ENTRY_MINOR_VERSION, options=options
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Phase6ConfigEntry) -> bool:
    """Set up a persistent per-account HTTP session and the sensors."""
    session = async_create_clientsession(
        hass, auto_cleanup=False, connector_owner=False
    )
    client = Phase6Client(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    coordinator = Phase6Coordinator(hass, entry, session, client)
    try:
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        session.detach()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Phase6ConfigEntry) -> bool:
    """Unload sensors before closing the account connection."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    entry.runtime_data.session.detach()
    return True
