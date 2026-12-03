"""The £29 year-end flow (Dec 2026): 12 emails and 4 texts, on fixed dates, to
sellers who gave their details for the free pre-assessment and haven't paid.
Wording word for word from the marketing team's two documents, in
year_end_content/flow.json. The price itself is year_end_offer.py.

Nothing goes out while LIVE is False, and no texts while TEXTS_LIVE is False.
The emails went live on 3 December 2026: email 1 that day, emails 2-6 each
one slot earlier (Mon/Wed/Fri), emails 7-12 on their original dates, as their
wording is tied to them. The texts are held.

Who: homeowners in the UK, once per person (their latest property), at least
MIN_AGE after giving their details. Left out, for the person and not just the
listing: anyone who has paid for any report, unsubscribed from our emails,
left the tips box unticked, told us the property sold, or has an internal
address; invited promo-code customers (ads_funnel.NO_FOLLOW_UP_SOURCES); and
for texts, anyone who opted out of texts or whose number can't take them.

Each send is claimed first (YearEndSend, unique per person, channel and
stage), so nothing goes twice. One that doesn't go on its day is skipped, not
sent late.

Links go to /assess/campaign and carry utm_campaign=year_end_29, so these
sales count apart from the ads in our console. The page has /assess/seller's
Meta tracking (meta_capi.LEAD_SOURCES); in Meta its events are told apart by
the page address.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.db.database import AsyncSessionLocal
from app.models.models import StaleListingProspect, YearEndSend
from app.services import ads_funnel, ads_nurture, analyst_review, attribution, email_service, twilio_service
from app.services import stale_prospect_service as sps
from app.services.listing_monitor import short_address
from app.services.stale_prospect_abandonment import (
    _sms_link_host,
    build_sms_unsubscribe_url,
    build_unsubscribe_url,
)
from app.services.year_end_offer import ENDS_AT, UK

logger = logging.getLogger(__name__)

LIVE = True
TEXTS_LIVE = False

CAMPAIGN = "year_end_29"
FROM_NAME = "Dozie at Havlo"
EMAIL_TIME = time(10, 0)
EMAIL_LATEST = time(18, 0)  # the latest an email that didn't go at 10:00 still goes
TEXT_LATE = timedelta(hours=4)
TEXT_LATEST = time(20, 0)
MIN_AGE = timedelta(hours=24)
_MAX_SENDS_PER_CYCLE = 100
_CONTENT = Path(__file__).resolve().parent / "year_end_content" / "flow.json"


@lru_cache(maxsize=1)
def content() -> dict[str, list[dict[str, Any]]]:
    return json.loads(_CONTENT.read_text(encoding="utf-8"))


def entry(channel: str, stage: int) -> dict[str, Any]:
    return next(e for e in content()["emails" if channel == "email" else "texts"] if e["stage"] == stage)


def due_now(now: datetime) -> list[tuple[str, int]]:
    """The (channel, stage) to send at this moment."""
    local = now.astimezone(UK)
    if local >= ENDS_AT:
        return []
    due: list[tuple[str, int]] = []
    for e in content()["emails"]:
        if local.date() == date.fromisoformat(e["date"]) and EMAIL_TIME <= local.time() < EMAIL_LATEST:
            due.append(("email", e["stage"]))
    for e in content()["texts"]:
        if local.date() != date.fromisoformat(e["date"]):
            continue
        start = datetime.combine(local.date(), time.fromisoformat(e["time"]), tzinfo=UK)
        end = min(start + TEXT_LATE, datetime.combine(local.date(), TEXT_LATEST, tzinfo=UK))
        if start <= local < end:
            due.append(("sms", e["stage"]))
    return due


def _email(row: Any) -> str:
    email = (row.contact_email or "").strip().lower()
    return email if "@" in email else ""


def _phone(row: Any) -> str:
    return twilio_service.normalize_to_e164(row.contact_phone or "")


def pick(rows: Iterable[Any], channel: str, now: datetime) -> list[Any]:
    """Who gets a message on this channel now: one row per person. `rows` is
    every prospect with contact details, paid ones included."""
    rows = list(rows)
    paid_emails, paid_phones, no_email, no_text = set(), set(), set(), set()
    for r in rows:
        email, phone = _email(r), _phone(r)
        if r.payment_status == "completed":
            paid_emails.add(email)
            paid_phones.add(phone)
        if r.unsubscribed_at is not None or r.marketing_opt_in is False:
            no_email.add(email)
        if r.sms_unsubscribed_at is not None or r.sms_stopped_at is not None:
            no_text.add(phone)
    out: list[Any] = []
    seen: set[str] = set()
    newest = [r for r in rows if r.contact_details_submitted_at is not None]
    for r in sorted(newest, key=lambda r: r.contact_details_submitted_at, reverse=True):
        email, phone = _email(r), _phone(r)
        if not email or r.audience != "owner" or (r.country or "UK") != "UK" or r.payment_status == "completed":
            continue
        if r.property_closed_at is not None or r.lead_source in ads_funnel.NO_FOLLOW_UP_SOURCES:
            continue
        if now - r.contact_details_submitted_at < MIN_AGE or attribution.internal_email(email):
            continue
        if email in paid_emails or email in no_email or (phone and phone in paid_phones):
            continue
        if channel == "sms" and (not phone or phone in no_text):
            continue
        key = phone if channel == "sms" else email
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def contact_key(row: Any, channel: str) -> str:
    return hashlib.sha256((_phone(row) if channel == "sms" else _email(row)).encode()).hexdigest()


def checkout_path(row: Any) -> str:
    """Where their link opens, at Payment: /assess/campaign, kept apart from the
    ads page. The expert-reviewed reports (/review, /offer) keep their own page,
    which says the report comes later."""
    if row.lead_source not in analyst_review.HOLD_PERIODS:
        return "/assess/campaign"
    if row.lead_source in ads_funnel.NURTURED_LEAD_SOURCES:
        return ads_nurture.landing_path(ads_funnel.channel_of(row.lead_source), row.audience)
    return analyst_review.funnel_path(row)


def checkout_url(row: Any) -> str:
    return f"{ads_nurture._public_base()}{checkout_path(row)}?token={ads_nurture.nurture_access_token(row.id)}&step=payment"


def text_checkout_redirect(row: Any, base: str) -> str:
    """Where heyhavlo.com/r/<code> goes (stale_listings.open_year_end_checkout)."""
    url = f"{base}{checkout_path(row)}?code={row.property_code}&step=payment"
    return attribution.tag_url(url, source="sms", campaign=CAMPAIGN)


def render_email(row: Any, stage: int) -> dict[str, Any]:
    """Keyword arguments for email_service.send_year_end_email_sync."""
    e = entry("email", stage)
    name = (row.contact_name or "").strip().split(" ")[0] or "there"
    address = short_address(row.property_address)

    def fill(value: str) -> str:
        return value.replace("{{first_name}}", name).replace("{{property_address}}", address)

    def blocks(items: list[dict[str, Any]]) -> list[dict[str, str]]:
        return [{"kind": b["kind"], "text": fill(b["text"]), "lead": fill(b.get("lead", ""))} for b in items]

    return {
        "first_name": name, "subject": fill(e["subject"]), "preview": fill(e["preview"]), "blocks": blocks(e["blocks"]),
        "button": e["button"], "after": blocks(e["after"]), "checkout_url": checkout_url(row),
        "unsubscribe_url": build_unsubscribe_url(row.id), "from_name": FROM_NAME,
        "utm_campaign": CAMPAIGN, "utm_content": f"email_{stage}",
    }


def render_text(row: Any, stage: int) -> str:
    """Sent from "Havlo", which can't take a STOP reply, so the opt-out is the
    texts' usual link, as the document says to do."""
    text = entry("sms", stage)["text"]
    name = (row.contact_name or "").strip().split(" ")[0]
    if name:
        text = text.replace("{{first_name}}", name)
    else:
        for tagged, without in ((" {{first_name}}, it's", ", it's"), (", {{first_name}}.", "."), ("{{first_name}}, d", "D")):
            text = text.replace(tagged, without)
    text = text.replace("{{short_link}}", f"{_sms_link_host()}/r/{row.property_code}")
    return text.replace("STOP to opt out", f"Stop: {build_sms_unsubscribe_url(row.property_code)}")


