"""The £29 year-end flow (Dec 2026): who gets it, when, at what price, and that
nothing goes twice, to anyone who has paid or opted out, or before it's live."""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from app.models.models import StaleListingProspect, YearEndSend
from app.services import ads_funnel, email_service, meta_capi, stale_prospect_service as sps, twilio_service
from app.services import year_end_flow as flow, year_end_offer


@compiles(ARRAY, "sqlite")
def _array_as_text(_type, _compiler, **_kw):
    return "TEXT"


sqlite3.register_adapter(list, json.dumps)

UK = year_end_offer.UK
EMAIL_1 = datetime(2026, 12, 3, 10, 2, tzinfo=UK)
TEXT_1 = datetime(2026, 12, 10, 11, 2, tzinfo=UK)


def lead(email="sam@example.com", **extra):
    values = dict(
        id=uuid.uuid4(), contact_email=email, contact_phone="+44 07911123456", contact_name="Sam Owner",
        contact_details_submitted_at=datetime(2026, 11, 20, tzinfo=timezone.utc), payment_status="pending",
        unsubscribed_at=None, sms_unsubscribed_at=None, sms_stopped_at=None, marketing_opt_in=None, audience="owner",
        country="UK", lead_source="meta_seller", property_code="1234", property_address="1 High St, Leeds, LS1 1AA",
        property_closed_at=None,
    )
    values.update(extra)
    return SimpleNamespace(**values)


