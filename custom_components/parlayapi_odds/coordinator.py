"""Read games and prices for one league."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError, KeyRejected, ParlayApi
from .const import (
    CALM_AGE,
    CALM_BEFORE_START,
    CONF_INTERVAL,
    CONF_SPORT,
    CONF_TEAMS,
    DEFAULT_INTERVAL,
    DOMAIN,
    RETRY,
    SHOW_AFTER_START,
)
from .odds import Game, TeamOdds, next_game, read_board

_LOGGER = logging.getLogger(__name__)
SLACK = timedelta(minutes=2)


def price_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the file that keeps the last prices, so that a restart costs no credits."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}")


type SportsOddsConfigEntry = ConfigEntry[SportsOddsCoordinator]


@dataclass(frozen=True)
class LeagueData:
    """One reading of a league."""

    teams: dict[str, TeamOdds]
    credits_left: int | None


class SportsOddsCoordinator(DataUpdateCoordinator[LeagueData]):
    """Read the free game list every time, and prices only when they are worth a credit."""

    config_entry: SportsOddsConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SportsOddsConfigEntry, api: ParlayApi) -> None:
        """Set the interval from the options."""
        self.interval = timedelta(minutes=int(entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL)))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_SPORT]}",
            update_interval=self.interval,
        )
        self.api = api
        self.sport: str = entry.data[CONF_SPORT]
        self.teams: list[str] = list(entry.options.get(CONF_TEAMS, []))
        self._boards: dict[str, tuple[dict[str, Any], datetime]] = {}
        self._asked: datetime | None = None
        self._asked_for: frozenset[str] = frozenset()
        self._failed = 0
        self._store = price_store(hass, entry.entry_id)

    async def _async_setup(self) -> None:
        kept = await self._store.async_load()
        try:
            if kept:
                boards = {
                    str(key): (dict(board), datetime.fromisoformat(read_at))
                    for key, (board, read_at) in kept["boards"].items()
                }
                self._asked_for = frozenset(kept["asked_for"])
                self._asked = datetime.fromisoformat(kept["asked"])
                self._boards = boards
        except AttributeError, KeyError, TypeError, ValueError:
            _LOGGER.warning("The kept prices of %s could not be read and are ignored", self.sport)

    async def _save(self) -> None:
        if self._asked is None:
            return
        await self._store.async_save(
            {
                "asked": self._asked.isoformat(),
                "asked_for": sorted(self._asked_for),
                "boards": {
                    key: [board, when.isoformat()] for key, (board, when) in self._boards.items()
                },
            }
        )

    def _allowed_age(self, start: datetime, now: datetime) -> timedelta:
        """Return how old prices may get before they are read again."""
        return self.interval if start - now <= CALM_BEFORE_START else max(self.interval, CALM_AGE)

    def _prices_due(self, ahead: list[Game], now: datetime) -> bool:
        if not ahead:
            return False
        if (
            self._failed
            or self._asked is None
            or not {game.id for game in ahead} <= self._asked_for
        ):
            return True
        age = self._allowed_age(min(game.start for game in ahead), now)
        return now - self._asked >= age - SLACK

    async def _read_prices(self, ahead: list[Game], now: datetime) -> None:
        """Read the prices. Without them the free game list still works."""
        ids = frozenset(game.id for game in ahead)
        try:
            boards = {str(board.get("id")): board for board in await self.api.prices(self.sport)}
        except KeyRejected:
            raise
        except ApiError as err:
            self._failed += 1
            if self._failed == 1:
                _LOGGER.warning("Prices of %s could not be read: %s", self.sport, err)
            return
        self._failed = 0
        for key in ids:
            # A game without prices in a good answer has none now. An old price is not kept.
            self._boards.pop(key, None)
            if key in boards:
                self._boards[key] = (boards[key], now)
        self._asked, self._asked_for = now, ids
        await self._save()

    async def _async_update_data(self) -> LeagueData:
        now = dt_util.utcnow()
        try:
            listed = await self.api.games(self.sport)
            shown = {team: next_game(team, listed, now, SHOW_AFTER_START) for team in self.teams}
            # Prices are read for games ahead only: a started game keeps the last ones before
            # its start. The game after it is read already, for two games on one day.
            coming = [next_game(team, listed, now, timedelta(0)) for team in self.teams]
            ahead = [game for game in coming if game]
            if self._prices_due(ahead, now):
                await self._read_prices(ahead, now)
            left = await self._credits_left()
        except KeyRejected as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:
            raise UpdateFailed(str(err)) from err
        self.update_interval = min(self.interval, RETRY) if self._failed == 1 else self.interval
        needed = {game.id for game in (*shown.values(), *ahead) if game}
        self._boards = {key: row for key, row in self._boards.items() if key in needed}
        return LeagueData({team: self._read(game, now) for team, game in shown.items()}, left)

    async def _credits_left(self) -> int | None:
        try:
            return await self.api.credits()
        except KeyRejected:
            raise
        except ApiError:
            return None

    def _read(self, game: Game | None, now: datetime) -> TeamOdds:
        if game is None or game.id not in self._boards:
            return TeamOdds(game=game)
        board, read_at = self._boards[game.id]
        until = min(now, game.start)
        if until - read_at >= 2 * self._allowed_age(game.start, until) - SLACK:
            # Two readings were missed. An old price is not shown as a current one.
            return TeamOdds(game=game)
        return read_board(game, board, read_at)
