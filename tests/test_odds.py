"""Game choice and price logic."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.parlayapi_odds.odds import implied, matching_teams, next_game, read_board

NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)
KEEP = timedelta(hours=4)


def row(game_id, home, away, start):
    return {"id": game_id, "home_team": home, "away_team": away, "commence_time": start}


def book(name, **markets):
    return {
        "title": name,
        "markets": [
            {
                "key": key,
                "outcomes": [dict(zip(("name", "price", "point"), o, strict=False)) for o in sides],
            }
            for key, sides in markets.items()
        ],
    }


GAMES = [
    row("late", "Reds", "Blues", "2026-12-29T00:00:00Z"),
    row("live", "Blues", "Greens", "2026-12-27T09:00:00Z"),
    row("old", "Blues", "Reds", "2026-12-27T07:00:00Z"),
    row("bad", "Blues", "Reds", "soon"),
]


def test_next_game_is_the_running_one_then_the_first_ahead():
    assert next_game("Blues", GAMES, NOW, KEEP).id == "live"
    later = next_game("Blues", GAMES, NOW + timedelta(hours=2), KEEP)
    assert (later.id, later.opponent, later.at_home) == ("late", "Reds", False)
    assert next_game("Nobody", GAMES, NOW, KEEP) is None
    # Never another team that only shares a word.
    assert next_game("Blue", GAMES, NOW, KEEP) is None


@pytest.mark.parametrize(
    "typed,found",
    [
        ("new york jets", ["New York Jets"]),
        ("Jets", ["New York Jets"]),
        ("New York", ["New York Giants", "New York Jets"]),
        ("jet", []),
        ("", []),
        ("Texas", ["Texas"]),
    ],
)
def test_typed_names(typed, found):
    names = ["New York Jets", "New York Giants", "Texas Tech", "Texas"]
    assert matching_teams(typed, names) == found


def test_lines_compare_prices_only_at_the_same_number():
    game = next_game("Blues", GAMES, NOW + timedelta(hours=2), KEEP)
    board = {
        "bookmakers": [
            book(
                "A",
                h2h=[("Reds", -150), ("Blues", 130)],
                spreads=[("Reds", -110, -3), ("Blues", -110, 3)],
                totals=[("Over", -110, 44.5), ("Under", -110, 44.5)],
            ),
            book(
                "B",
                h2h=[("Reds", -160), ("Blues", 140)],
                spreads=[("Reds", -115, -3), ("Blues", -105, 3)],
                totals=[("Over", 100, 44.5), ("Under", -120, 44.5)],
            ),
            book(
                "C", h2h=[("Blues", 135)], spreads=[("Blues", 170, -1)], totals=[("Over", 150, 50)]
            ),
            book("D", h2h=[("Blues", 0), ("Reds", None)]),
        ]
    }
    odds = read_board(game, board, NOW)
    assert (odds.spread.value, odds.spread.price, odds.spread.source) == (3, -105, "B")
    assert odds.spread.prices == {"A": -110, "B": -105}
    assert (odds.moneyline.price, odds.moneyline.source) == (140, "B")
    assert (odds.total.value, odds.total.price, odds.under.price, odds.under.source) == (
        44.5,
        100,
        -110,
        "A",
    )
    assert odds.win_sources == 2
    fair = [
        implied(130) / (implied(130) + implied(-150)),
        implied(140) / (implied(140) + implied(-160)),
    ]
    assert odds.win_chance == round(sum(fair) / 2 * 100, 1)


def test_a_draw_counts_in_the_win_chance():
    game = next_game("Reds", GAMES, NOW + timedelta(hours=2), KEEP)
    board = {"bookmakers": [book("A", h2h=[("Reds", 100), ("Blues", 300), ("Draw", 300)])]}
    assert read_board(game, board, NOW).win_chance == 50.0
    assert read_board(game, {}, NOW).moneyline is None


def test_real_prices(odds):
    for board in odds:
        both = [
            read_board(next_game(board[side], [board], NOW, KEEP), board, NOW)
            for side in ("home_team", "away_team")
        ]
        assert both[0].spread.value == -both[1].spread.value
        assert abs(both[0].win_chance + both[1].win_chance - 100) < 0.2
        assert both[0].total.value == both[1].total.value
