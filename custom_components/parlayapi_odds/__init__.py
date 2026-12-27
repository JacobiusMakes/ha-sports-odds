"""Sports odds of your teams, from ParlayAPI."""

from __future__ import annotations

from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ParlayApi
from .const import DOMAIN
from .coordinator import SportsOddsConfigEntry, SportsOddsCoordinator, price_store

PLATFORMS = [Platform.SENSOR]


def device_ids(entry: SportsOddsConfigEntry, teams: list[str]) -> set[tuple[str, str]]:
    """Return the identifiers of the league and of every team."""
    return {(DOMAIN, entry.entry_id), *((DOMAIN, f"{entry.entry_id}_{team}") for team in teams)}


async def async_setup_entry(hass: HomeAssistant, entry: SportsOddsConfigEntry) -> bool:
    """Set up one league."""
    api = ParlayApi(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    coordinator = SportsOddsCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    keep = device_ids(entry, coordinator.teams)
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if not device.identifiers & keep:
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SportsOddsConfigEntry) -> bool:
    """Unload one league."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SportsOddsConfigEntry) -> None:
    """Delete the kept prices together with the league."""
    await price_store(hass, entry.entry_id).async_remove()
