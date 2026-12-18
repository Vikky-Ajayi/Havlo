"""Agency promo codes (app/services/agency_promo.py): made in the console,
named after the agency, and each unlocks a set number of full reports.
Runs the real checkout and console endpoints against a throwaway SQLite
database."""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from app.db.database import get_db
from app.dependencies import require_admin
from app.models.models import AgencyPromoCode, StaleListingProspect
from app.routers import stale_listings
from app.services import agency_promo


@compiles(ARRAY, "sqlite")
def _array_as_text(_type, _compiler, **_kw):
    return "TEXT"


sqlite3.register_adapter(list, json.dumps)

CHECKOUT = "/api/v1/stale-listings/prospects/checkout"
CODES = "/api/v1/stale-listings/prospects-console/promo-codes"


class PrefixTest(unittest.TestCase):
    def test_codes_start_with_the_agencys_name(self) -> None:
        self.assertEqual(agency_promo.prefix_for("FINE & COUNTRY"), "FINE")
        self.assertEqual(agency_promo.prefix_for("Knight Frank"), "KNIGHT")
        self.assertEqual(agency_promo.prefix_for("JD Wood"), "JDWOOD")
        self.assertEqual(agency_promo.prefix_for("Hamptons International"), "HAMPTONS")
        self.assertEqual(agency_promo.prefix_for("&&"), "AGENCY")


class AgencyPromoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{self.tmp.name}")
        self.Session = async_sessionmaker(self.engine, expire_on_commit=False)
        asyncio.run(self._seed())

        async def override_db():
            async with self.Session() as session:
                yield session

        app = FastAPI()
        app.include_router(stale_listings.public_router, prefix="/api/v1")
        app.include_router(stale_listings.admin_router, prefix="/api/v1")
        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[require_admin] = lambda: object()
        self.client = TestClient(app)
        p = mock.patch.object(stale_listings, "expand_report_in_background", mock.AsyncMock())
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self) -> None:
        asyncio.run(self.engine.dispose())
        os.unlink(self.tmp.name)

    async def _seed(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda c: StaleListingProspect.__table__.create(c))
            await conn.run_sync(lambda c: AgencyPromoCode.__table__.create(c))
        async with self.Session() as db:
            for code in ("4821", "4822", "4823"):
                db.add(StaleListingProspect(
                    property_code=code, qr_token_hash=f"h{code}", property_address=f"{code} Test Road",
                    country="UK", rightmove_url=f"https://example.com/{code}", asking_price=650000,
                ))
            await db.commit()

    def _prospect(self, code: str) -> StaleListingProspect:
        async def get():
            async with self.Session() as db:
                return (await db.execute(select(StaleListingProspect).where(StaleListingProspect.property_code == code))).scalar_one()
        return asyncio.run(get())

    def _unlock(self, code: str, promo: str):
        return self.client.post(CHECKOUT, json={"property_code": code, "payment_method": "card", "promo_code": promo})

    def test_suggested_codes_follow_the_agency_name(self) -> None:
        self.assertEqual(self.client.get(f"{CODES}/suggest", params={"agency_name": "FINE & COUNTRY"}).json()["code"], "FINE001")
        self.client.post(CODES, json={"agency_name": "FINE & COUNTRY", "max_uses": 5})
        self.assertEqual(self.client.get(f"{CODES}/suggest", params={"agency_name": "Fine and Country"}).json()["code"], "FINE002")

    def test_a_code_unlocks_its_number_of_reports_then_stops(self) -> None:
        made = self.client.post(CODES, json={"agency_name": "FINE & COUNTRY", "max_uses": 2, "code": "fine005"}).json()
        self.assertEqual(made["code"], "FINE005")

        self.assertTrue(self._unlock("4821", "FINE005").json()["unlocked"])
        self.assertTrue(self._unlock("4822", " fine005 ").json()["unlocked"])
        refused = self._unlock("4823", "FINE005")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.json()["detail"]["code"], "promo_used_up")
        self.assertNotEqual(self._prospect("4823").payment_status, "completed")

        p = self._prospect("4821")
        self.assertEqual((p.payment_method, p.promo_code, p.payment_status), ("promo", "FINE005", "completed"))
        listed = self.client.get(CODES).json()["codes"][0]
        self.assertEqual((listed["used_count"], listed["remaining"]), (2, 0))

    def test_reopening_a_paid_report_uses_no_more(self) -> None:
        self.client.post(CODES, json={"agency_name": "Savills", "max_uses": 3})
        self._unlock("4821", "SAVILLS001")
        self._unlock("4821", "SAVILLS001")
        self.assertEqual(self.client.get(CODES).json()["codes"][0]["used_count"], 1)

    def test_a_turned_off_code_is_refused_and_more_reports_can_be_added(self) -> None:
        made = self.client.post(CODES, json={"agency_name": "Belvoir", "max_uses": 1}).json()
        self.client.patch(f"{CODES}/{made['id']}", json={"active": False})
        self.assertEqual(self._unlock("4821", "BELVOIR001").json()["detail"]["code"], "promo_inactive")
        self.client.patch(f"{CODES}/{made['id']}", json={"active": True, "max_uses": 4})
        self.assertTrue(self._unlock("4821", "BELVOIR001").json()["unlocked"])

    def test_codes_are_unique_and_letters_and_numbers(self) -> None:
        self.client.post(CODES, json={"agency_name": "Hamptons", "max_uses": 1, "code": "HAMP001"})
        self.assertEqual(self.client.post(CODES, json={"agency_name": "Other", "max_uses": 1, "code": "hamp001"}).status_code, 409)
        self.assertEqual(self.client.post(CODES, json={"agency_name": "Other", "max_uses": 1, "code": "AUDIT001"}).status_code, 409)
        self.assertEqual(self.client.post(CODES, json={"agency_name": "Other", "max_uses": 1, "code": "HA-01"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
