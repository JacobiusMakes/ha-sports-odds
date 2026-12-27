"""The examples in the README work as printed."""

import pathlib
import re
from datetime import UTC, datetime, timedelta

import yaml
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

README = pathlib.Path(__file__).resolve().parents[1] / "README.md"
RAVENS = "sensor.baltimore_ravens_"


async def test_automation_examples(hass, freezer):
    freezer.move_to(datetime(2026, 12, 27, 12, tzinfo=UTC))
    blocks = re.findall(r"```yaml\n(.*?)```", README.read_text(), re.S)
    examples = [block for text in blocks if "triggers" in (block := yaml.safe_load(text))]
    assert len(examples) == 2
    sent = async_mock_service(hass, "notify", "persistent_notification")
    assert await async_setup_component(hass, "automation", {"automation": examples})
    await hass.async_block_till_done()

    states = hass.states.async_set
    states(f"{RAVENS}opponent", "Cleveland Browns")
    states(f"{RAVENS}win_chance", "59.4")
    timestamp = {"device_class": "timestamp"}
    states(f"{RAVENS}next_game", "2026-12-27T18:00:00+00:00", timestamp)
    for spread in ("-3.0", "unavailable", "-3.0", "-3.5"):
        states(f"{RAVENS}spread", spread)
        await hass.async_block_till_done()
    assert [call.data["message"] for call in sent] == [
        "Spread moved from -3.0 to -3.5 against Cleveland Browns."
    ]
    freezer.move_to(datetime(2026, 12, 27, 17, 0, 1, tzinfo=UTC))
    async_fire_time_changed(hass, datetime(2026, 12, 27, 17, tzinfo=UTC) + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert sent[1].data["message"] == "Ravens against Cleveland Browns in one hour. Win chance 59%."