class WhoTest(unittest.TestCase):
    def emails(self, *rows, channel="email"):
        return [r.contact_email for r in flow.pick(rows, channel, EMAIL_1)]

    def test_unpaid_sellers_only(self):
        when = datetime(2026, 12, 1, tzinfo=timezone.utc)
        for extra in (dict(payment_status="completed"), dict(audience="agent"), dict(unsubscribed_at=when),
                      dict(marketing_opt_in=False), dict(property_closed_at=when), dict(lead_source="promo_seller"),
                      dict(country="US"), dict(contact_details_submitted_at=EMAIL_1 - timedelta(hours=3)),
                      dict(contact_email="team@heyhavlo.com")):
            with self.subTest(**extra):
                self.assertEqual(self.emails(lead(**extra)), [])
        self.assertEqual(self.emails(lead(), lead("letter@example.com", lead_source=None)),
                         ["sam@example.com", "letter@example.com"])

    def test_paying_or_unsubscribing_counts_for_the_person(self):
        self.assertEqual(self.emails(lead(), lead("SAM@example.com ", payment_status="completed")), [])
        self.assertEqual(self.emails(lead(), lead("other@example.com", payment_status="completed")), [])  # same phone
        self.assertEqual(self.emails(lead(), lead(unsubscribed_at=EMAIL_1)), [])

    def test_once_per_person_for_their_latest_property(self):
        newer = lead(contact_details_submitted_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
        self.assertEqual(flow.pick([lead(), newer], "email", EMAIL_1), [newer])

    def test_text_opt_outs_stop_texts_only(self):
        for extra in (dict(sms_unsubscribed_at=EMAIL_1), dict(sms_stopped_at=EMAIL_1)):
            self.assertEqual(self.emails(lead(**extra)), ["sam@example.com"])
            self.assertEqual(self.emails(lead(**extra), channel="sms"), [])
        self.assertEqual(self.emails(lead(unsubscribed_at=EMAIL_1), channel="sms"), [])  # email opt-out stops texts too
        self.assertEqual(self.emails(lead(contact_phone=None), channel="sms"), [])


class WhenTest(unittest.TestCase):
    def test_schedule(self):
        c = flow.content()
        self.assertEqual([e["date"][5:] for e in c["emails"]],
                         ["12-03", "12-07", "12-09", "12-11", "12-14", "12-16", "12-21", "12-22", "12-23", "12-27",
                          "12-29", "12-31"])
        self.assertEqual([(t["date"][5:], t["time"]) for t in c["texts"]],
                         [("12-10", "11:00"), ("12-17", "11:00"), ("12-22", "16:00"), ("12-31", "12:00")])
        # Never a text on 24-26 December.
        self.assertFalse({24, 25, 26} & {date.fromisoformat(t["date"]).day for t in c["texts"]})

    def test_due_only_on_the_day_and_in_its_hours(self):
        self.assertEqual(flow.due_now(EMAIL_1), [("email", 1)])
        self.assertEqual(flow.due_now(EMAIL_1.replace(hour=9, minute=59)), [])
        self.assertEqual(flow.due_now(EMAIL_1.replace(hour=18)), [])
        self.assertEqual(flow.due_now(EMAIL_1.replace(day=8)), [])
        self.assertEqual(flow.due_now(TEXT_1), [("sms", 1)])
        self.assertEqual(flow.due_now(datetime(2026, 12, 22, 16, 0, tzinfo=UK)), [("email", 8), ("sms", 3)])
        self.assertEqual(flow.due_now(datetime(2026, 12, 22, 20, 0, tzinfo=UK)), [])


class PriceTest(unittest.TestCase):
    def price(self, now, usual=79.0, **extra):
        return year_end_offer.price(SimpleNamespace(**extra), usual, now)

    def test_29_for_everyone_from_thursday_to_midnight_on_the_31st(self):
        self.assertEqual(self.price(datetime(2026, 12, 2, 23, 59, tzinfo=UK)), 79.0)
        for usual in (49.0, 59.0, 79.0, 99.0):
            self.assertEqual(self.price(datetime(2026, 12, 3, tzinfo=UK), usual), 29.0)
            self.assertEqual(self.price(datetime(2026, 12, 31, 23, 59, tzinfo=UK), usual), 29.0)

    def test_afterwards_49_for_those_the_emails_promised_it_to(self):
        after = datetime(2027, 1, 1, tzinfo=UK)
        self.assertEqual(self.price(after, 49.0), 49.0)
        self.assertEqual(self.price(after, 49.0, year_end_offer_at=EMAIL_1), 49.0)
        self.assertEqual(self.price(after, 79.0, year_end_offer_at=EMAIL_1), 49.0)

    def test_a_sale_keeps_the_price_it_was_paid_at(self):
        later = datetime(2027, 1, 5, tzinfo=UK)
        paid = dict(payment_status="completed", year_end_offer_at=EMAIL_1)
        self.assertEqual(self.price(later, unlocked_at=datetime(2026, 12, 20, tzinfo=UK), **paid), 29.0)
        self.assertEqual(self.price(later, unlocked_at=datetime(2027, 1, 1, 0, 10, tzinfo=UK), **paid), 29.0)
        self.assertEqual(self.price(datetime(2026, 12, 20, tzinfo=UK), 49.0, payment_status="completed",
                                    unlocked_at=datetime(2026, 10, 26, tzinfo=timezone.utc)), 49.0)

    def test_the_whole_site_charges_it(self):
        with mock.patch.object(year_end_offer, "_now", lambda: EMAIL_1):
            for source, audience in (("meta_seller", "owner"), ("meta2_seller", "owner"), (None, "owner"), ("rm_agent", "agent")):
                row = SimpleNamespace(unlock_price=None, asking_price=1, audience=audience, lead_source=source)
                self.assertEqual(sps.unlock_price_for(row), 29.0)
            self.assertEqual(sps.unlock_price_for(SimpleNamespace(unlock_price=49.0)), 29.0)  # an agency account
            # Nothing locks the old page price, or £29, onto a lead.
            self.assertIsNone(ads_funnel.channel_price("meta", "owner"))
        with mock.patch.object(year_end_offer, "_now", lambda: datetime(2027, 1, 2, tzinfo=UK)):
            row = SimpleNamespace(unlock_price=None, asking_price=1, audience="owner", lead_source="meta_seller")
            self.assertEqual(sps.unlock_price_for(row), 99.0)


class TrackingTest(unittest.TestCase):
    def test_tracked_like_assess_seller(self):
        bought = lambda campaign: json.dumps({"last": {"source": "email", "campaign": campaign}})  # noqa: E731
        sale = dict(payment_status="completed", payment_method="card", contact_email="sam@example.com",
                    meta_purchase_sent_at=None, meta_tracking_json=json.dumps({"consent": True}))
        self.assertIn("campaign_seller", meta_capi.LEAD_SOURCES)
        self.assertIn("meta_seller", meta_capi.LEAD_SOURCES)
        self.assertTrue(meta_capi.wants_purchase(
            SimpleNamespace(lead_source="meta_seller", purchase_utm_json=bought("year_end_29"), **sale)))
        self.assertTrue(meta_capi.wants_purchase(
            SimpleNamespace(lead_source="campaign_seller", purchase_utm_json=None, **sale)))
        no_consent = {**sale, "meta_tracking_json": None}
        self.assertFalse(meta_capi.wants_purchase(
            SimpleNamespace(lead_source="campaign_seller", purchase_utm_json=None, **no_consent)))

    def test_its_leads_are_their_own_source(self):
        self.assertEqual(ads_funnel.seller_source("campaign"), "campaign_seller")
        self.assertEqual(ads_funnel.channel_of("campaign_seller"), "campaign")


class WordingTest(unittest.TestCase):
    def test_every_email_renders(self):
        for name in ("Sam Owner", ""):
            for e in flow.content()["emails"]:
                kw = flow.render_email(lead(contact_name=name), e["stage"])
                html = email_service.year_end_email_html(
                    **{k: v for k, v in kw.items() if k not in ("from_name", "utm_campaign", "utm_content")})
                self.assertNotIn("{{", html + kw["subject"])
                for part in ("15369975", "#FFD60A", "#141414", "Unsubscribe", "step=payment"):
                    self.assertIn(part, html)

    def test_texts(self):
        for name in ("Sam Owner", ""):
            for stage in (1, 2, 3, 4):
                text = flow.render_text(lead(contact_name=name), stage)
                self.assertNotIn("{{", text)
                self.assertNotIn("STOP to opt out", text)
                self.assertIn("heyhavlo.com/r/1234", text)
                self.assertIn("heyhavlo.com/u/1234", text)
                self.assertLessEqual(len(text), 160)
        self.assertTrue(flow.render_text(lead(contact_name=""), 2).startswith("Don't start 2027"))

    def test_links_are_tagged_and_go_back_to_their_page(self):
        url = flow.text_checkout_redirect(lead(), "https://www.heyhavlo.com")
        self.assertTrue(url.startswith("https://www.heyhavlo.com/assess/campaign?code=1234&step=payment"))
        self.assertIn("utm_campaign=year_end_29", url)
        for source, path in ((None, "/assess/campaign?"), ("meta_seller", "/assess/campaign?"),
                             ("review_seller", "/review/seller?"), ("meta2_seller", "/offer/seller?")):
            self.assertIn(path, flow.checkout_url(lead(lead_source=source)))


class CycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{self.tmp.name}")
        self.Session = async_sessionmaker(self.engine, expire_on_commit=False)
        asyncio.run(self._seed())
        self.sent, self.delivers = [], True
        real_pick = flow.pick

        def pick(rows, channel, now):
            # SQLite drops the timezone Postgres keeps.
            aware = [SimpleNamespace(**{**r._mapping, "contact_details_submitted_at":
                                        r.contact_details_submitted_at.replace(tzinfo=timezone.utc)}) for r in rows]
            return real_pick(aware, channel, now)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return self.now.astimezone(tz)

        self.now = EMAIL_1
        for patcher in (
            mock.patch.object(flow, "LIVE", True), mock.patch.object(flow, "AsyncSessionLocal", self.Session),
            mock.patch.object(flow, "datetime", Clock), mock.patch.object(flow, "pick", pick),
            mock.patch.object(email_service, "send_year_end_email_sync",
                              lambda **kw: self.sent.append(kw["to_email"]) or self.delivers),
            mock.patch.object(twilio_service, "send_year_end_sms",
                              lambda to, body: self.sent.append(to) or twilio_service.SmsResult(True)),
            mock.patch.object(twilio_service, "last_sms_failure", lambda _n: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: (asyncio.run(self.engine.dispose()), os.unlink(self.tmp.name)))

    async def _seed(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda c: [m.__table__.create(c) for m in (StaleListingProspect, YearEndSend)])
        async with self.Session() as db:
            for code, email, paid in (("1111", "a@example.com", "pending"), ("2222", "b@example.com", "completed")):
                db.add(StaleListingProspect(
                    property_code=code, qr_token_hash=uuid.uuid4().hex, qr_token_hashes=[], property_address="1 High St, Leeds",
                    rightmove_url=f"https://www.rightmove.co.uk/properties/{code}", asking_price=1, contact_name="Sam",
                    contact_email=email, contact_phone=f"+44 0791112{code}", payment_status=paid, audience="owner",
                    contact_details_submitted_at=datetime(2026, 11, 20, tzinfo=timezone.utc), lead_source="meta_seller"))
            await db.commit()

    def rows(self, model):
        async def read():
            async with self.Session() as db:
                return (await db.execute(select(model))).scalars().all()
        return asyncio.run(read())

    def run_cycle(self):
        return asyncio.run(flow.run_year_end_cycle())

    def test_sent_once_to_the_unpaid_seller_who_then_pays_29(self):
        self.run_cycle()
        self.run_cycle()
        self.assertEqual(self.sent, ["a@example.com"])
        offered = {p.contact_email: p.year_end_offer_at is not None for p in self.rows(StaleListingProspect)}
        self.assertEqual(offered, {"a@example.com": True, "b@example.com": False})

    def test_a_failed_email_is_tried_again(self):
        self.delivers = False
        self.run_cycle()
        self.assertEqual(self.rows(YearEndSend), [])
        self.delivers = True
        self.run_cycle()
        self.assertEqual(len(self.rows(YearEndSend)), 1)

    def test_text(self):
        self.now = TEXT_1
        with mock.patch.object(flow, "TEXTS_LIVE", True):
            self.run_cycle()
        self.assertEqual(self.sent, ["+447911121111"])

    def test_no_texts_while_they_are_held(self):
        self.now = TEXT_1
        with mock.patch.object(flow, "TEXTS_LIVE", False):
            self.run_cycle()
        self.assertEqual((self.sent, self.rows(YearEndSend)), ([], []))

    def test_nothing_while_not_live(self):
        with mock.patch.object(flow, "LIVE", False):
            self.run_cycle()
        self.assertEqual((self.sent, self.rows(YearEndSend)), ([], []))


if __name__ == "__main__":
    unittest.main()
