"""Emails and texts to people who gave their details but haven't paid are
paused (follow_up_pause, Dec 2026)."""
from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

from app.services import ads_nurture, agent_followups as af, email_service, follow_up_pause
from app.services import stale_prospect_abandonment as drip


def _no_database(*_a, **_kw):
    raise AssertionError("a paused flow must not look for anyone to email")


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows


def _sessions(account):
    """AsyncSessionLocal for an agency with nothing bought and nothing sent."""
    results = iter([_Result([account]), _Result([]), _Result([])])

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        async def execute(self, _stmt):
            return next(results)

        async def get(self, _model, _id):
            return account

        async def commit(self):
            pass

    return Session


class PausedTest(unittest.TestCase):
    def test_it_is_switched_on(self):
        self.assertTrue(follow_up_pause.UNPAID_EMAILS_PAUSED)
        self.assertTrue(follow_up_pause.UNPAID_TEXTS_PAUSED)

    def test_homeowner_flows_send_nothing(self):
        with mock.patch.object(drip, "AsyncSessionLocal", _no_database), \
                mock.patch.object(ads_nurture, "AsyncSessionLocal", _no_database):
            self.assertEqual(asyncio.run(drip.run_abandonment_email_cycle())["sent"], 0)
            with mock.patch.object(drip, "_within_sms_send_window", lambda _now: True):
                self.assertEqual(asyncio.run(drip.run_abandonment_sms_cycle())["sent"], 0)
            # From the 5-minute loop, and straight after the details form.
            self.assertEqual(asyncio.run(ads_nurture.run_ads_nurture_cycle())["sent"], 0)
            self.assertEqual(asyncio.run(ads_nurture.run_ads_nurture_cycle(uuid4()))["sent"], 0)

    def _agency_sends(self, paused: bool) -> tuple[int, int]:
        account = SimpleNamespace(
            id=uuid4(), contact_details_submitted_at=datetime.now(timezone.utc) - timedelta(days=2),
            contact_email="agency@example.com", contact_phone="+44 07911123456", contact_name="Sam Agent",
            unsubscribed_at=None, sms_unsubscribed_at=None, brand="Agents", company_name="Agents Ltd",
            agent_code="12345", unlock_price=49.0,
        )
        send, text = mock.Mock(return_value=True), mock.Mock(return_value=True)

        async def portfolio(_db, _account):
            return [1]

        async def record(*_a):
            return True

        with mock.patch.object(follow_up_pause, "UNPAID_EMAILS_PAUSED", paused), \
                mock.patch.object(follow_up_pause, "UNPAID_TEXTS_PAUSED", paused), \
                mock.patch.object(af, "sms_enabled", lambda: True), \
                mock.patch.object(af, "_within_sms_send_window", lambda _now: True), \
                mock.patch.object(af.twilio_service, "sms_number_problem", lambda _n: None), \
                mock.patch.object(af.twilio_service, "send_stale_agent_followup_sms", text), \
                mock.patch.object(af, "AsyncSessionLocal", _sessions(account)), \
                mock.patch.object(af.agent_campaign, "portfolio", portfolio), \
                mock.patch.object(af.agent_campaign, "issue_account_token", lambda _a: "token"), \
                mock.patch.object(af, "_record", record), \
                mock.patch.object(email_service, "send_stale_agent_followup_email_sync", send):
            asyncio.run(af.run_agent_followup_cycle())
        return send.call_count, text.call_count

    def test_agencies_get_no_email_or_text(self):
        self.assertEqual(self._agency_sends(paused=False), (1, 1))
        self.assertEqual(self._agency_sends(paused=True), (0, 0))


if __name__ == "__main__":
    unittest.main()
