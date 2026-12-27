"""Diagnostics without the key."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from .coordinator import SportsOddsConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SportsOddsConfigEntry
) -> dict[str, Any]:
    """Return what the sensors were built from."""
    return {
        "data": async_redact_data(dict(entry.data), {CONF_API_KEY}),
        "options": dict(entry.options),
        "last_update_success": entry.runtime_data.last_update_success,
        "reading": asdict(entry.runtime_data.data),
    }
