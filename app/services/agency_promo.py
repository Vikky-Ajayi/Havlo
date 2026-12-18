"""Promo codes for estate agencies (Dec 2026).

Made in the console's "Promo codes" tab (/dashboard/stale-prospects): each
code carries the agency's name (FINE & COUNTRY -> FINE001, FINE002, ...) and
unlocks a set number of full reports free. Every unlock counts one use, and
the code stops working when they're all used. Checked at checkout alongside
the house code (STALE_PROSPECT_PROMO_CODE, AUDIT001), and like it the report
is recorded as payment_method "promo", with the code on the prospect.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.models import AgencyPromoCode

CODE_RE = re.compile(r"^[A-Z0-9]{3,30}$")

# Why a known code was refused, as the checkout page shows it.
REFUSED = {
    "used_up": "This code has been used for all of its reports. Please contact the agency that gave it to you.",
    "inactive": "This code is no longer active. Please contact the agency that gave it to you.",
}


def normalize(code: str | None) -> str:
    return re.sub(r"\s+", "", (code or "")).upper()


def prefix_for(agency_name: str) -> str:
    """The letters a code starts with: the agency's first word (with the
    second too when the first is very short), at most 8 characters."""
    words = re.findall(r"[A-Z0-9]+", (agency_name or "").upper())
    if not words:
        return "AGENCY"
    first = words[0]
    if len(first) < 3 and len(words) > 1:
        first += words[1]
    return first[:8]


async def suggest_code(db: AsyncSession, agency_name: str) -> str:
    """The next free code for this agency: its prefix and a 3-digit number."""
    prefix = prefix_for(agency_name)
    rows = (await db.execute(select(AgencyPromoCode.code).where(AgencyPromoCode.code.like(f"{prefix}%")))).scalars().all()
    taken = {c.upper() for c in rows} | {normalize(get_settings().STALE_PROSPECT_PROMO_CODE)}
    numbers = [int(m.group(1)) for c in taken if (m := re.fullmatch(rf"{re.escape(prefix)}(\d+)", c))]
    n = max(numbers, default=0) + 1
    while f"{prefix}{n:03d}" in taken:
        n += 1
    return f"{prefix}{n:03d}"


async def redeem(db: AsyncSession, code: str | None) -> str | None:
    """Use one report on this code. "ok" when it's used (the caller commits),
    "used_up" or "inactive" when the code exists but can't be used, None when
    it isn't an agency code. The count only goes up while uses are left, in
    one statement, so two checkouts at once can't go over."""
    code = normalize(code)
    if not CODE_RE.match(code):
        return None
    used = await db.execute(
        update(AgencyPromoCode)
        .where(AgencyPromoCode.code == code, AgencyPromoCode.active.is_(True),
               AgencyPromoCode.used_count < AgencyPromoCode.max_uses)
        .values(used_count=AgencyPromoCode.used_count + 1, last_used_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )
    if used.rowcount:
        return "ok"
    row = (await db.execute(select(AgencyPromoCode).where(AgencyPromoCode.code == code))).scalar_one_or_none()
    if row is None:
        return None
    return "inactive" if not row.active else "used_up"
