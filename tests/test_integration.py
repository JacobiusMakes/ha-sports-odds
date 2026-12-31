"""The integration inside a real Home Assistant core."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.parlayapi_odds.const import DOMAIN
from custom_components.parlayapi_odds.diagnostics import async_get_config_entry_diagnostics

URL = "https://parlay-api.com/v1"
NBA = f"{URL}/sports/basketball_nba"
KEY = "test-key-123"
NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)
CAVS = "sensor.cleveland_cavaliers_"


@pytest.fixture(autouse=True)
def _clock(freezer):
    freezer.move_to(NOW)


@pytest.fixture
def web(aioclient_mock, events, odds):
    def answer(**changed):
        aioclient_mock.clear_requests()
        for name, url, body in (
            ("usage", f"{URL}/usage", {"credits_remaining": 940}),
            ("events", f"{NBA}/events", events),
            ("odds", f"{NBA}/odds", odds),
        ):
            aioclient_mock.get(url, **changed.get(name, {"json": body}))

    answer()
    aioclient_mock.answer = answer
    return aioclient_mock


def asked(web, name):
    return sum(str(call[1]).split("?")[0].endswith(f"/{name}") for call in web.mock_calls)


def entry_for(hass, teams=("Cleveland Cavaliers",), sport="basketball_nba", key=KEY):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NBA",
        unique_id=sport,
        data={"api_key": key, "sport": sport},
        options={"teams": list(teams), "interval": "180"},
    )
    entry.add_to_hass(hass)
    return entry


async def later(hass, freezer, **step):
    freezer.tick(timedelta(**step))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup_from_the_user_interface(hass, web):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["step_id"] == "user"
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"api_key": f" {KEY} "})
    assert flow["step_id"] == "league"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"sport": "basketball_nba"}
    )
    assert flow["step_id"] == "teams"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"teams": [" ", "Cleveland Cavaliers", "Cleveland Cavaliers"], "interval": "180"},
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"] == {"api_key": KEY, "sport": "basketball_nba"}
    assert flow["options"] == {"teams": ["Cleveland Cavaliers"], "interval": "180"}
    await hass.async_block_till_done()
    assert hass.states.get(f"{CAVS}opponent").state == "Washington Wizards"

    # The second league does not ask for the key, and the same league is refused.
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["step_id"] == "league"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"sport": "basketball_nba"}
    )
    assert flow["reason"] == "already_configured"


@pytest.mark.parametrize(
    "answer,error",
    [
        ({"status": 401}, "invalid_auth"),
        ({"status": 500}, "cannot_connect"),
        ({"exc": aiohttp.ClientError(KEY)}, "cannot_connect"),
        ({"exc": TimeoutError()}, "cannot_connect"),
    ],
)
async def test_a_refused_key_can_be_corrected(hass, web, answer, error):
    web.answer(usage=answer)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"api_key": KEY})
    assert flow["errors"] == {"base": error}
    web.answer()
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"api_key": KEY})
    assert flow["step_id"] == "league"


async def test_sensors(hass, web):
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    get = hass.states.get
    assert get(f"{CAVS}next_game").state == "2026-12-27T23:10:00+00:00"
    assert get(f"{CAVS}next_game").attributes["home_or_away"] == "home"
    spread = get(f"{CAVS}spread")
    assert (
        float(spread.state) < 0 and spread.attributes["best_source"] in spread.attributes["prices"]
    )
    assert int(get(f"{CAVS}best_moneyline").state) == max(
        get(f"{CAVS}best_moneyline").attributes["prices"].values()
    )
    assert 80 < float(get(f"{CAVS}win_chance").state) < 95
    assert float(get(f"{CAVS}total").state) > 200
    assert get("sensor.nba_odds_credits_left").state == "940"
    assert all(call[3] == {"X-API-Key": KEY} and KEY not in str(call[1]) for call in web.mock_calls)

    found = await async_get_config_entry_diagnostics(hass, entry)
    assert KEY not in str(found) and "Cleveland Cavaliers" in str(found)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_prices_cost_credits_only_when_needed(hass, web, freezer, hass_storage):
    freezer.move_to(NOW - timedelta(days=2))
    entry = entry_for(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert asked(web, "odds") == 1
    # Two days ahead: nothing after 3, 6 and 9 hours, once after 12.
    for expected in (1, 1, 1, 2):
        await later(hass, freezer, hours=3)
        assert asked(web, "odds") == expected
    # A restart uses the kept prices.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert asked(web, "odds") == 2
    before = hass.states.get(f"{CAVS}spread").state
    assert before not in ("unknown", "unavailable")
    # On the day of the game: every 3 hours.
    freezer.move_to(NOW)
    await later(hass, freezer, hours=3)
    count = asked(web, "odds")
    await later(hass, freezer, hours=3)
    assert asked(web, "odds") == count + 1
    # Started: the last prices stay, and nothing more is asked.
    freezer.move_to(datetime(2026, 12, 27, 23, 30, tzinfo=UTC))
    await later(hass, freezer, hours=3)
    assert asked(web, "odds") == count + 1
    assert hass.states.get(f"{CAVS}spread").state == before
    # Over: no next game is listed.
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{CAVS}opponent").state == "unknown"
    assert hass.states.get(f"{CAVS}spread").state == "unknown"
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage


@pytest.mark.parametrize(
    "answer", [{"status": 429}, {"status": 503}, {"exc": TimeoutError()}, {"json": {"detail": "?"}}]
)
async def test_without_prices_the_free_sensors_work(hass, web, freezer, answer):
    """A failed reading is tried again once soon and then at the interval, also at setup."""
    web.answer(odds=answer, usage={"json": {"credits_remaining": 0}})
    entry = entry_for(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(f"{CAVS}opponent").state == "Washington Wizards"
    assert hass.states.get(f"{CAVS}spread").state == "unknown"
    assert hass.states.get("sensor.nba_odds_credits_left").state == "0"
    assert asked(web, "odds") == 1
    await later(hass, freezer, minutes=16)
    assert asked(web, "odds") == 2
    for _ in range(11):
        await later(hass, freezer, minutes=15)
    assert asked(web, "odds") == 2
    web.answer()
    await later(hass, freezer, minutes=20)
    assert float(hass.states.get(f"{CAVS}spread").state) < 0
    assert entry.runtime_data.update_interval == timedelta(hours=3)


async def test_old_prices_are_not_shown_as_current(hass, web, freezer):
    entry = entry_for(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    web.answer(odds={"status": 503}, usage={"status": 503})
    await later(hass, freezer, hours=3)
    assert float(hass.states.get(f"{CAVS}spread").state) < 0
    assert hass.states.get("sensor.nba_odds_credits_left").state == "unknown"
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{CAVS}spread").state == "unknown"
    web.answer()
    await later(hass, freezer, hours=3)
    assert float(hass.states.get(f"{CAVS}spread").state) < 0


async def test_a_game_that_lost_its_prices_shows_none(hass, web, freezer):
    entry = entry_for(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(f"{CAVS}spread").state) < 0
    web.answer(odds={"json": []})
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{CAVS}spread").state == "unknown"
    assert hass.states.get(f"{CAVS}opponent").state == "Washington Wizards"


async def test_the_second_game_of_a_day_has_prices(hass, web, freezer, odds):
    boards = [
        dict(odds[0], id=str(hour), commence_time=f"2026-12-27T{hour}:00:00Z") for hour in (13, 16)
    ]
    web.answer(odds={"json": boards}, events={"json": boards})
    entry = entry_for(hass, teams=[boards[0]["home_team"]])
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    game = f"sensor.{boards[0]['home_team'].lower().replace(' ', '_')}_"
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{game}next_game").state.startswith("2026-12-27T13")
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{game}next_game").state.startswith("2026-12-27T16")
    assert float(hass.states.get(f"{game}spread").state)
    assert asked(web, "odds") == 2


@pytest.mark.parametrize(
    "kept", [{"asked": NOW.isoformat()}, {"asked": 5, "asked_for": 5, "boards": 5}, [1]]
)
async def test_a_damaged_file_is_ignored(hass, web, hass_storage, kept):
    entry = entry_for(hass)
    key = f"{DOMAIN}.{entry.entry_id}"
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": kept}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(f"{CAVS}spread").state) < 0


async def test_the_game_list_failing_is_shown(hass, web, freezer):
    entry = entry_for(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    web.answer(events={"status": 503})
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{CAVS}opponent").state == "unavailable"
    web.answer()
    await later(hass, freezer, hours=3)
    assert hass.states.get(f"{CAVS}opponent").state == "Washington Wizards"


async def test_another_league_asks_for_a_key_when_the_first_was_refused(hass, web):
    entry_for(hass, sport="icehockey_nhl")
    web.answer(usage={"status": 401})
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["step_id"] == "user"


async def test_a_short_name_must_fit_one_team(hass, web, events):
    entry_for(hass, sport="icehockey_nhl")
    events[0]["home_team"], events[1]["home_team"] = "New York A", "New York B"
    web.answer(events={"json": events})
    configure = hass.config_entries.flow.async_configure
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    flow = await configure(flow["flow_id"], {"sport": "basketball_nba"})
    flow = await configure(flow["flow_id"], {"teams": ["New York"], "interval": "60"})
    assert flow["errors"] == {"teams": "ambiguous_team"}
    flow = await configure(
        flow["flow_id"], {"teams": ["york a", "Chicago Bulls X"], "interval": "60"}
    )
    assert flow["options"]["teams"] == ["New York A", "Chicago Bulls X"]


async def test_a_new_key_is_used_for_every_league(hass, web, freezer):
    first, second = entry_for(hass), entry_for(hass, sport="icehockey_nhl")
    web.answer(usage={"status": 401}, events={"status": 401})
    assert not await hass.config_entries.async_setup(first.entry_id)
    await hass.async_block_till_done()
    flows = [
        f
        for f in hass.config_entries.flow.async_progress()
        if f["context"]["source"] == SOURCE_REAUTH
    ]
    assert flows and flows[0]["step_id"] == "reauth_confirm"
    web.answer(usage={"status": 429})
    blocked = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"api_key": "unverified"}
    )
    assert blocked["errors"] == {"base": "rate_limited"}
    assert first.data["api_key"] == second.data["api_key"] == KEY
    web.answer()
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        done = await hass.config_entries.flow.async_configure(
            flows[0]["flow_id"], {"api_key": "new-key"}
        )
        await hass.async_block_till_done()
    assert done["reason"] == "reauth_successful"
    assert {first.data["api_key"], second.data["api_key"]} == {"new-key"}
    assert second.entry_id in [call.args[0] for call in reload.mock_calls]


async def test_options_change_the_teams(hass, web):
    entry = entry_for(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"teams": [" "], "interval": "60"}
    )
    assert flow["errors"] == {"teams": "no_teams"}
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"teams": ["Wizards"], "interval": "60"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.washington_wizards_opponent").state == "Cleveland Cavaliers"
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert names == {"NBA odds", "Washington Wizards"}
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entities) == 7
    assert entry.runtime_data.update_interval == timedelta(hours=1)


@pytest.mark.parametrize(
    "status,detail,reason",
    [
        (402, {}, "check_billing"),
        (403, {"error": "OUT_OF_USAGE_CREDITS", "payment_failed": True}, "check_billing"),
        (403, {"error": "OUT_OF_USAGE_CREDITS"}, "insufficient_credits"),
        (403, {"error": "OTHER"}, "access_refused"),
        (429, {}, "rate_limited"),
    ],
)
async def test_refused_setup_does_not_replace_a_shared_key(hass, web, status, detail, reason):
    web.answer(usage={"status": status, "json": {"detail": detail}})
    flows = hass.config_entries.flow
    flow = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flows.async_configure(flow["flow_id"], {"api_key": KEY})
    assert result["errors"] == {"base": reason}
    flows.async_abort(flow["flow_id"])
    first = entry_for(hass)
    result = await flows.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason
    assert first.data["api_key"] == KEY
    assert asked(web, "usage") == 2
    assert asked(web, "odds") == 0
