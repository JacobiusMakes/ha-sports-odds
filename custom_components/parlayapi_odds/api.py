"""Small client for the ParlayAPI calls this integration needs."""

from __future__ import annotations

from typing import Any

import aiohttp

BASE = "https://parlay-api.com/v1"
TIMEOUT = aiohttp.ClientTimeout(total=30)
_READ_ERRORS = (aiohttp.ClientError, TimeoutError, ValueError, RecursionError)


class ApiError(Exception):
    """The service could not be read."""

    reason = "cannot_connect"


class KeyRejected(ApiError):
    """The service did not accept the key."""

    reason = "invalid_auth"


class Refused(ApiError):
    """Only fixed local messages may reach setup or the coordinator log."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


async def _refusal(reply: aiohttp.ClientResponse) -> Refused:
    """Use fixed local instructions without passing invoice details to a log."""
    if reply.status == 429:
        return Refused("rate_limited", "ParlayAPI rate limit reached. Wait before retrying.")
    billing = Refused("check_billing", "Check billing at https://parlay-api.com/dashboard/billing")
    if reply.status == 402 or reply.headers.get("X-Billing-Warning"):
        return billing
    try:
        body = await reply.json()
    except _READ_ERRORS:
        body = None
    if not isinstance(body, dict):
        body = {}
    detail = body.get("detail")
    if not isinstance(detail, dict):
        detail = {}
    for item in (body, detail):
        if (
            item.get("error") in ("BILLING_PAST_DUE_SOFT_CAP", "BILLING_PAST_DUE_SUSPENDED")
            or item.get("payment_failed") is True
            or item.get("reason") == "payment_overdue"
            or item.get("invoice_url")
        ):
            return billing
    code = detail.get("error") or body.get("error")
    if code in ("OUT_OF_USAGE_CREDITS", "CREDIT_LIMIT_REACHED", "INSUFFICIENT_CREDITS"):
        return Refused(
            "insufficient_credits",
            "Check the shared balance. A league price update needs 3 credits.",
        )
    return Refused("access_refused", "ParlayAPI refused access (403). Check account permissions.")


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
                if reply.status in (402, 403, 429):
                    raise await _refusal(reply)
                if reply.status != 200:
                    raise ApiError(f"ParlayAPI answered with status {reply.status}")
                return await reply.json()
        except _READ_ERRORS as err:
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
