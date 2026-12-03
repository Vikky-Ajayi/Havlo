"""Pre-purchase / cart-abandonment email drip for StaleListings prospects.

Twelve emails, sent after the "Your Details" step is submitted without
checkout completing, counted from StaleListingProspect.contact_details_
submitted_at:

  1. 30 minutes   5. 4 days     9.  21 days
  2. 6 hours      6. 7 days     10. 30 days
  3. 24 hours     7. 10 days    11. 45 days
  4. 2 days       8. 14 days    12. 60 days

A prospect leaves the sequence permanently as soon as payment_status becomes
"completed" (they checked out) or unsubscribed_at is set (they clicked the
unsubscribe link in an email) — both checked fresh on every cycle, so a
late-arriving payment or unsubscribe always wins over an already-scheduled
send.

Per product decision, this only applies to prospects whose contact_details_
submitted_at is set after this feature shipped — no backfill of prospects
who already had contact details before then.

Alongside the email ladder, a separate SMS ladder runs Day 0 -> Day 120 every
4 days (see run_abandonment_sms_cycle below) — its own table
(StaleProspectAbandonmentSms), its own opt-out (sms_unsubscribed_at, not
unsubscribed_at), and a business-hours (8am-7pm Europe/London) send window.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.db.database import AsyncSessionLocal
from app.models.models import StaleListingProspect, StaleProspectAbandonmentEmail, StaleProspectAbandonmentSms
from app.services import ads_funnel, analyst_review, email_service, follow_up_pause, twilio_service
from app.services.scraper_base import run_scraper_loop
from app.services.stale_prospect_service import unlock_price_for, unsubscribe_token
from app.config import get_settings

logger = logging.getLogger(__name__)

# The homeowners ads_nurture.py emails instead (every ads channel's sellers but
# the analyst review's), so nobody gets both flows.
_ADS_NURTURED_SELLERS = tuple(s for s in ads_funnel.SELLER_SOURCES if s != "review_seller")

# (stage, delay-since-contact_details_submitted_at). Stage numbers are
# stored in StaleProspectAbandonmentEmail.stage and must never be reused
# for a different delay — they're the idempotency key alongside prospect_id.
ABANDONMENT_STAGES: tuple[tuple[int, timedelta], ...] = (
    (1, timedelta(minutes=30)),
    (2, timedelta(hours=6)),
    (3, timedelta(hours=24)),
    (4, timedelta(days=2)),
    (5, timedelta(days=4)),
    (6, timedelta(days=7)),
    (7, timedelta(days=10)),
    (8, timedelta(days=14)),
    (9, timedelta(days=21)),
    (10, timedelta(days=30)),
    (11, timedelta(days=45)),
    (12, timedelta(days=60)),
)

# How many prospects to poll per cycle, and how many actual sends to perform
# per cycle. Sends are capped independently and much lower than the poll
# limit so that a long outage (loop down for days) catches up gradually —
# one stage per prospect per cycle, never a burst of everything at once.
_POLL_LIMIT = 500
_MAX_SENDS_PER_CYCLE = 100


def build_unsubscribe_url(prospect_id: UUID) -> str:
    base = (get_settings().FRONTEND_URL or "https://www.heyhavlo.com").rstrip("/")
    if "localhost" in base or "127.0.0.1" in base:
        base = "https://www.heyhavlo.com"
    token = unsubscribe_token(str(prospect_id))
    return f"{base}/api/v1/stale-listings/prospects/unsubscribe?prospect_id={prospect_id}&token={token}"


async def run_abandonment_email_cycle() -> dict:
    if follow_up_pause.UNPAID_EMAILS_PAUSED:
        return {"candidates": 0, "sent": 0, "paused": True}
    # contact_details_submitted_at is DateTime(timezone=True) — comes back
    # from the DB tz-aware. datetime.utcnow() is naive, so subtracting it
    # from that column raised "can't subtract offset-naive and
    # offset-aware datetimes" on every single cycle (this loop has been
    # crash-looping since it shipped; no abandonment email has gone out).
    now = datetime.now(timezone.utc)
    sent = 0
    skipped_already_sent = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(StaleListingProspect)
            .where(
                StaleListingProspect.contact_details_submitted_at.is_not(None),
                StaleListingProspect.payment_status != "completed",
                StaleListingProspect.unsubscribed_at.is_(None),
                StaleListingProspect.audience == "owner",  # owner wording; agents not yet
                StaleListingProspect.contact_email.is_not(None),
                # Left "send me occasional tips" unticked (the analyst-review funnel).
                StaleListingProspect.marketing_opt_in.is_not(False),
                # Homeowners from the ads, /sell and Rightmove (/rm) pages get
                # their own flow (app/services/ads_nurture.py); the
                # analyst-review funnel's homeowners (review_seller) get this one.
                or_(
                    StaleListingProspect.lead_source.is_(None),
                    StaleListingProspect.lead_source.notin_(_ADS_NURTURED_SELLERS),
                ),
            )
            .order_by(StaleListingProspect.contact_details_submitted_at.asc())
            .limit(_POLL_LIMIT)
        )
        candidates = list(result.scalars().all())
        if not candidates:
            return {"candidates": 0, "sent": 0}

        candidate_ids = [c.id for c in candidates]
        sent_result = await db.execute(
            select(StaleProspectAbandonmentEmail.prospect_id, StaleProspectAbandonmentEmail.stage).where(
                StaleProspectAbandonmentEmail.prospect_id.in_(candidate_ids)
            )
        )
        sent_map: dict[UUID, set[int]] = {}
        for prospect_id, stage in sent_result.all():
            sent_map.setdefault(prospect_id, set()).add(stage)

    due: list[tuple[StaleListingProspect, int]] = []
    for prospect in candidates:
        if len(due) >= _MAX_SENDS_PER_CYCLE:
            break
        elapsed = now - prospect.contact_details_submitted_at
        already_sent = sent_map.get(prospect.id, set())
        # The latest stage that's due after the last one sent. Stages whose
        # time passed while the loop was down are skipped, never sent: once
        # one stage went per 5-minute cycle until caught up, so a lead could
        # get 8 emails in an hour. In normal running only one stage falls
        # due at a time, so this is just the next one.
        last_sent = max(already_sent, default=0)
        due_stages = [stage for stage, delay in ABANDONMENT_STAGES if stage > last_sent and elapsed >= delay]
        if due_stages:
            due.append((prospect, due_stages[-1]))

    # (prospect, stage) pairs. The SMS cycle below carries a third value;
    # unpacking three here crashed every cycle with an email due from
    # 19 Oct to 5 Nov 2026, so no drip email went out in that time (the
    # leads waiting then get only their latest due stage, above).
    for prospect, stage in due:
        try:
            delivered = await asyncio.to_thread(
                email_service.send_stale_prospect_abandonment_email_sync,
                to_email=prospect.contact_email,
                first_name=(prospect.contact_name or "").split(" ")[0] or "there",
                stage=stage,
                asking_price=prospect.asking_price,
                price=unlock_price_for(prospect),
                property_code=prospect.property_code,
                unsubscribe_url=build_unsubscribe_url(prospect.id),
                audience=prospect.audience,
                landing_path=analyst_review.funnel_path(prospect),
            )
        except Exception:
            logger.exception(
                "Abandonment email send raised for prospect=%s stage=%s", prospect.id, stage
            )
            continue

        if not delivered:
            logger.warning(
                "Abandonment email not delivered (Resend unconfigured or failed) "
                "for prospect=%s stage=%s — will retry next cycle.",
                prospect.id, stage,
            )
            continue

        async with AsyncSessionLocal() as db:
            db.add(StaleProspectAbandonmentEmail(prospect_id=prospect.id, stage=stage))
            try:
                await db.commit()
                sent += 1
            except IntegrityError:
                # Another cycle already recorded this (prospect, stage) —
                # the email may have just been double-sent in a narrow race,
                # but the record is what stops a third one next cycle.
                await db.rollback()
                skipped_already_sent += 1

    return {
        "candidates": len(candidates),
        "due": len(due),
        "sent": sent,
        "skipped_already_recorded": skipped_already_sent,
    }


async def start_abandonment_email_loop() -> None:
    """Started once from app startup (see app/main.py), alongside the other
    dedicated background loops. Polls every 5 minutes — frequent enough that
    the 30-minute first email goes out within a few minutes of being due,
    cheap enough to run indefinitely."""
    await run_scraper_loop(
        "stale-prospect-abandonment",
        run_abandonment_email_cycle,
        interval_hours=5 / 60,
        initial_delay_seconds=30,
    )


# Day 0 -> Day 120 SMS ladder, every 4 days (31 stages) — separate from the
# 12-stage email ladder above: own table (StaleProspectAbandonmentSms), own
# opt-out (sms_unsubscribed_at rather than unsubscribed_at), own channel.
# Links via ?code={property_code} rather than a token — the same param the
# manual "Enter Property ID" entry already uses (StaleProspectWizard.tsx
# reads token OR code) — deliberately NOT reissuing a fresh access token
# the way the letter-resend paths do, since that would invalidate the QR
# code on any physical letter already mailed to this prospect. property_code
# carries no less exposure than a reissued token would (both are already
# shown/printed to the prospect).
#
# Stage numbers ARE the day number (0, 4, 8, ... 120; prospects who started
# on the every-3 or every-2-days series carry on from their last stage + 4)
# — see twilio_service.next_abandonment_sms, the single source of truth for
# the cadence, and SMS_ABANDONMENT_MESSAGES for the copy.
_SMS_POLL_LIMIT = 500
_MAX_SMS_SENDS_PER_CYCLE = 100

# Business-hours send window, in the property market this targets — a text
# arriving at 2am reads very differently to one arriving at 2pm. A message
# that becomes "due" outside this window simply waits for the next 5-minute
# cycle that falls inside it; nothing is skipped or lost, just delayed.
_SMS_SEND_WINDOW_TZ = ZoneInfo("Europe/London")
_SMS_SEND_WINDOW_START_HOUR = 8   # 8am
_SMS_SEND_WINDOW_END_HOUR = 19    # 7pm (exclusive — last send opportunity is 18:59)


def _within_sms_send_window(now_utc: datetime) -> bool:
    local_hour = now_utc.astimezone(_SMS_SEND_WINDOW_TZ).hour
    return _SMS_SEND_WINDOW_START_HOUR <= local_hour < _SMS_SEND_WINDOW_END_HOUR


def _sms_link_host() -> str:
    """The site's bare host for texted links ("heyhavlo.com"): phones turn
    it into a link without the https://www., which only costs characters."""
    base = (get_settings().FRONTEND_URL or "https://www.heyhavlo.com").strip().rstrip("/")
    if "localhost" in base or "127.0.0.1" in base:
        base = "https://www.heyhavlo.com"
    host = base.split("://", 1)[-1]
    return host[4:] if host.startswith("www.") else host


