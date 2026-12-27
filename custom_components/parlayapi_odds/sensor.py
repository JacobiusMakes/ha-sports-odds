"""Sensors for the next game of each team."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SPORT, DOMAIN, LEAGUES
from .coordinator import SportsOddsConfigEntry, SportsOddsCoordinator
from .odds import Line, TeamOdds

PARALLEL_UPDATES = 0


def _best(line: Line | None, odds: TeamOdds) -> dict[str, Any]:
    if line is None:
        return {}
    return {
        "best_price": line.price,
        "best_source": line.source,
        "prices": line.prices,
        "prices_from": odds.read_at,
    }


def _total(odds: TeamOdds) -> dict[str, Any]:
    if odds.total is None:
        return {}
    found = {
        "best_over_price": odds.total.price,
        "best_over_source": odds.total.source,
        "prices_from": odds.read_at,
    }
    if odds.under:
        found |= {"best_under_price": odds.under.price, "best_under_source": odds.under.source}
    return found


def _game(odds: TeamOdds) -> dict[str, Any]:
    if (game := odds.game) is None:
        return {}
    return {
        "opponent": game.opponent,
        "home_or_away": "home" if game.at_home else "away",
        "home_team": game.home,
        "away_team": game.away,
        "game_id": game.id,
    }


def _nothing(odds: TeamOdds) -> dict[str, Any]:
    return {}


@dataclass(frozen=True, kw_only=True)
class TeamSensorDescription(SensorEntityDescription):
    """How one sensor reads the odds of a team."""

    value: Callable[[TeamOdds], datetime | float | int | str | None]
    more: Callable[[TeamOdds], dict[str, Any]] = _nothing


TEAM_SENSORS: tuple[TeamSensorDescription, ...] = (
    TeamSensorDescription(
        key="next_game",
        translation_key="next_game",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda odds: odds.game.start if odds.game else None,
        more=_game,
    ),
    TeamSensorDescription(
        key="opponent",
        translation_key="opponent",
        value=lambda odds: odds.game.opponent if odds.game else None,
    ),
    TeamSensorDescription(
        key="spread",
        translation_key="spread",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value=lambda odds: odds.spread.value if odds.spread else None,
        more=lambda odds: _best(odds.spread, odds),
    ),
    TeamSensorDescription(
        key="total",
        translation_key="total",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value=lambda odds: odds.total.value if odds.total else None,
        more=_total,
    ),
    TeamSensorDescription(
        key="moneyline",
        translation_key="moneyline",
        value=lambda odds: odds.moneyline.price if odds.moneyline else None,
        more=lambda odds: _best(odds.moneyline, odds),
    ),
    TeamSensorDescription(
        key="win_chance",
        translation_key="win_chance",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda odds: odds.win_chance,
        more=lambda odds: (
            {"sources": odds.win_sources, "prices_from": odds.read_at} if odds.win_sources else {}
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SportsOddsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of every chosen team, and the credit balance."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        TeamSensor(coordinator, team, description)
        for team in coordinator.teams
        for description in TEAM_SENSORS
    ]
    async_add_entities([*entities, CreditsSensor(coordinator)])


class TeamSensor(CoordinatorEntity[SportsOddsCoordinator], SensorEntity):
    """One number about the next game of a team."""

    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"prices"})
    entity_description: TeamSensorDescription

    def __init__(
        self,
        coordinator: SportsOddsCoordinator,
        team: str,
        description: TeamSensorDescription,
    ) -> None:
        """Tie the sensor to a team device."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self.entity_description = description
        self._team = team
        self._attr_unique_id = f"{entry.entry_id}_{team}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{team}")},
            name=team,
            manufacturer="ParlayAPI",
            model=LEAGUES.get(entry.data[CONF_SPORT], entry.data[CONF_SPORT]),
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def _odds(self) -> TeamOdds:
        return self.coordinator.data.teams.get(self._team, TeamOdds())

    @property
    def native_value(self) -> datetime | float | int | str | None:
        """Return the number."""
        return self.entity_description.value(self._odds)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return prices, sources and the time they were read."""
        return self.entity_description.more(self._odds)


class CreditsSensor(CoordinatorEntity[SportsOddsCoordinator], SensorEntity):
    """The credits left on the ParlayAPI plan."""

    _attr_has_entity_name = True
    _attr_translation_key = "credits_left"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SportsOddsCoordinator) -> None:
        """Tie the sensor to the league device."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_credits_left"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"{entry.title} odds",
            manufacturer="ParlayAPI",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://parlay-api.com/dashboard",
        )

    @property
    def native_value(self) -> int | None:
        """Return the balance."""
        return self.coordinator.data.credits_left
