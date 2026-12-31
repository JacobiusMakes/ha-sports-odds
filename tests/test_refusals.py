"""Request-level controls for the messages surfaced by the integration."""

import json
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from custom_components.parlayapi_odds.api import ApiError, KeyRejected, ParlayApi

PRIVATE = "private-test-value"


def client(status, data, headers=None):
    session = Mock()
    response = Mock(status=status, headers=headers or {})
    response.json = AsyncMock(return_value=data)
    if isinstance(data, Exception):
        response.json.side_effect = data
    session.get.return_value = AsyncMock()
    session.get.return_value.__aenter__.return_value = response
    return ParlayApi(session, PRIVATE), session


class TestRefusals(IsolatedAsyncioTestCase):
    async def test_only_known_signals_classify_a_refusal(self):
        config = json.loads(
            (
                Path(__file__).parents[1] / "custom_components/parlayapi_odds/translations/en.json"
            ).read_text()
        )["config"]
        for status, detail, reason in [
            (401, {}, "invalid_auth"),
            (402, {}, "check_billing"),
            (403, {"error": "BILLING_PAST_DUE_SOFT_CAP"}, "check_billing"),
            (403, {"error": "BILLING_PAST_DUE_SUSPENDED"}, "check_billing"),
            (403, {"error": "OUT_OF_USAGE_CREDITS", "payment_failed": True}, "check_billing"),
            (429, {"error": "EXCEEDED_FREQ_LIMIT", "reason": "payment_overdue"}, "rate_limited"),
            (403, {"invoice_url": PRIVATE}, "check_billing"),
            (
                403,
                {"error": "OUT_OF_USAGE_CREDITS", "credits_remaining": 2},
                "insufficient_credits",
            ),
            (403, {"error": "CREDIT_LIMIT_REACHED"}, "insufficient_credits"),
            (403, {"error": "INSUFFICIENT_CREDITS"}, "insufficient_credits"),
            (403, {"error": "HISTORICAL_LIMIT"}, "access_refused"),
            (403, {"error": [PRIVATE]}, "access_refused"),
            (429, {"error": "BURST_SAFETY_CAP"}, "rate_limited"),
        ]:
            with self.subTest(status=status, detail=detail):
                api, session = client(status, {"detail": {**detail, "message": PRIVATE}})
                with self.assertRaises(ApiError) as raised:
                    await api.prices("soccer_epl")
                error = raised.exception
                self.assertEqual(error.reason, reason)
                self.assertEqual(isinstance(error, KeyRejected), status == 401)
                self.assertNotIn(PRIVATE, str(error))
                self.assertTrue(config["error"][reason])
                self.assertTrue(config["abort"][reason])
                session.get.assert_called_once()

    async def test_unreadable_refusal_and_header_warning(self):
        for status, headers, reason in [
            (403, {}, "access_refused"),
            (429, {}, "rate_limited"),
            (429, {"X-Billing-Warning": PRIVATE}, "rate_limited"),
            (403, {"X-Billing-Warning": PRIVATE}, "check_billing"),
        ]:
            with self.subTest(status=status, headers=headers):
                api, _ = client(status, ValueError(PRIVATE), headers)
                with self.assertRaises(ApiError) as raised:
                    await api.credits()
                self.assertEqual(raised.exception.reason, reason)
                self.assertNotIn(PRIVATE, str(raised.exception))
                self.assertIsNone(raised.exception.__context__)
