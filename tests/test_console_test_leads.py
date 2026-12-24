"""Leads marked as tests in the console (e.g. the ads agency's own test runs)
are left out of the Follow Up list and its counts, and can be counted again.
The "Recently assessed" strip's feed is closed."""
from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from datetime import datetime, timezone

import json
import sqlite3

from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from app.routers import stale_listings


# SQLite has no ARRAY type; store the Postgres array columns as JSON text.
@compiles(ARRAY, "sqlite")
def _array_as_text(_type, _compiler, **_kw):
    return "TEXT"


sqlite3.register_adapter(list, json.dumps)


class TestLeadTests(unittest.TestCase):
    def setUp(self) -> None:
        from app.models.models import (StaleAgentAccount, StaleListingProspect, StaleProspectAbandonmentEmail,
                                       StaleProspectAbandonmentSms, StaleProspectAddonOrder)

        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.addCleanup(os.unlink, self.tmp.name)
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{self.tmp.name}")
        self.Session = async_sessionmaker(self.engine, expire_on_commit=False)
        now = datetime(2026, 12, 23, 20, tzinfo=timezone.utc)

        async def seed():
            async with self.engine.begin() as conn:
                await conn.run_sync(lambda c: [m.__table__.create(c) for m in
                                               (StaleAgentAccount, StaleListingProspect, StaleProspectAddonOrder,
                                                StaleProspectAbandonmentEmail, StaleProspectAbandonmentSms)])
            async with self.Session() as db:
                rows = [StaleListingProspect(property_code=code, qr_token_hash=f"h{code}", property_address=f"{code} Test Road",
                                             country="UK", rightmove_url=f"https://example.com/{code}",
                                             code_looked_up_at=now, contact_details_submitted_at=now,
                                             contact_name=name)
                        for code, name in (("5233", "Troy (Ads Clinic test)"), ("6001", "Jane"))]
                db.add_all(rows)
                await db.commit()
                self.ids = {r.property_code: str(r.id) for r in rows}

        asyncio.run(seed())
        self.addCleanup(lambda: asyncio.run(self.engine.dispose()))

    def _list(self, **kw):
        async def go():
            async with self.Session() as db:
                args = dict(include_unsubscribed=False, stage=None, source=None, audience=None, awaiting_review=False,
                            addons_paid=False, include_tests=False, q=None, country="UK", limit=50, offset=0)
                return await stale_listings.list_abandoned_prospects(db=db, **{**args, **kw})
        return asyncio.run(go())

    def _mark(self, code, test):
        async def go():
            async with self.Session() as db:
                return await stale_listings.mark_console_test_lead(self.ids[code], test=test, db=db)
        return asyncio.run(go())

    def test_a_marked_test_is_left_out_of_the_list_and_counts(self) -> None:
        self.assertEqual(self._list().total, 2)
        self.assertEqual(self._mark("5233", True), {"prospect_id": self.ids["5233"], "test_lead": True})
        res = self._list()
        self.assertEqual([i.property_code for i in res.items], ["6001"])
        self.assertEqual(sum(res.stage_counts.values()), 1)
        shown = self._list(include_tests=True)
        self.assertEqual(shown.total, 2)
        troy = next(i for i in shown.items if i.property_code == "5233")
        self.assertTrue(troy.test_lead and troy.test_order)
        self._mark("5233", False)
        self.assertEqual(self._list().total, 2)

    def test_the_recently_assessed_feed_is_empty(self) -> None:
        self.assertEqual(asyncio.run(stale_listings.offer_recent_assessments()), {"items": []})


if __name__ == "__main__":
    unittest.main()