async def _claim(row: Any, channel: str, stage: int) -> UUID | None:
    """Record the send before making it, start the £29 price and allow the
    link in. None if it has gone already, or they've just paid or opted out."""
    async with AsyncSessionLocal() as db:
        fresh = await db.get(StaleListingProspect, row.id)
        if fresh is None or fresh.payment_status == "completed" or fresh.unsubscribed_at is not None:
            return None
        if channel == "sms" and fresh.sms_unsubscribed_at is not None:
            return None
        send = YearEndSend(prospect_id=fresh.id, channel=channel, stage=stage, contact_hash=contact_key(row, channel))
        db.add(send)
        if fresh.year_end_offer_at is None:
            fresh.year_end_offer_at = datetime.now(timezone.utc)
        token_hash = sps.hash_access_token(ads_nurture.nurture_access_token(fresh.id))
        if token_hash not in (fresh.qr_token_hashes or []):
            fresh.qr_token_hashes = [*(fresh.qr_token_hashes or []), token_hash]
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return None
        return send.id


async def _unclaim(send_id: UUID) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(delete(YearEndSend).where(YearEndSend.id == send_id))
        await db.commit()


async def _stop_texts(row: Any, reason: str) -> None:
    async with AsyncSessionLocal() as db:
        fresh = await db.get(StaleListingProspect, row.id)
        if fresh is not None and fresh.sms_stopped_at is None:
            fresh.sms_stopped_at = datetime.now(timezone.utc)
            fresh.sms_stopped_reason = reason[:120]
            await db.commit()


