"""Set up DODENA phase6 for Home Assistant."""

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .client import Phase6Client
from .coordinator import Phase6ConfigEntry, Phase6Coordinator

PLATFORMS = [Platform.SENSOR]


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
