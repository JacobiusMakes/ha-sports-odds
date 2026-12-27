"""Setup, options and a new key, all in the user interface."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_KEY
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import ApiError, KeyRejected, LimitReached, ParlayApi
from .const import (
    CONF_INTERVAL,
    CONF_SPORT,
    CONF_TEAMS,
    DEFAULT_INTERVAL,
    DOMAIN,
    INTERVALS,
    LEAGUES,
    SIGNUP_URL,
)
from .odds import matching_teams

KEY_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="off")
        )
    }
)
LEAGUE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SPORT): SelectSelector(
            SelectSelectorConfig(
                options=[SelectOptionDict(value=k, label=v) for k, v in LEAGUES.items()],
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    }
)


def teams_schema(names: list[str]) -> vol.Schema:
    """Offer the listed teams and allow a typed name."""
    return vol.Schema(
        {
            vol.Required(CONF_TEAMS): SelectSelector(
                SelectSelectorConfig(
                    options=names,
                    multiple=True,
                    custom_value=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(CONF_INTERVAL, default=str(DEFAULT_INTERVAL)): SelectSelector(
                SelectSelectorConfig(
                    options=list(INTERVALS),
                    translation_key=CONF_INTERVAL,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )


def full_names(teams: list[str], names: list[str]) -> tuple[list[str], str | None]:
    """Turn typed names into listed ones. Return them and the name of an error, or nothing."""
    found: list[str] = []
    for team in filter(None, (team.strip() for team in teams)):
        match = matching_teams(team, names)
        if len(match) > 1:
            return [], "ambiguous_team"
        # A team without a listed game is kept as typed.
        found.append(match[0] if match else team)
    return list(dict.fromkeys(found)), None if found else "no_teams"


async def team_names(api: ParlayApi, sport: str) -> list[str]:
    """Return every team in the listed games."""
    rows = await api.games(sport)
    return sorted(
        {str(row[side]) for row in rows for side in ("home_team", "away_team") if row.get(side)}
    )


class SportsOddsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for a key once, then a league and its teams."""

    VERSION = 1

    def __init__(self) -> None:
        """Start empty."""
        self._key = ""
        self._sport = ""

    def _api(self, key: str) -> ParlayApi:
        return ParlayApi(async_get_clientsession(self.hass), key)

    async def _key_error(self, key: str) -> str | None:
        """Try a key. Return the name of the error, or nothing."""
        if not key or any(not 32 < ord(char) < 127 for char in key):
            return "invalid_auth"
        try:
            await self._api(key).credits()
        except KeyRejected:
            return "invalid_auth"
        except LimitReached:
            return None
        except ApiError:
            return "cannot_connect"
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the key, or take the one of a league that is already set up."""
        errors: dict[str, str] = {}
        if user_input is None and (entries := self._async_current_entries()):
            self._key = entries[0].data[CONF_API_KEY]
            if await self._key_error(self._key) != "invalid_auth":
                return await self.async_step_league()
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            if error := await self._key_error(key):
                errors["base"] = error
            else:
                self._key = key
                return await self.async_step_league()
        return self.async_show_form(
            step_id="user",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"signup_url": SIGNUP_URL},
        )

    async def async_step_league(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the league."""
        if user_input is not None:
            self._sport = user_input[CONF_SPORT]
            await self.async_set_unique_id(self._sport)
            self._abort_if_unique_id_configured()
            return await self.async_step_teams()
        return self.async_show_form(step_id="league", data_schema=LEAGUE_SCHEMA)

    async def async_step_teams(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the teams and how often to read prices."""
        errors: dict[str, str] = {}
        try:
            names = await team_names(self._api(self._key), self._sport)
        except ApiError:
            return self.async_abort(reason="cannot_connect")
        if user_input is not None:
            teams, error = full_names(user_input[CONF_TEAMS], names)
            if error is None:
                return self.async_create_entry(
                    title=LEAGUES[self._sport],
                    data={CONF_API_KEY: self._key, CONF_SPORT: self._sport},
                    options={CONF_TEAMS: teams, CONF_INTERVAL: user_input[CONF_INTERVAL]},
                )
            errors[CONF_TEAMS] = error
        return self.async_show_form(
            step_id="teams",
            data_schema=self.add_suggested_values_to_schema(teams_schema(names), user_input),
            errors=errors,
            description_placeholders={"league": LEAGUES[self._sport]},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start when the service refused the stored key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key and use it for every league that had the old one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            if error := await self._key_error(key):
                errors["base"] = error
            else:
                entry = self._get_reauth_entry()
                old = entry.data[CONF_API_KEY]
                for other in self._async_current_entries():
                    if other.entry_id != entry.entry_id and other.data[CONF_API_KEY] == old:
                        self.hass.config_entries.async_update_entry(
                            other, data={**other.data, CONF_API_KEY: key}
                        )
                        self.hass.config_entries.async_schedule_reload(other.entry_id)
                return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: key})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders={"signup_url": SIGNUP_URL},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SportsOddsOptionsFlow:
        """Offer the options."""
        return SportsOddsOptionsFlow()


class SportsOddsOptionsFlow(OptionsFlowWithReload):
    """Change the teams and the interval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the same form as at setup."""
        errors: dict[str, str] = {}
        entry = self.config_entry
        api = ParlayApi(async_get_clientsession(self.hass), entry.data[CONF_API_KEY])
        try:
            names = await team_names(api, entry.data[CONF_SPORT])
        except ApiError:
            names = []
        names = sorted({*names, *entry.options.get(CONF_TEAMS, [])})
        if user_input is not None:
            teams, error = full_names(user_input[CONF_TEAMS], names)
            if error is None:
                return self.async_create_entry(data={**user_input, CONF_TEAMS: teams})
            errors[CONF_TEAMS] = error
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                teams_schema(names), user_input or entry.options
            ),
            errors=errors,
            description_placeholders={"league": entry.title},
        )