async def _send_text(row: Any, stage: int) -> bool:
    """True when it's dealt with: sent, or never will be."""
    e164 = _phone(row)
    problem = twilio_service.sms_number_problem(e164) or await asyncio.to_thread(twilio_service.last_sms_failure, e164)
    if problem:
        await _stop_texts(row, problem)
        return True
    result = await asyncio.to_thread(twilio_service.send_year_end_sms, e164, render_text(row, stage))
    if not result and result.permanent:
        await _stop_texts(row, f"refused by Twilio ({result.error_code})")
        return True
    return bool(result)


async def run_year_end_cycle() -> dict[str, Any]:
    if not LIVE:
        return {"live": False, "sent": 0}
    now = datetime.now(timezone.utc)
    due = [d for d in due_now(now) if d[0] == "email" or TEXTS_LIVE]
    if not due:
        return {"due": [], "sent": 0}
    async with AsyncSessionLocal() as db:
        P = StaleListingProspect
        # Only what's needed: the reports on these rows are large.
        rows = list((await db.execute(
            select(P.id, P.contact_name, P.contact_email, P.contact_phone, P.contact_details_submitted_at,
                   P.payment_status, P.unsubscribed_at, P.sms_unsubscribed_at, P.sms_stopped_at, P.marketing_opt_in,
                   P.audience, P.country, P.lead_source, P.property_code, P.property_address, P.property_closed_at)
            .where(P.contact_email.is_not(None))
        )).all())
        gone = {tuple(g) for g in (await db.execute(
            select(YearEndSend.channel, YearEndSend.stage, YearEndSend.contact_hash)
        )).all()}
    sent = 0
    for channel, stage in due:
        for row in pick(rows, channel, now):
            if sent >= _MAX_SENDS_PER_CYCLE:
                break
            if (channel, stage, contact_key(row, channel)) in gone:
                continue
            send_id = await _claim(row, channel, stage)
            if send_id is None:
                continue
            try:
                if channel == "email":
                    done = await asyncio.to_thread(
                        email_service.send_year_end_email_sync, to_email=row.contact_email, **render_email(row, stage))
                else:
                    done = await _send_text(row, stage)
            except Exception:  # noqa: BLE001
                logger.exception("Year-end %s %s raised for prospect=%s", channel, stage, row.id)
                done = False
            if done:
                sent += 1
            else:
                await _unclaim(send_id)  # tried again next cycle, today only
    return {"due": due, "sent": sent}
