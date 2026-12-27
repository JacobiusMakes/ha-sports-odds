"""Shared fixtures."""

import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
DATA = pathlib.Path(__file__).parent


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Let Home Assistant load the integration from this repository."""


@pytest.fixture
def odds():
    """Return real prices of four NBA games, recorded on 2026-12-27."""
    return json.loads((DATA / "nba_odds.json").read_text())


@pytest.fixture
def events():
    """Return the game list recorded at the same time."""
    return json.loads((DATA / "nba_events.json").read_text())
