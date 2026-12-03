"""The £29 full-report price (Dec 2026): everywhere the report is sold, for
everyone who hasn't bought, from Thursday 3 December until the end of 31
December 2026, UK time. Then sellers sent the year-end emails and texts
(year_end_flow.py, which promise it) pay £49; every other page goes back to
its usual price.

havlo_frontend/src/lib/yearEnd.ts mirrors the dates and price for pages shown
before there's a lead: keep the two in step.

Kept free of app imports: stale_prospect_service.unlock_price_for uses it.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
PRICE = 29.0
AFTER_PRICE = 49.0
STARTS_AT = datetime(2026, 12, 3, tzinfo=UK)
ENDS_AT = datetime(2027, 1, 1, tzinfo=UK)
# A payment started before midnight can be confirmed after it: that sale is
# still shown, and told to Meta, as the £29 they paid.
_CONFIRM_GRACE = timedelta(hours=1)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def started() -> bool:
    return _now() >= STARTS_AT


def today(usual: float, now: datetime | None = None) -> float:
    """Today's price for something usually sold at `usual`."""
    return min(PRICE, usual) if STARTS_AT <= (now or _now()) < ENDS_AT else usual


def price(row: Any, usual: float, now: datetime | None = None) -> float:
    """What this lead or agency pays, or paid. `usual` is its price without
    the offer."""
    if getattr(row, "payment_status", None) == "completed":
        paid_at = getattr(row, "unlocked_at", None)
        if not isinstance(paid_at, datetime):
            return usual
        at = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
        if STARTS_AT <= at < ENDS_AT + _CONFIRM_GRACE:
            return min(PRICE, usual)
    else:
        at = now or _now()
        if at < ENDS_AT:
            return today(usual, at)
    sent_the_offer = isinstance(getattr(row, "year_end_offer_at", None), datetime)
    return AFTER_PRICE if sent_the_offer and at >= ENDS_AT else usual
