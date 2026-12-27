"""Pick a team's next game and read its prices. No Home Assistant code in here."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import Any


@dataclass(frozen=True)
class Line:
    """One number with the best price for it."""

    value: float
    price: int
    source: str
    prices: dict[str, int]


@dataclass(frozen=True)
class Game:
    """The next game of one team."""

    id: str
    start: datetime
    home: str
    away: str
    team: str

    @property
    def at_home(self) -> bool:
        """Say whether the team plays at home."""
        return self.team == self.home

    @property
    def opponent(self) -> str:
        """Return the other team."""
        return self.away if self.at_home else self.home


@dataclass(frozen=True)
class TeamOdds:
    """What the sensors of one team show."""

    game: Game | None = None
    moneyline: Line | None = None
    spread: Line | None = None
    total: Line | None = None
    under: Line | None = None
    win_chance: float | None = None
    win_sources: int = 0
    read_at: datetime | None = field(default=None)


def matching_teams(wanted: str, names: Iterable[str]) -> list[str]:
    """Return the listed team with this name, or else every team whose name contains the words."""
    want = wanted.strip().casefold()
    listed = sorted(set(names))
    if exact := [name for name in listed if name.casefold() == want]:
        return exact
    return [name for name in listed if want and f" {want} " in f" {name.casefold()} "]


def next_game(
    team: str, games: Iterable[dict[str, Any]], now: datetime, keep: timedelta
) -> Game | None:
    """Return the first game of a team that is still ahead or started a short time ago."""
    found: list[Game] = []
    for row in games:
        home, away = str(row.get("home_team") or ""), str(row.get("away_team") or "")
        if not (home and away and row.get("id") and row.get("commence_time")):
            continue
        name = next((side for side in (home, away) if side.casefold() == team.casefold()), None)
        if name is None:
            continue
        try:
            start = datetime.fromisoformat(str(row["commence_time"]))
        except ValueError:
            continue
        if start.tzinfo is not None and start > now - keep:
            found.append(Game(str(row["id"]), start, home, away, name))
    return min(found, key=lambda game: game.start, default=None)


def implied(price: int) -> float:
    """Turn an American price into its raw chance."""
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)


def _markets(board: dict[str, Any], key: str) -> Iterable[tuple[str, dict[str, dict[str, Any]]]]:
    for book in board.get("bookmakers") or []:
        for market in book.get("markets") or []:
            if market.get("key") != key:
                continue
            sides = {
                str(side.get("name")): side
                for side in market.get("outcomes") or []
                if isinstance(side.get("price"), int | float) and abs(side["price"]) >= 100
            }
            if sides:
                yield str(book.get("title") or book.get("key")), sides


def _line(board: dict[str, Any], key: str, side: str, value: float | None = None) -> Line | None:
    """Return the number most sources use for one side, and the best price at that number."""
    rows = [
        (float(sides[side].get("point") or 0), int(sides[side]["price"]), source)
        for source, sides in _markets(board, key)
        if side in sides and (key == "h2h" or sides[side].get("point") is not None)
    ]
    if value is None and rows:
        count = Counter(point for point, _, _ in rows)
        value = max(count, key=lambda point: (count[point], -abs(point)))
    at_value = [(price, source) for point, price, source in rows if point == value]
    if not at_value or value is None:
        return None
    price, source = max(at_value, key=lambda row: row[0])
    return Line(value, price, source, {name: cost for cost, name in at_value})


def read_board(game: Game, board: dict[str, Any], read_at: datetime) -> TeamOdds:
    """Read all prices of one game from the side of one team."""
    chances = []
    for _, sides in _markets(board, "h2h"):
        if game.home in sides and game.away in sides:
            raw = {name: implied(int(side["price"])) for name, side in sides.items()}
            chances.append(raw[game.team] / sum(raw.values()))
    total = _line(board, "totals", "Over")
    return TeamOdds(
        game=game,
        moneyline=_line(board, "h2h", game.team),
        spread=_line(board, "spreads", game.team),
        total=total,
        under=_line(board, "totals", "Under", total.value) if total else None,
        win_chance=round(median(chances) * 100, 1) if chances else None,
        win_sources=len(chances),
        read_at=read_at,
    )
