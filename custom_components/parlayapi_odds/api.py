"""Small client for the ParlayAPI calls this integration needs."""

from __future__ import annotations

from typing import Any

import aiohttp

BASE = "https://parlay-api.com/v1"
TIMEOUT = aiohttp.ClientTimeout(total=30)


class ApiError(Exception):
    """The service could not be read."""


class KeyRejected(ApiError):
    """The service did not accept the key."""


class LimitReached(ApiError):
    """No credits are left, or calls came too fast."""


class ParlayApi:
    """Read games, prices and the credit balance."""

    def __init__(self, session: aiohttp.ClientSession, key: str) -> None:
        """Keep the session and the key."""
        self._session = session
        self._key = key

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        try:
            async with self._session.get(
                f"{BASE}{path}",
                params=params,
                headers={"X-API-Key": self._key},
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as reply:
                if reply.status == 401:
                    raise KeyRejected("ParlayAPI did not accept the key")
                if reply.status == 429:
                    raise LimitReached("No ParlayAPI credits are left, or calls came too fast")
                if reply.status != 200:
                    raise ApiError(f"ParlayAPI answered with status {reply.status}")
                return await reply.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # The type only: the text of some errors holds request details.
            raise ApiError(f"ParlayAPI could not be read ({type(err).__name__})") from None

    async def credits(self) -> int | None:
        """Return the credits left this month. Costs nothing."""
        body = await self._get("/usage")
        left = body.get("credits_remaining") if isinstance(body, dict) else None
        return left if isinstance(left, int) else None

    async def games(self, sport: str) -> list[dict[str, Any]]:
        """Return the listed games of a league. Costs nothing."""
        return self._rows(await self._get(f"/sports/{sport}/events"))

    async def prices(self, sport: str) -> list[dict[str, Any]]:
        """Return winner, spread and total prices of a league. Costs 3 credits."""
        params = {"markets": "h2h,spreads,totals", "regions": "us", "oddsFormat": "american"}
        return self._rows(await self._get(f"/sports/{sport}/odds", params))

    @staticmethod
    def _rows(body: Any) -> list[dict[str, Any]]:
        if not isinstance(body, list):
            raise ApiError("ParlayAPI sent an unexpected answer")
        return [row for row in body if isinstance(row, dict)]