def build_sms_assessment_url(property_code: str) -> str:
    """heyhavlo.com/a/<code>: redirects to the prospect's own assessment in
    the funnel they came from (stale_listings.open_assessment_short)."""
    return f"{_sms_link_host()}/a/{property_code}"


def build_sms_unsubscribe_url(property_code: str) -> str:
    """heyhavlo.com/u/<code>: stops the texts (sets sms_unsubscribed_at,
    not the email drip's unsubscribed_at). The property code alone is
    enough: all it can do is stop marketing texts to that number."""
    return f"{_sms_link_host()}/u/{property_code}"


async def run_abandonment_sms_cycle() -> dict:
    if follow_up_pause.UNPAID_TEXTS_PAUSED:
        return {"candidates": 0, "sent": 0, "paused": True}
    now = datetime.now(timezone.utc)
    sent = 0

    if not _within_sms_send_window(now):
        return {"candidates": 0, "sent": 0, "skipped_outside_send_window": True}

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(StaleListingProspect)
            .where(
                StaleListingProspect.contact_details_submitted_at.is_not(None),
                StaleListingProspect.payment_status != "completed",
                StaleListingProspect.sms_unsubscribed_at.is_(None),
                StaleListingProspect.sms_stopped_at.is_(None),
                StaleListingProspect.marketing_opt_in.is_not(False),
                StaleListingProspect.audience == "owner",  # owner wording; agents not yet
                StaleListingProspect.contact_phone.is_not(None),
                # Invited promo-code customers (/assess/promo) get no reminders.
                or_(
                    StaleListingProspect.lead_source.is_(None),
                    StaleListingProspect.lead_source.notin_(ads_funnel.NO_FOLLOW_UP_SOURCES),
                ),
            )
            .order_by(StaleListingProspect.contact_details_submitted_at.asc())
            .limit(_SMS_POLL_LIMIT)
        )
        candidates = list(result.scalars().all())
        if not candidates:
            return {"candidates": 0, "sent": 0}

        candidate_ids = [c.id for c in candidates]
        sent_result = await db.execute(
            select(
                StaleProspectAbandonmentSms.prospect_id,
                StaleProspectAbandonmentSms.stage,
                StaleProspectAbandonmentSms.sent_at,
            ).where(StaleProspectAbandonmentSms.prospect_id.in_(candidate_ids))
        )
        sent_map: dict[UUID, set[int]] = {}
        last_sent: dict[UUID, datetime] = {}
        for prospect_id, stage, sent_at in sent_result.all():
            sent_map.setdefault(prospect_id, set()).add(stage)
            if sent_at is not None and (prospect_id not in last_sent or sent_at > last_sent[prospect_id]):
                last_sent[prospect_id] = sent_at

    due: list[tuple[StaleListingProspect, int, int]] = []
    for prospect in candidates:
        if len(due) >= _MAX_SMS_SENDS_PER_CYCLE:
            break
        # The first text straight away, then each 4 days after the last one
        # sent, in order (twilio_service.next_abandonment_sms). Counting from
        # the last send means a gap (the loop down, overnight) never bursts.
        planned = twilio_service.next_abandonment_sms(
            sent_map.get(prospect.id, set()), last_sent.get(prospect.id), now
        )
        if planned:
            due.append((prospect, *planned))

    stopped = 0
    for prospect, stage, message in due:
        e164 = twilio_service.normalize_to_e164(prospect.contact_phone or "")
        preview_url = build_sms_assessment_url(prospect.property_code)
        unsubscribe_url = build_sms_unsubscribe_url(prospect.property_code)

        # Numbers that can't take a text are charged for anyway, so stop
        # them before sending: anything invalid, a landline or made up, and
        # numbers whose earlier texts Twilio reports failed for good.
        problem = twilio_service.sms_number_problem(e164) if e164 else "not a valid phone number"
        if problem is None and message > 0:
            problem = await asyncio.to_thread(twilio_service.last_sms_failure, e164)
        if problem:
            async with AsyncSessionLocal() as db:
                fresh = await db.get(StaleListingProspect, prospect.id)
                if fresh and fresh.sms_stopped_at is None:
                    fresh.sms_stopped_at = now
                    fresh.sms_stopped_reason = problem[:120]
                    await db.commit()
            logger.info("Abandonment SMS stopped for prospect=%s (%r): %s", prospect.id, prospect.contact_phone, problem)
            stopped += 1
            continue

        try:
            delivered = await asyncio.to_thread(
                twilio_service.send_stale_prospect_abandonment_sms,
                e164,
                message,
                preview_url,
                unsubscribe_url,
            )
        except Exception:
            logger.exception("Abandonment SMS send raised for prospect=%s stage=%s", prospect.id, stage)
            continue

        if not delivered and getattr(delivered, "permanent", False):
            # Refused for good (invalid number, STOP...): stop the series
            # rather than be refused, and charged, again every cycle.
            async with AsyncSessionLocal() as db:
                fresh = await db.get(StaleListingProspect, prospect.id)
                if fresh and fresh.sms_stopped_at is None:
                    fresh.sms_stopped_at = now
                    fresh.sms_stopped_reason = f"refused by Twilio ({getattr(delivered, 'error_code', '')})"[:120]
                    await db.commit()
            stopped += 1
            continue
        if not delivered:
            # Twilio unconfigured or a passing error - leave this stage
            # unrecorded so it retries next cycle, same as the email cycle.
            async with AsyncSessionLocal() as db:
                fresh = await db.get(StaleListingProspect, prospect.id)
                if fresh:
                    fresh.last_error = f"Abandonment SMS (day {stage}) not delivered — Twilio unconfigured or rejected the message"
                    await db.commit()
            continue

        async with AsyncSessionLocal() as db:
            db.add(StaleProspectAbandonmentSms(prospect_id=prospect.id, stage=stage))
            try:
                await db.commit()
                sent += 1
            except IntegrityError:
                # Another cycle already recorded this (prospect, stage).
                await db.rollback()

    return {"candidates": len(candidates), "due": len(due), "sent": sent, "stopped": stopped}


async def start_abandonment_sms_loop() -> None:
    """Started once from app startup (see app/main.py), alongside the email
    loop. Same 5-minute polling cadence — frequent enough that a message
    goes out within minutes of both being due AND the send window opening."""
    await run_scraper_loop(
        "stale-prospect-abandonment-sms",
        run_abandonment_sms_cycle,
        interval_hours=5 / 60,
        initial_delay_seconds=45,
    )
