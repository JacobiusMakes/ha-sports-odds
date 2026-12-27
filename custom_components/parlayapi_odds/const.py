"""Constants for Sports Odds."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "parlayapi_odds"

CONF_SPORT: Final = "sport"
CONF_TEAMS: Final = "teams"
CONF_INTERVAL: Final = "interval"

DEFAULT_INTERVAL: Final = 180
INTERVALS: Final = ("30", "60", "180", "360", "720")

# Far from the next game, prices are asked for at most this often, to save credits.
CALM_AGE: Final = timedelta(hours=12)
CALM_BEFORE_START: Final = timedelta(hours=24)
# A failed reading of the prices is tried again once after this time, then at the interval.
RETRY: Final = timedelta(minutes=15)
# A started game stays on show this long if the service still lists it.
SHOW_AFTER_START: Final = timedelta(hours=4)

SIGNUP_URL: Final = (
    "https://parlay-api.com/signup"
    "?utm_source=homeassistant&utm_medium=integration&utm_campaign=ha_sports_odds"
)

LEAGUES: Final = {
    "americanfootball_nfl": "NFL",
    "americanfootball_ncaaf": "College football",
    "basketball_nba": "NBA",
    "basketball_ncaab": "College basketball (men)",
    "basketball_wnba": "WNBA",
    "icehockey_nhl": "NHL",
    "baseball_mlb": "MLB",
    "soccer_epl": "Premier League",
    "soccer_uefa_champs_league": "UEFA Champions League",
    "soccer_spain_la_liga": "La Liga",
    "soccer_italy_serie_a": "Serie A",
    "soccer_germany_bundesliga": "Bundesliga",
    "soccer_france_ligue_one": "Ligue 1",
    "soccer_usa_mls": "MLS",
    "soccer_mexico_ligamx": "Liga MX",
}
