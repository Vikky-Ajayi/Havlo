"""The tests check the usual prices, so they run as of 1 December 2026, before
the £29 year-end price (app/services/year_end_offer.py); its own tests pass
the time they mean."""
from datetime import datetime, timezone

import pytest

from app.services import year_end_offer


@pytest.fixture(autouse=True)
def _before_the_year_end_price(monkeypatch):
    monkeypatch.setattr(year_end_offer, "_now", lambda: datetime(2026, 12, 1, 12, tzinfo=timezone.utc))
