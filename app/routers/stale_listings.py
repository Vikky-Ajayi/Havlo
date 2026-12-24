"""Stale Listings — public property assessment with SumUp payment and AI report."""
from __future__ import annotations

import csv
import hmac
import io
import json
import os
import asyncio
import logging
import random
import re
import string
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db
from app.dependencies import get_current_user, require_admin
from app.models.models import (
    AdsUrlReminderLead,
    AgencyPromoCode,
    StaleAgentAccount,
    StaleListingAssessment,
    StaleListingDiscoveryRun,
    StaleListingMonitor,
    StaleListingMonitorEvent,
    StaleListingProspect,
    StaleProspectAbandonmentEmail,
    StaleProspectAbandonmentSms,
    StaleProspectPostPurchaseEmail,
    User,
)
from app.schemas.schemas import (
    AdsReminderLeadResponse,
    AdsReminderRequest,
    AdsStartRequest,
    AdsStartResponse,
    AgentConsoleItem,
    AgentConsoleListResponse,
    AgentLookupRequest,
    AgentOpenPropertyRequest,
    AgentLetterVersionsRequest,
    AgentTokenRequest,
    AgentTokenResponse,
    LetterVersionsRequest,
    MonitorChecklistRequest,
    MonitorTokenRequest,
    ProspectMonitorLinkRequest,
    ProspectNextStepsCheckoutRequest,
    ProspectReportFiguresRequest,
    AgentOpenPropertyResponse,
    AgentPortfolioProperty,
    AgentPortfolioResponse,
    AgencyPricingRequest,
    StaleProspectAbandonedItem,
    StaleProspectAbandonedResponse,
    StaleProspectReleaseReportResponse,
    StaleProspectAdminCreateRequest,
    StaleProspectAdminCreateResponse,
    StaleProspectCheckoutRequest,
    StaleProspectCheckoutResponse,
    StaleProspectConfirmRequest,
    StaleProspectConfirmResponse,
    StaleProspectConsoleAddressEditRequest,
    StaleProspectConsoleDeleteRequest,
    StaleProspectConsoleDeleteResponse,
    StaleProspectConsoleDetail,
    StaleProspectConsoleEditRequest,
    StaleProspectConsoleListItem,
    StaleProspectConsoleListResponse,
    StaleProspectConsoleTreatedRequest,
    StaleProspectDetailsRequest,
    StaleProspectDetailsResponse,
    StaleProspectDiscoveryRunRequest,
    StaleProspectDiscoveryRunResponse,
    StaleProspectLettersZipRequest,
    StaleProspectLookupRequest,
    StaleProspectPreviewResponse,
    StaleProspectReportResponse,
    StaleProspectSoldComparablesResponse,
    StaleProspectUsScanRequest,
    StaleListingAdminFinalizeRequest,
    StaleListingAdminItem,
    StaleListingListingSnapshot,
    StaleListingPromoVerifyRequest,
    StaleListingPromoVerifyResponse,
    StaleListingReportData,
    StaleListingReportResponse,
    StaleListingSubmitRequest,
    StaleListingSubmitResponse,
)
from app.services import email_service, google_sheets, sumup_service
from app.services import us_stale_discovery, zillow_scraper
from app.services.listing_scraper import detect_listing_platform, scrape_single_listing
from app.services.product_access import decode_stale_review_session
from app.services import agent_campaign, agent_report, agent_report_pdf, listing_monitor, land_registry
from app.services import ads_funnel, ads_nurture, agency_promo, analyst_review, attribution, funnel_paths, report_owner_figures, report_v2_pdf, year_end_offer
from app.services import stale_prospect_addons as addons_service
from app.services.stale_prospect_service import (
    address_with_full_postcode,
    cached_sold_comparables,
    refresh_sold_comparables,
    refresh_sold_comparables_in_background,
    create_access_token,
    create_prospect_from_listing_snapshot,
    current_report_json,
    PAID_READY_KEY,
    expand_report_in_background,
    extract_price,
    generate_full_report_pdf,
    generate_letter_pdf,
    hash_access_token,
    record_qr_token,
    is_report_expanded,
    same_rightmove_listing,
    normalize_property_code,
    parse_listed_date,
    serialize_preview,
    serialize_report,
    send_prospect_letter_to_admin,
    snapshot_from_scrape,
    verify_sms_unsubscribe_short_token,
    REPORT_PENDING,
    report_status,
    unlock_price_for,
    verify_unsubscribe_token,
)
from app.services.stale_listing_discovery import (
    KNOWN_LOCATIONS,
    DiscoveryParams,
    build_letters_zip_for_run,
    ensure_letter_pdf_path,
    is_target_property_type,
    merged_letters_pdf_path,
    run_bulk_csv_upload,
    run_discovery,
    serialize_discovery_run,
)
from app.services.sumup_service import SumUpError

logger = logging.getLogger(__name__)

SL_PACKAGES: dict[str, dict] = {
    # The single flagship offering as of the pricing-section redesign — the
    # /stale-listings/seller marketing page and the /stale-listings/plan
    # checkout step both now sell only this. quick_insight and
    # professional_review are kept below (never offered by either page
    # anymore) purely so existing historical orders still resolve a package
    # name/amount correctly — do not remove them. free_trial_assessment is
    # likewise kept only for historical orders: agents now pay
    # listing_recovery_assessment for every assessment, and /submit refuses
    # new free-trial orders. The two live packages charge the same flat £99
    # as prospect_unlock_price (£49 until Nov 2026; an order's SumUp
    # checkout keeps the amount it was created with).
    "property_sale_assessment":      {"name": "Havlo Property Sale Assessment", "amount": 99.00,   "currency": "GBP"},
    "quick_insight":                 {"name": "Quick Insight",                 "amount": 79.99,   "currency": "GBP"},
    "professional_review":           {"name": "Professional Review",           "amount": 299.99,  "currency": "GBP"},
    "premium_strategy":              {"name": "Premium Strategy",              "amount": 1499.99, "currency": "GBP"},
    "listing_recovery_assessment":   {"name": "Listing Recovery Assessment",   "amount": 99.00,   "currency": "GBP"},
    "free_trial_assessment":         {"name": "Free Trial Assessment",         "amount": 0.00,    "currency": "GBP"},
}


def _stale_prospect_checkout_amount(prospect: StaleListingProspect) -> float:
    """Full-report checkout price for a prospect: £99, or the £49 locked in
    for leads already in the funnel when the price rose (£29 during the
    year-end offer). See
    unlock_price_for, which this delegates to.
    """
    return unlock_price_for(prospect)

public_router = APIRouter(prefix="/stale-listings", tags=["Stale Listings"])
admin_router = APIRouter(prefix="/stale-listings", tags=["Stale Listings Admin"])
# No prefix at all (mounted directly on `app` in main.py, not under
# API_PREFIX) — exclusively for links that have to fit inside an SMS.
# heyhavlo.com/u/<code>?t=<token> versus .../api/v1/stale-listings/
# prospects/unsubscribe-sms?prospect_id=<uuid>&token=<32 chars> is the
# difference between ~35 characters and 140+ eaten out of a 160-char
# segment before the message body even starts.
short_router = APIRouter(tags=["Stale Listings — short links"])


def _review_preview_session(authorization: str | None) -> dict[str, str] | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    try:
        return decode_stale_review_session(token.strip())
    except ValueError:
        return None


def _generate_reference() -> str:
    chars = string.ascii_uppercase + string.digits
    suffix = "".join(random.choices(chars, k=6))
    return f"SL-{suffix}"


def _snapshot_from_listing(listing: dict | None, listing_url: str = "") -> dict[str, str]:
    raw = listing or {}
    images = raw.get("images") or []
    first_image = raw.get("image") or (images[0] if isinstance(images, list) and images else "")
    return {
        "title": str(raw.get("title") or ""),
        "address": str(raw.get("address") or raw.get("title") or ""),
        "price": str(raw.get("price") or ""),
        "image": str(first_image or ""),
        "bedrooms": str(raw.get("bedrooms") or ""),
        "bathrooms": str(raw.get("bathrooms") or ""),
        "property_type": str(raw.get("property_type") or ""),
        "platform": str(raw.get("platform") or detect_listing_platform(listing_url or "")),
    }


def _snapshot_has_content(snapshot: dict[str, str]) -> bool:
    return any(
        str(snapshot.get(field) or "").strip()
        for field in ("address", "price", "image", "bedrooms", "bathrooms", "property_type", "platform")
    )


def _load_snapshot(raw_json: str | None) -> dict[str, str]:
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _fallback_snapshot(
    listing_url: str,
    property_address: str = "",
    image_url: str = "",
) -> dict[str, str]:
    return {
        "title": "",
        "address": str(property_address or ""),
        "price": "",
        "image": str(image_url or ""),
        "bedrooms": "",
        "bathrooms": "",
        "property_type": "",
        "platform": detect_listing_platform(listing_url or ""),
    }


async def _generate_and_save_report(
    assessment_id: str,
    package: str,
    questions_data: dict,
    property_address: str,
    listing_url: str,
    first_name: str = "",
    last_name: str = "",
    email: str = "",
    reference: str = "",
    mark_in_review_on_success: bool = False,
    trigger_agent_review_email: bool = True,
) -> None:
    from app.db.database import AsyncSessionLocal
    from app.services.groq_service import generate_stale_listing_report

    # Scrape listing image if a URL was provided
    image_url = ""
    if listing_url:
        try:
            scraped = await scrape_single_listing(listing_url)
            image_url = scraped.get("image") or (scraped.get("images") or [""])[0]
            snapshot = _snapshot_from_listing(scraped, listing_url)
            logger.info("Scraped image for %s: %s", assessment_id, image_url)
        except Exception as scrape_exc:
            logger.warning("Image scrape failed for %s: %s", assessment_id, scrape_exc)
            snapshot = _fallback_snapshot(listing_url, property_address, image_url)
    else:
        snapshot = {}

    try:
        review_url = ""
        report_dict = await generate_stale_listing_report(
            package=package,
            questions_data=questions_data,
            property_address=property_address or "",
            listing_url=listing_url or "",
            listing_snapshot=snapshot,
        )
        report_json = json.dumps(report_dict)
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(StaleListingAssessment).where(
                    StaleListingAssessment.id == uuid.UUID(assessment_id)
                )
            )
            assessment = result.scalar_one_or_none()
            if assessment:
                assessment.ai_report_json = report_json
                assessment.ai_report_generated_at = datetime.utcnow()
                if image_url:
                    assessment.listing_image_url = image_url
                if _snapshot_has_content(snapshot):
                    assessment.listing_snapshot_json = json.dumps(snapshot, ensure_ascii=False)
                    if not assessment.property_address and snapshot.get("address"):
                        assessment.property_address = snapshot["address"]
                if mark_in_review_on_success and assessment.report_status == "pending":
                    assessment.report_status = "in_review"
                review_recipient = (get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
                review_url = ""
                if trigger_agent_review_email and review_recipient:
                    from app.services.stale_review_access import issue_stale_review_magic_link

                    review_url = await issue_stale_review_magic_link(
                        db,
                        recipient_email=review_recipient,
                        assessment_id=str(assessment.id),
                        reference=assessment.reference,
                    )
                await db.commit()
                logger.info("AI report saved for assessment %s", assessment_id)

        if trigger_agent_review_email:
            # Notify the agent that a new report needs review
            try:
                from app.services.email_service import send_stale_listing_agent_notification_sync
                import asyncio
                await asyncio.to_thread(
                    send_stale_listing_agent_notification_sync,
                    first_name,
                    last_name,
                    email,
                    reference,
                    package,
                    property_address or "",
                    listing_url or "",
                    review_url,
                )
            except Exception as email_exc:
                logger.warning("Agent notification email failed for %s: %s", assessment_id, email_exc)

    except Exception as exc:
        logger.error("AI report generation failed for %s: %s", assessment_id, exc)


async def _backfill_listing_snapshot(
    assessment_id: str,
    listing_url: str,
) -> None:
    from app.db.database import AsyncSessionLocal

    if not listing_url:
        return

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(StaleListingAssessment).where(
                StaleListingAssessment.id == uuid.UUID(assessment_id)
            )
        )
        assessment = result.scalar_one_or_none()
        if not assessment:
            return

        try:
            scraped = await scrape_single_listing(listing_url)
            snapshot = _snapshot_from_listing(scraped, listing_url)
        except Exception as exc:
            logger.warning("Deferred listing snapshot scrape failed for %s: %s", assessment_id, exc)
            snapshot = _fallback_snapshot(
                listing_url,
                property_address=assessment.property_address or "",
                image_url=assessment.listing_image_url or "",
            )

        if not _snapshot_has_content(snapshot):
            return

        try:
            assessment.listing_snapshot_json = json.dumps(snapshot, ensure_ascii=False)
            if snapshot.get("image") and not assessment.listing_image_url:
                assessment.listing_image_url = snapshot["image"]
            if snapshot.get("address") and not assessment.property_address:
                assessment.property_address = snapshot["address"]
            await db.commit()
        except Exception as exc:
            logger.warning("Deferred listing snapshot backfill failed for %s: %s", assessment_id, exc)


def _promo_code_valid(package: str, code: str | None) -> bool:
    """Check a submitted promo code against the configured value for a package."""
    if package != "listing_recovery_assessment":
        return False
    configured = get_settings().LISTING_RECOVERY_PROMO_CODE.strip()
    submitted = (code or "").strip()
    if not configured or not submitted:
        return False
    return submitted.upper() == configured.upper()


def _stale_prospect_promo_valid(code: str | None) -> bool:
    """Check a submitted promo code for the automated stale-prospect unlock.

    Separate from `_promo_code_valid` above (that one only applies to the
    older "listing_recovery_assessment" submit form) — this is a distinct
    100%-off code for the QR-code / property-code report unlock flow, mainly
    so we can pull up any listing's full report for review without paying.
    """
    configured = get_settings().STALE_PROSPECT_PROMO_CODE.strip()
    submitted = (code or "").strip()
    if not configured or not submitted:
        return False
    return submitted.upper() == configured.upper()


@public_router.post(
    "/verify-promo",
    response_model=StaleListingPromoVerifyResponse,
)
async def verify_stale_listing_promo(
    payload: StaleListingPromoVerifyRequest,
) -> StaleListingPromoVerifyResponse:
    """Verify a promo code for a stale listing package without submitting."""
    if _promo_code_valid(payload.package, payload.code):
        return StaleListingPromoVerifyResponse(valid=True, message="Promo code applied — this plan is now free.")
    return StaleListingPromoVerifyResponse(valid=False, message="That promo code is not valid.")


@public_router.post(
    "/submit",
    response_model=StaleListingSubmitResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_stale_listing(
    payload: StaleListingSubmitRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleListingSubmitResponse:
    """Submit stale listing assessment and create SumUp checkout."""
    package_info = SL_PACKAGES.get(payload.package)
    if not package_info:
        raise HTTPException(status_code=400, detail="Invalid package selected.")
    if payload.package == "free_trial_assessment":
        raise HTTPException(status_code=400, detail="The free trial assessment is no longer offered.")

    amount = float(package_info["amount"])
    if payload.package in {"property_sale_assessment", "listing_recovery_assessment"}:
        amount = year_end_offer.today(amount)  # the full report's price, £29 until 31 Dec 2026
    currency = str(package_info["currency"])
    package_name = str(package_info["name"])

    promo_applied = False
    if amount > 0 and payload.promo_code and _promo_code_valid(payload.package, payload.promo_code):
        amount = 0.0
        promo_applied = True

    reference = _generate_reference()

    assessment = StaleListingAssessment(
        email=payload.email,
        first_name=payload.first_name,
        last_name=payload.last_name,
        phone_country_code=payload.phone_country_code or "+44",
        phone=payload.phone,
        package=payload.package,
        property_address=payload.property_address,
        listing_url=payload.listing_url,
        questions_data=json.dumps(payload.questions_data) if payload.questions_data else "{}",
        reference=reference,
        report_status="pending",
        payment_status="pending",
    )
    db.add(assessment)
    await db.flush()
    assessment_id = str(assessment.id)

    redirect_url = (payload.redirect_url or "").rstrip("/")
    if redirect_url:
        sep = "&" if "?" in redirect_url else "?"
        redirect_url = f"{redirect_url}{sep}ref={reference}"

    checkout_url = ""
    checkout_id = ""

    if amount == 0:
        # Free plan — skip SumUp entirely and mark payment as completed immediately
        assessment.payment_status = "completed"
        await db.commit()
        background_tasks.add_task(
            _generate_and_save_report,
            assessment_id=assessment_id,
            package=payload.package,
            questions_data=payload.questions_data or {},
            property_address=payload.property_address or "",
            listing_url=payload.listing_url or "",
            first_name=payload.first_name,
            last_name=payload.last_name,
            email=payload.email,
            reference=reference,
        )
    else:
        try:
            checkout = await sumup_service.create_checkout(
                amount=amount,
                currency=currency,
                description=f"StaleListings {package_name} — {payload.email}",
                reference=f"SL-{uuid.uuid4().hex[:12].upper()}",
                redirect_url=redirect_url or None,
            )
            checkout_url = checkout.get("checkout_url") or checkout.get("hosted_checkout_url") or ""
            checkout_id = checkout.get("id") or ""
            if not checkout_url or not checkout_id:
                raise SumUpError("SumUp did not return a usable checkout session.")
            assessment.sumup_checkout_id = checkout_id
            assessment.sumup_checkout_url = checkout_url
        except SumUpError as exc:
            await db.rollback()
            logger.error("SumUp checkout failed for stale listing %s: %s", reference, exc)
            raise HTTPException(
                status_code=502,
                detail="Unable to create a secure payment session right now. Please try again.",
            ) from exc

        await db.commit()

        background_tasks.add_task(
            _generate_and_save_report,
            assessment_id=assessment_id,
            package=payload.package,
            questions_data=payload.questions_data or {},
            property_address=payload.property_address or "",
            listing_url=payload.listing_url or "",
            first_name=payload.first_name,
            last_name=payload.last_name,
            email=payload.email,
            reference=reference,
        )

    background_tasks.add_task(
        google_sheets.record_stale_listing,
        {
            "assessment_id": assessment_id,
            "reference": reference,
            "email": payload.email,
            "first_name": payload.first_name,
            "last_name": payload.last_name,
            "phone_country_code": payload.phone_country_code or "+44",
            "phone": payload.phone,
            "package": payload.package,
            "property_address": payload.property_address or "",
            "listing_url": payload.listing_url or "",
            "payment_status": assessment.payment_status,
            "report_status": "pending",
            "promo_applied": "yes" if promo_applied else "no",
        },
    )

    return StaleListingSubmitResponse(
        assessment_id=assessment_id,
        reference=reference,
        checkout_url=assessment.sumup_checkout_url or "",
        checkout_id=assessment.sumup_checkout_id or "",
        amount=amount,
        message=f"Assessment submitted. Reference: {reference}.",
    )


@public_router.get("/report/{reference}", response_model=StaleListingReportResponse)
async def get_stale_listing_report(
    reference: str,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> StaleListingReportResponse:
    """Fetch report by reference code."""
    result = await db.execute(
        select(StaleListingAssessment).where(
            StaleListingAssessment.reference == reference.upper()
        )
    )
    assessment = result.scalar_one_or_none()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")

    snapshot_data = _load_snapshot(assessment.listing_snapshot_json)
    needs_snapshot = bool(assessment.listing_url) and not _snapshot_has_content(snapshot_data)
    if needs_snapshot:
        background_tasks.add_task(
            _backfill_listing_snapshot,
            assessment_id=str(assessment.id),
            listing_url=assessment.listing_url or "",
        )

    review_session = _review_preview_session(authorization)
    is_review_preview = bool(
        review_session
        and review_session.get("assessment_id") == str(assessment.id)
        and review_session.get("reference") == assessment.reference
    )

    report_data = None
    raw_json = assessment.agent_edited_report_json or assessment.ai_report_json
    if raw_json and (assessment.report_status == "completed" or is_review_preview):
        try:
            parsed = json.loads(raw_json)
            report_data = StaleListingReportData(**parsed)
        except Exception as exc:
            logger.warning("Failed to parse report JSON for %s: %s", reference, exc)

    return StaleListingReportResponse(
        assessment_id=str(assessment.id),
        reference=assessment.reference,
        email=assessment.email,
        package=assessment.package,
        property_address=assessment.property_address,
        listing_url=assessment.listing_url,
        listing_image_url=assessment.listing_image_url,
        listing_snapshot=StaleListingListingSnapshot(**snapshot_data) if snapshot_data else None,
        report_status=assessment.report_status,
        payment_status=assessment.payment_status,
        report_data=report_data,
        preview_mode=is_review_preview,
        agent_notes=assessment.agent_notes,
        created_at=assessment.created_at.isoformat() if assessment.created_at else "",
    )


@public_router.post("/payment-verify/{reference}")
async def verify_stale_listing_payment(
    reference: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Poll SumUp to verify and update payment status. count_as_sale: paid
    through SumUp (not a free promo-code plan) and not from an internal
    address, so the page may report it to Meta as a purchase."""

    def answer(status: str) -> dict:
        real = (status == "completed" and bool(assessment.sumup_checkout_id)
                and not attribution.internal_email(assessment.email))
        return {"payment_status": status, "reference": reference, "count_as_sale": real}

    result = await db.execute(
        select(StaleListingAssessment).where(
            StaleListingAssessment.reference == reference.upper()
        )
    )
    assessment = result.scalar_one_or_none()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")

    if assessment.payment_status == "completed":
        return answer("completed")

    if not assessment.sumup_checkout_id:
        return answer(assessment.payment_status)

    try:
        checkout_data = await sumup_service.get_checkout_status(assessment.sumup_checkout_id)
        sumup_status = (checkout_data.get("status") or "").upper()
        if sumup_status == "PAID":
            assessment.payment_status = "completed"
            await db.commit()
            return answer("completed")
        elif sumup_status in ("FAILED", "EXPIRED"):
            assessment.payment_status = "failed"
            await db.commit()
            return answer("failed")
    except SumUpError as exc:
        logger.error("SumUp verification failed for %s: %s", reference, exc)

    return answer(assessment.payment_status)


def _frontend_base_url() -> str:
    return (get_settings().FRONTEND_URL or "https://www.heyhavlo.com").rstrip("/")


async def _get_prospect_by_access(
    db: AsyncSession,
    *,
    token: str | None = None,
    property_code: str | None = None,
) -> StaleListingProspect:
    stmt = None
    if token and token.strip():
        token_hash = hash_access_token(token.strip())
        stmt = select(StaleListingProspect).where(
            or_(
                StaleListingProspect.qr_token_hash == token_hash,
                StaleListingProspect.qr_token_hashes.contains([token_hash]),
            )
        )
    else:
        code = normalize_property_code(property_code)
        if len(code) == 4:
            stmt = select(StaleListingProspect).where(StaleListingProspect.property_code == code)
    if stmt is None:
        raise HTTPException(status_code=404, detail="We could not find that property assessment.")
    result = await db.execute(stmt)
    prospect = result.scalar_one_or_none()
    if not prospect:
        raise HTTPException(status_code=404, detail="We could not find that property assessment.")
    if prospect.code_looked_up_at is None:
        prospect.code_looked_up_at = datetime.utcnow()
        await db.commit()
    return prospect


def _prefetch_sold_comparables(prospect: StaleListingProspect, background_tasks: BackgroundTasks) -> None:
    """Start the Land Registry lookup as soon as the owner arrives (it takes
    seconds), so it's usually saved by the time the Assessment asks for it.
    Not while the report is being written: that looks them up itself."""
    if cached_sold_comparables(prospect) is None and report_status(prospect) == "ready":
        background_tasks.add_task(refresh_sold_comparables_in_background, str(prospect.id))


def _resume_report(prospect: StaleListingProspect) -> None:
    """A page asking about a prospect whose report is still to come: make sure
    it's being written (a worker restart loses a running one). A no-op when
    it's running already, here or on another worker (ads_funnel.start_report)."""
    if report_status(prospect) == "pending":
        ads_funnel.start_report(prospect.id)


@public_router.post("/prospects/lookup", response_model=StaleProspectPreviewResponse)
async def lookup_stale_prospect(
    payload: StaleProspectLookupRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectPreviewResponse:
    prospect = await _get_prospect_by_access(db, property_code=payload.property_code)
    if attribution.record_lead(prospect, payload.attribution):
        await db.commit()
    _prefetch_sold_comparables(prospect, background_tasks)
    return StaleProspectPreviewResponse(**serialize_preview(prospect))


@public_router.get("/prospects/preview", response_model=StaleProspectPreviewResponse)
async def get_stale_prospect_preview(
    background_tasks: BackgroundTasks,
    token: str | None = Query(default=None),
    code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> StaleProspectPreviewResponse:
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    _prefetch_sold_comparables(prospect, background_tasks)
    _resume_report(prospect)
    return StaleProspectPreviewResponse(**serialize_preview(prospect))


async def _retry_report(db: AsyncSession, prospect: StaleListingProspect) -> None:
    """Put a failed report (and its owner's, for a copy) back to pending."""
    ids = {prospect.id}
    if prospect.parent_prospect_id:
        ids.add(prospect.parent_prospect_id)
    for row_id in ids:
        row = await db.get(StaleListingProspect, row_id)
        if row is not None and report_status(row) == "failed":
            row.processing_status = REPORT_PENDING
    await db.commit()


@public_router.post("/prospects/report-retry", response_model=StaleProspectPreviewResponse)
async def retry_stale_prospect_report(
    payload: StaleProspectConfirmRequest,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectPreviewResponse:
    """"Try again" on the preview step, when writing the report failed."""
    prospect = await _get_prospect_by_access(db, token=payload.token, property_code=payload.property_code)
    if report_status(prospect) == "failed":
        await _retry_report(db, prospect)
        await db.refresh(prospect)
    if report_status(prospect) == "pending":
        ads_funnel.start_report(prospect.id)
    return StaleProspectPreviewResponse(**serialize_preview(prospect))


@public_router.post("/prospects/confirm", response_model=StaleProspectConfirmResponse)
async def confirm_stale_prospect_property(
    payload: StaleProspectConfirmRequest,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectConfirmResponse:
    """"Yes, this is my property" on the Confirm Property step. "No, try
    another ID" needs no backend call — the frontend just resets to the
    Landing step — so this only ever records a positive confirmation."""
    prospect = await _get_prospect_by_access(
        db, token=payload.token, property_code=payload.property_code
    )
    if prospect.property_confirmed_at is None:
        prospect.property_confirmed_at = datetime.utcnow()
        await db.commit()
    return StaleProspectConfirmResponse(
        prospect_id=str(prospect.id), property_code=prospect.property_code, confirmed=True
    )


@public_router.post("/prospects/details", response_model=StaleProspectDetailsResponse)
async def submit_stale_prospect_details(
    payload: StaleProspectDetailsRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectDetailsResponse:
    """The details form on Confirm Property. confirm_email is optional (the
    form no longer asks for it), but when a client sends one it must match."""
    if payload.confirm_email is not None and payload.email.lower() != payload.confirm_email.lower():
        raise HTTPException(status_code=400, detail="Email and confirm email must match.")
    prospect = await _get_prospect_by_access(
        db, token=payload.token, property_code=payload.property_code
    )
    prospect.contact_name = payload.full_name.strip()[:200]
    prospect.contact_email = str(payload.email).strip().lower()[:255]
    # Optional on the seller pages: just the country code, or nothing, is no number.
    phone = (payload.mobile_number or "").strip()
    digits = sum(c.isdigit() for c in phone)
    if digits >= 7:
        prospect.contact_phone = phone[:50]
    elif digits > 3:  # more than a country code, too short for a number
        raise HTTPException(status_code=400, detail="Please check your mobile number, or leave it blank.")
    if payload.marketing_opt_in is not None:
        prospect.marketing_opt_in = payload.marketing_opt_in
    # Anchor for the pre-purchase / cart-abandonment email drip — set once,
    # never reset by a later edit of the same details.
    if prospect.contact_details_submitted_at is None:
        prospect.contact_details_submitted_at = datetime.utcnow()
    attribution.record_lead(prospect, payload.attribution)
    await agent_campaign.remember_agency_contact(db, prospect)
    await db.commit()
    if prospect.lead_source in ads_funnel.NURTURED_LEAD_SOURCES:
        # The ads nurture's first email goes "immediately".
        background_tasks.add_task(ads_nurture.run_ads_nurture_cycle, prospect.id)
    if prospect.ads_sheet_logged_at is not None:
        # Their name, email and phone go on the listing's sheet row.
        background_tasks.add_task(
            google_sheets.update_ads_funnel_listing_contact,
            property_code=prospect.property_code,
            rightmove_url=prospect.rightmove_url,
            name=prospect.contact_name or "",
            email=prospect.contact_email or "",
            phone=prospect.contact_phone or "",
        )
    return StaleProspectDetailsResponse(
        prospect_id=str(prospect.id),
        property_code=prospect.property_code,
        contact_name=prospect.contact_name,
    )


@public_router.post("/prospects/checkout-visit")
async def record_stale_prospect_checkout_visit(
    payload: StaleProspectConfirmRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    """The Payment step was shown. The first time anchors the ads flows'
    checkout-recovery emails (app/services/ads_nurture.py)."""
    prospect = await _get_prospect_by_access(db, token=payload.token, property_code=payload.property_code)
    if prospect.checkout_visited_at is None and prospect.payment_status != "completed":
        prospect.checkout_visited_at = datetime.now(timezone.utc)
        await db.commit()
    return {"ok": True}


# The ads endpoints are public and each call costs something (reading a
# listing and writing its report, or sending an email), so one connection
# gets a handful an hour. Per worker, which is plenty for a real visitor.
_ADS_LIMIT_WINDOW_SECONDS = 3600
_ADS_LIMITS = {"start": 12, "reminder": 5, "figures": 12}
_ads_attempts: dict[tuple[str, str], list[float]] = {}


def _ads_rate_limit(request: Request, kind: str) -> None:
    key = (kind, _client_key(request))
    cutoff = time.monotonic() - _ADS_LIMIT_WINDOW_SECONDS
    recent = [t for t in _ads_attempts.get(key, []) if t > cutoff]
    if len(recent) >= _ADS_LIMITS[kind]:
        _ads_attempts[key] = recent
        raise HTTPException(status_code=429, detail="Too many requests from this connection. Please try again later.")
    _ads_attempts[key] = [*recent, time.monotonic()]


@public_router.post("/ads/start", response_model=AdsStartResponse)
async def start_ads_assessment(
    payload: AdsStartRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> AdsStartResponse:
    """Ads landing pages: the visitor's Rightmove link in, an access token
    for the normal funnel out. A listing discovery hasn't found yet is read
    now (a few seconds); its report is written in the background, and the
    preview's report_status says when it's in."""
    _ads_rate_limit(request, "start")
    try:
        result = await ads_funnel.start_from_listing(
            db, listing_url=payload.listing_url, audience=payload.audience, reminder_token=payload.reminder_token,
            channel=payload.channel, manual_address=payload.manual_address, manual_price=payload.manual_price,
        )
    except ads_funnel.ManualDetailsNeeded as exc:
        await db.rollback()
        # 422 with a code, so the page shows the address and price boxes.
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc
    except ads_funnel.ListingLinkError as exc:
        await db.rollback()
        # The code says which problem (ListingLinkError.kind), for the page's
        # ListingLinkError tracking event.
        raise HTTPException(status_code=400, detail={"code": f"listing_link:{exc.kind}", "message": str(exc)}) from exc
    prospect_id = result.pop("prospect_id")
    prospect = await db.get(StaleListingProspect, prospect_id)
    if prospect is not None and attribution.record_lead(prospect, payload.attribution):
        await db.commit()
    if prospect is not None and prospect.ads_sheet_logged_at is None:
        # Every listing from the ads pages goes on the sheet once, for the
        # follow-up letters (retried by the ads loop if the sheet fails).
        background_tasks.add_task(ads_funnel.log_listings_to_sheet, prospect_id)
    if prospect is not None and result["audience"] == "owner":
        # The homeowner's Confirm Property summary counts the competing
        # listings nearby; start that now so it's usually there in time.
        if await ads_funnel.mark_competition_pending(db, prospect):
            background_tasks.add_task(ads_funnel.refresh_competition, prospect_id)
    if prospect is not None and report_status(prospect) != "ready":
        # A new listing's report: written while the visitor confirms the
        # property and gives their details (ads_funnel.finish_report).
        if report_status(prospect) == "failed":
            await _retry_report(db, prospect)
        ads_funnel.start_report(prospect_id)
    return AdsStartResponse(**result)


@public_router.get("/offer/recent-assessments")
async def offer_recent_assessments() -> dict:
    """Always empty. The "Recently assessed" strip (photo, street, Saleability
    Score) was taken off the site in Dec 2026: anyone can paste anyone's
    listing, so a real street could appear publicly scored without the owner
    knowing. Kept so a page cached from before gets an empty list."""
    return {"items": []}


class MetaEventRequest(BaseModel):
    """One /assess/seller funnel event, sent by the page with the same
    event_id as its pixel event (app/services/meta_capi.py)."""
    event_name: str = Field(..., max_length=40)
    event_id: str = Field(..., min_length=4, max_length=120)
    token: Optional[str] = Field(None, max_length=200)
    code: Optional[str] = Field(None, max_length=12)
    fbp: Optional[str] = Field(None, max_length=200)
    fbc: Optional[str] = Field(None, max_length=500)
    source_url: Optional[str] = Field(None, max_length=1000)
    error_type: Optional[str] = Field(None, max_length=60)
    # Only sent at all once the visitor has accepted the cookie banner.
    consent: bool = False


@public_router.post("/meta/event")
async def send_meta_event(
    payload: MetaEventRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The server copy of a browser tracking event on /assess/seller or
    /assess/campaign, for
    Meta's Conversions API. The value and contact details come from the
    prospect here, never from the page."""
    from app.services import meta_capi

    if not payload.consent or payload.event_name not in meta_capi.BROWSER_EVENTS:
        return {"sent": False}
    client = {"ip": _client_key(request), "ua": request.headers.get("user-agent", ""), "fbp": payload.fbp,
              "fbc": payload.fbc, "url": payload.source_url}
    prospect = None
    if payload.event_name != "ListingLinkError":
        try:
            prospect = await _get_prospect_by_access(db, token=payload.token, property_code=payload.code)
        except HTTPException:
            return {"sent": False}
        if prospect.lead_source not in meta_capi.LEAD_SOURCES:
            return {"sent": False}
        meta_capi.remember(prospect, client)
        await db.commit()
    custom: dict[str, Any] = {}
    if payload.event_name in meta_capi.VALUE_EVENTS and prospect is not None:
        custom = meta_capi.value_data(prospect)
    elif payload.event_name == "ListingLinkError":
        custom = {"error_type": re.sub(r"[^a-z_:]", "", (payload.error_type or "other").lower())[:60] or "other"}
    elif prospect is not None:
        custom = {"content_ids": [prospect.property_code]}
    event = meta_capi.build_event(payload.event_name, payload.event_id, prospect=prospect, client=client,
                                  custom_data=custom)
    background_tasks.add_task(meta_capi.send, [event])
    return {"sent": True}


@public_router.get("/assess/listings-assessed")
async def assess_listings_assessed(db: AsyncSession = Depends(get_db)) -> dict:
    """How many UK listings Havlo has assessed, for the /assess/seller
    checkout (recent_assessments.listings_assessed)."""
    from app.services import recent_assessments

    count = await recent_assessments.listings_assessed(db)
    return {"count": count, "label": recent_assessments.count_label(count)}


@public_router.get("/prospects/ads-summary")
async def get_ads_assessment_summary(
    background_tasks: BackgroundTasks,
    token: str | None = Query(default=None, max_length=200),
    code: str | None = Query(default=None, max_length=12),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The ads homeowner's Confirm Property summary (ads_funnel.
    assessment_summary). competition.status is "pending" while the nearby
    search runs, and report_status while the report is written; the page
    asks again until neither is."""
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    if await ads_funnel.mark_competition_pending(db, prospect):
        background_tasks.add_task(ads_funnel.refresh_competition, prospect.id)
    _resume_report(prospect)
    return ads_funnel.assessment_summary(prospect)


@public_router.post("/ads/reminder")
async def request_ads_url_reminder(
    payload: AdsReminderRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    """"Email me a reminder" for a visitor without their listing link."""
    _ads_rate_limit(request, "reminder")
    lead, created = await ads_funnel.create_reminder_lead(
        db, first_name=payload.first_name, email=str(payload.email), audience=payload.audience,
        channel=payload.channel,
    )
    if created:
        background_tasks.add_task(ads_nurture.run_url_reminder_cycle, lead.id)
        # Their name and email also go on the Google Sheet (a failure there
        # is logged and never affects the visitor).
        background_tasks.add_task(
            google_sheets.record_url_reminder_request, lead.first_name, lead.email, lead.audience, lead.channel
        )
    return {"ok": True}


@public_router.get("/ads/reminder", response_model=AdsReminderLeadResponse)
async def get_ads_url_reminder(
    token: str = Query(..., max_length=100), db: AsyncSession = Depends(get_db)
) -> AdsReminderLeadResponse:
    """Who a reminder link belongs to, so the landing page can greet them."""
    lead = await ads_funnel.find_reminder_lead(db, token)
    if lead is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return AdsReminderLeadResponse(
        first_name=lead.first_name, email=lead.email, audience=lead.audience,
        url_submitted=lead.url_submitted_at is not None,
    )


# The unsubscribe links below also take POST: that's the mail provider's
# one-click unsubscribe (the List-Unsubscribe-Post header, email_service.
# _send_sync), sent to the same URL with the same query string.
@public_router.api_route("/ads/reminder-unsubscribe", methods=["GET", "POST"], response_class=HTMLResponse)
async def unsubscribe_ads_url_reminder(lead_id: str, token: str, db: AsyncSession = Depends(get_db)) -> HTMLResponse:
    _page = _stale_listing_confirmation_page
    try:
        lead_uuid = uuid.UUID(lead_id)
    except ValueError:
        return _page("This unsubscribe link is invalid.")
    if not ads_funnel.verify_reminder_unsubscribe(lead_id, token):
        return _page("This unsubscribe link is invalid or has expired.")
    lead = await db.get(AdsUrlReminderLead, lead_uuid)
    if lead and lead.unsubscribed_at is None:
        lead.unsubscribed_at = datetime.now(timezone.utc)
        await db.commit()
    return _page("You won't receive any more reminders about adding your property link.")


@public_router.get("/prospects/property-closed", response_class=HTMLResponse)
async def report_ads_property_closed(
    prospect_id: str,
    token: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """"Property sold or no longer on the market?" from an ads nurture
    email. A homeowner's emails stop; an agency gets one email inviting it
    to assess another listing and no more about this one."""
    _page = _stale_listing_confirmation_page
    try:
        prospect_uuid = uuid.UUID(prospect_id)
    except ValueError:
        return _page("This link is invalid.")
    if not hmac.compare_digest(ads_nurture.closed_token(prospect_id), (token or "").strip()):
        return _page("This link is invalid or has expired.")
    prospect = await db.get(StaleListingProspect, prospect_uuid)
    if prospect is None:
        return _page("This link is invalid or has expired.")
    if prospect.property_closed_at is None:
        prospect.property_closed_at = datetime.now(timezone.utc)
        await db.commit()
        if prospect.audience == "agent":
            background_tasks.add_task(ads_nurture.run_ads_nurture_cycle, prospect.id)
    if prospect.audience == "agent":
        return _page("Thanks for letting us know. We'll stop emailing you about this property.")
    return _page("Thanks for letting us know, and congratulations. We'll stop sending you property assessment emails.")


@public_router.post("/prospects/checkout", response_model=StaleProspectCheckoutResponse)
async def create_stale_prospect_checkout(
    payload: StaleProspectCheckoutRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectCheckoutResponse:
    prospect = await _get_prospect_by_access(
        db,
        token=payload.token,
        property_code=payload.property_code,
    )
    meta = payload.meta if isinstance(payload.meta, dict) else {}
    if meta.get("consent") is True:
        # They accepted cookies: Meta gets this sale's Purchase (any page) once
        # SumUp confirms it, with these click IDs (meta_capi.send_purchase).
        from app.services import meta_capi

        meta_capi.remember(prospect, {"ip": _client_key(request), "ua": request.headers.get("user-agent", ""),
                                      "fbp": meta.get("fbp"), "fbc": meta.get("fbc"), "url": meta.get("url")})
    package = SL_PACKAGES["listing_recovery_assessment"]
    amount = _stale_prospect_checkout_amount(prospect)
    currency = str(package["currency"])
    frontend = _frontend_base_url()
    access_key = f"token={payload.token.strip()}" if payload.token else f"code={prospect.property_code}"
    redirect_url = (payload.redirect_url or f"{frontend}{funnel_paths.complete_path(prospect.lead_source)}").rstrip("/")
    sep = "&" if "?" in redirect_url else "?"
    redirect_url = f"{redirect_url}{sep}{access_key}"

    if prospect.payment_status != "completed" and report_status(prospect) != "ready":
        # The ads funnel's report is written in the background; the page
        # waits for it before Payment, so this is only a stale or early click.
        _resume_report(prospect)
        raise HTTPException(status_code=409, detail="Your assessment is still being prepared. Please try again in a moment.")

    if prospect.payment_status == "completed":
        # Covers a stale "Unlock" button click after the prospect was already
        # unlocked elsewhere (another tab, a retried request). Give the
        # expansion another chance in case an earlier attempt failed silently
        # — ensure_expanded_report/is_report_expanded make this a no-op if
        # it's already done.
        background_tasks.add_task(expand_report_in_background, str(prospect.id))
        return StaleProspectCheckoutResponse(
            prospect_id=str(prospect.id),
            property_code=prospect.property_code,
            checkout_url=redirect_url,
            checkout_id=prospect.sumup_checkout_id or "",
            amount=amount,
            currency=currency,
            unlocked=True,
        )

    # Where this sale came from: the visit that started the checkout (each
    # branch below commits it).
    attribution.record_purchase(prospect, payload.attribution)

    # An agency's promo code (made in the console, app/services/agency_promo.py)
    # unlocks like the house code, using one of its reports.
    agency_code = None
    if payload.promo_code and not _stale_prospect_promo_valid(payload.promo_code):
        outcome = await agency_promo.redeem(db, payload.promo_code)
        if outcome in agency_promo.REFUSED:
            raise HTTPException(status_code=400, detail={"code": f"promo_{outcome}", "message": agency_promo.REFUSED[outcome]})
        if outcome == "ok":
            agency_code = agency_promo.normalize(payload.promo_code)

    if agency_code or _stale_prospect_promo_valid(payload.promo_code):
        analyst_review.mark_paid(prospect)
        prospect.payment_method = "promo"  # unlocked by code, no payment taken
        if agency_code:
            prospect.promo_code = agency_code
        await db.commit()
        logger.info("Stale prospect %s unlocked via promo code (no payment taken).", prospect.property_code)
        # Kick off the full-detail report generation now, in the background,
        # so it has a head start before the browser reaches the report page
        # instead of that page blocking on the LLM call itself.
        background_tasks.add_task(expand_report_in_background, str(prospect.id))
        return StaleProspectCheckoutResponse(
            prospect_id=str(prospect.id),
            property_code=prospect.property_code,
            checkout_url=redirect_url,
            checkout_id="",
            amount=0.0,
            currency=currency,
            payment_method="promo",
            unlocked=True,
        )

    if payload.payment_method == "bank_transfer":
        reference = prospect.bank_transfer_reference or f"SLP-{prospect.property_code}-{uuid.uuid4().hex[:6].upper()}"
        prospect.payment_method = "bank_transfer"
        prospect.bank_transfer_reference = reference
        prospect.payment_status = "awaiting_bank_transfer"
        await db.commit()
        settings = get_settings()
        return StaleProspectCheckoutResponse(
            prospect_id=str(prospect.id),
            property_code=prospect.property_code,
            checkout_url="",
            checkout_id="",
            amount=amount,
            currency=currency,
            payment_method="bank_transfer",
            bank_transfer_reference=reference,
            bank_transfer_account_name=settings.BANK_TRANSFER_ACCOUNT_NAME,
            bank_transfer_account_number=settings.BANK_TRANSFER_ACCOUNT_NUMBER,
            bank_transfer_bank_name=settings.BANK_TRANSFER_BANK_NAME,
        )

    # The seller pages' packages: add-ons paid in this same card payment.
    addon_items: list[dict[str, Any]] = []
    addon_total = 0.0
    if payload.addons:
        already = addons_service._ordered_keys(await addons_service.completed_orders(db, prospect))
        addon_items, addon_total = addons_service.package_items(payload.addons, already)
    reference = f"SLP-{prospect.property_code}-{uuid.uuid4().hex[:8].upper()}"
    description = f"StaleListings full report unlock - {prospect.property_code}"
    if addon_items:
        names = ", ".join(i["name"] for i in addon_items if i["price"] > 0)
        description = f"{description} + {names}"[:255]
    try:
        checkout = await sumup_service.create_checkout(
            amount=round(amount + addon_total, 2),
            currency=currency,
            description=description,
            reference=reference,
            redirect_url=redirect_url,
        )
    except SumUpError as exc:
        logger.error("SumUp checkout failed for stale prospect %s: %s", prospect.property_code, exc)
        raise HTTPException(
            status_code=502,
            detail="Unable to create a secure payment session right now. Please try again.",
        ) from exc

    checkout_url = checkout.get("checkout_url") or checkout.get("hosted_checkout_url") or ""
    checkout_id = checkout.get("id") or ""
    if not checkout_url or not checkout_id:
        raise HTTPException(status_code=502, detail="Payment provider did not return a checkout link.")

    prospect.sumup_checkout_id = checkout_id
    prospect.sumup_checkout_url = checkout_url
    prospect.payment_status = "pending"
    prospect.payment_method = "card"
    if addon_items:
        await addons_service.order_with_report(
            db, prospect, addon_items, addon_total, checkout_id=checkout_id, checkout_url=checkout_url,
            reference=reference, utm=payload.attribution)
    await db.commit()
    return StaleProspectCheckoutResponse(
        prospect_id=str(prospect.id),
        property_code=prospect.property_code,
        checkout_url=checkout_url,
        checkout_id=checkout_id,
        amount=round(amount + addon_total, 2),
        currency=currency,
    )


@public_router.get("/prospects/payment-status")
async def get_stale_prospect_payment_status(
    background_tasks: BackgroundTasks,
    token: str | None = Query(default=None),
    code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    if prospect.payment_status == "completed":
        return {"payment_status": "completed", "property_code": prospect.property_code}
    if not prospect.sumup_checkout_id:
        return {"payment_status": prospect.payment_status, "property_code": prospect.property_code}
    try:
        checkout_data = await sumup_service.get_checkout_status(prospect.sumup_checkout_id)
        sumup_status = (checkout_data.get("status") or "").upper()
        if sumup_status == "PAID":
            analyst_review.mark_paid(prospect)
            # Any add-ons bought in the same payment (the seller pages' packages).
            await addons_service.confirm_with_report(db, prospect)
            await db.commit()
            # Same head start as the promo path — SumUp confirmation is the
            # other moment a prospect actually becomes unlocked.
            background_tasks.add_task(expand_report_in_background, str(prospect.id))
            # Meta's Purchase, from the server (/assess/seller only; never a test order).
            from app.services import meta_capi

            background_tasks.add_task(meta_capi.send_purchase, str(prospect.id))
        elif sumup_status in {"FAILED", "EXPIRED"}:
            prospect.payment_status = "failed"
            await db.commit()
    except SumUpError as exc:
        logger.error("SumUp verification failed for stale prospect %s: %s", prospect.property_code, exc)
    return {"payment_status": prospect.payment_status, "property_code": prospect.property_code}


@public_router.get("/prospects/report", response_model=StaleProspectReportResponse)
async def get_stale_prospect_report(
    background_tasks: BackgroundTasks,
    token: str | None = Query(default=None),
    code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> StaleProspectReportResponse:
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    if prospect.payment_status != "completed":
        raise HTTPException(status_code=402, detail="This full report is locked until payment is complete.")
    if analyst_review.report_on_hold(prospect):
        # An analyst-review funnel purchase: the review isn't finished. Keep the
        # expansion going so the analyst has the full report to work on.
        if not is_report_expanded(prospect):
            background_tasks.add_task(expand_report_in_background, str(prospect.id))
        raise HTTPException(status_code=423, detail="Your report is with your analyst and will be ready soon.")
    # This used to await the LLM expansion inline, which is exactly why the
    # page took a long time to load — the browser sat on a multi-second Groq
    # round trip before anything could render. Serve whatever's already
    # there immediately; if it hasn't been expanded yet (e.g. this is the
    # very first load right after unlocking, or the unlock happened on a
    # different device/session that never scheduled it), schedule it in the
    # background and let the next load/refresh pick up the richer version.
    if not is_report_expanded(prospect):
        # Expansion also looks up the recorded sales (ensure_expanded_report).
        background_tasks.add_task(expand_report_in_background, str(prospect.id))
    elif cached_sold_comparables(prospect) is None:
        background_tasks.add_task(refresh_sold_comparables_in_background, str(prospect.id))
    return StaleProspectReportResponse(**serialize_report(prospect))


@public_router.post("/prospects/report/figures", response_model=StaleProspectReportResponse)
async def add_report_figures(
    payload: ProspectReportFiguresRequest, request: Request, db: AsyncSession = Depends(get_db),
) -> StaleProspectReportResponse:
    """The customer's agent figures for Listing Engagement or Viewing-to-Offer
    Conversion: that factor is written again from them (one AI call and the
    claim checks, 10-20 seconds) and the updated report comes back."""
    _ads_rate_limit(request, "figures")
    prospect = await _get_prospect_by_access(db, token=payload.token, property_code=payload.property_code)
    if prospect.payment_status != "completed":
        raise HTTPException(status_code=402, detail="This full report is locked until payment is complete.")
    if analyst_review.report_on_hold(prospect):
        raise HTTPException(status_code=423, detail="Your report is with your analyst and will be ready soon.")
    if not is_report_expanded(prospect):
        raise HTTPException(status_code=409, detail="Your full report is still being written. Please try again in a minute.")
    try:
        await report_owner_figures.apply_owner_figures(prospect, payload.factor, payload.figures)
    except report_owner_figures.TooManyRuns as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except report_owner_figures.FiguresError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return StaleProspectReportResponse(**serialize_report(prospect))


_land_registry_status: dict = {}


@public_router.get("/land-registry/status")
async def land_registry_status() -> dict:
    """Whether this server can reach postcodes.io and HM Land Registry right
    now (status codes / error types only), for diagnosing sold-property
    lookups that fail on the server but not locally. Cached for a minute."""
    import time

    now = time.monotonic()
    if _land_registry_status and now - _land_registry_status["at"] < 60:
        return _land_registry_status["result"]
    result = await land_registry.check_services()
    _land_registry_status.update(at=now, result=result)
    return result


# One lookup at a time per prospect (per worker), so a double-loaded page
# doesn't hit Land Registry twice.
_comparables_locks: dict[str, asyncio.Lock] = {}


@public_router.get("/prospects/comparables", response_model=StaleProspectSoldComparablesResponse)
async def get_stale_prospect_comparables(
    token: str | None = Query(default=None),
    code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> StaleProspectSoldComparablesResponse:
    """Recent recorded sales near the property (HM Land Registry) for the
    assessment page. The first request looks them up, which takes several
    seconds, and saves them on the prospect; later ones are served from that."""
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    async with _comparables_locks.setdefault(str(prospect.id), asyncio.Lock()):
        await db.refresh(prospect, attribute_names=["sold_comparables_json", "sold_comparables_at"])
        await db.commit()  # expire_on_commit=False: release the connection during the lookup
        before = prospect.sold_comparables_at
        rows = await refresh_sold_comparables(prospect) or []
        if prospect.sold_comparables_at != before:
            await db.commit()
    return StaleProspectSoldComparablesResponse(
        sales=rows, attribution=land_registry.attribution() if rows else None
    )


_OUTCODE_ONLY_RE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?$", re.IGNORECASE)


def _derive_postcode_and_city(address: str) -> tuple[str | None, str | None]:
    """Best-effort postcode/city extraction from a free-text address, purely
    to populate the denormalised postcode/city columns (search/filtering,
    the console's location dropdown) — property_address itself always keeps
    the exact text it was given. Shared by every write path that takes a
    hand-typed or edited address (manual-create, console address edit).

    Guards against the one failure mode confirmed live: an address ending
    in a bare postcode OUTCODE with no incode ("...Inverness, IV2") has no
    full postcode for the `postcode and postcode in last` branch to match,
    so `last` — "IV2" itself — fell through as the "city" once instead of
    the town before it. That's not a rare shape: it's the norm for
    automated-discovery addresses, whose displayAddress is exactly "street,
    town, OUTCODE". Reject a last-part that is itself just an outcode and
    fall back to the part before it instead.
    """
    postcode_match = re.search(r"[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}", address, re.IGNORECASE)
    postcode = postcode_match.group(0).upper() if postcode_match else None
    city = None
    address_parts = [p.strip() for p in address.split(",") if p.strip()]
    if address_parts:
        last = address_parts[-1]
        if postcode and postcode.replace(" ", "") in last.replace(" ", "").upper():
            remainder = re.sub(re.escape(postcode), "", last, flags=re.IGNORECASE).strip(" ,")
            city = remainder or (address_parts[-2] if len(address_parts) >= 2 else None)
        elif _OUTCODE_ONLY_RE.match(last):
            city = address_parts[-2] if len(address_parts) >= 2 else None
        else:
            city = last
    return postcode, city


async def _create_us_prospect_manually(
    payload: StaleProspectAdminCreateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession,
) -> StaleProspectAdminCreateResponse:
    """America console manual-add: a Zillow listing URL plus the address the
    admin wants printed on the letter. Same validation as the automated US
    pipeline (price floor, target home type, days on Zillow)."""
    url = zillow_scraper.normalize_zillow_url(str(payload.rightmove_url))
    if not zillow_scraper.is_zillow_url(url):
        raise HTTPException(
            status_code=400,
            detail="That doesn't look like a Zillow listing URL (expected https://www.zillow.com/homedetails/..._zpid/).",
        )
    zpid = zillow_scraper.zpid_from_url(url) or ""
    existing = await us_stale_discovery._existing_by_zpid_or_url([zpid] if zpid else [], [url])
    if existing:
        raise HTTPException(status_code=409, detail="This Zillow listing has already been prospected.")

    try:
        scraped = await zillow_scraper.scrape_zillow_listing(url)
    except Exception as exc:
        logger.warning("US prospect scrape failed for %s: %s", url, exc)
        raise HTTPException(status_code=502, detail=f"Could not read that Zillow listing: {str(exc)[:200]}") from exc

    min_price = us_stale_discovery.min_price_default()
    reason = us_stale_discovery.skip_reason(
        scraped, min_price=min_price, min_days=us_stale_discovery.min_days_default()
    )
    if reason:
        messages = {
            "below_minimum_price_or_unscrapable": f"Could not read an asking price of at least ${min_price:,} from this listing.",
            "not_target_property_type": "Prospect must be a single-family home — condos, townhomes, land and other types are not targeted.",
            "not_currently_for_sale": "This listing is not currently for sale on Zillow.",
            "not_stale_enough_or_unscrapable": (
                "Could not confirm this listing has been on Zillow for at least "
                f"{us_stale_discovery.min_days_default()} days."
            ),
        }
        raise HTTPException(status_code=400, detail=messages.get(reason, reason))

    snapshot = us_stale_discovery.us_snapshot(scraped, url)
    address = payload.address.strip()
    price = extract_price(snapshot.get("price")) or 0.0
    days = int(scraped.get("days_on_zillow") or 0)
    prospect, token, letter_path = await create_prospect_from_listing_snapshot(
        db,
        rightmove_url=url,
        property_address=address,
        listing_snapshot=snapshot,
        asking_price=float(price),
        listing_duration_days=days,
        listed_date=parse_listed_date(snapshot.get("listed_date")),
        city=snapshot.get("city") or None,
        is_manual=True,
        country="US",
    )
    preview_url = f"{_frontend_base_url()}/stale-listings/prospect/{token}"
    await db.commit()
    await db.refresh(prospect)

    admin_email = (get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
    if admin_email:
        background_tasks.add_task(send_prospect_letter_to_admin, str(prospect.id), token, _frontend_base_url())
        prospect.processing_status = "email_queued"
        await db.commit()

    return StaleProspectAdminCreateResponse(
        prospect_id=str(prospect.id),
        property_code=prospect.property_code,
        preview_url=preview_url,
        qr_url=preview_url,
        letter_pdf_path=letter_path,
        email_sent=False,
    )


@public_router.post("/prospects-console/prospects/manual", response_model=StaleProspectAdminCreateResponse)
async def create_stale_prospect_manually(
    payload: StaleProspectAdminCreateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectAdminCreateResponse:
    """Ops console manual-create: for a listing that meets every automated
    discovery criterion except having a scrapeable postal-quality address
    (see is_specific_address). The admin supplies the real address by hand,
    as free text, so it's trusted outright and used verbatim rather than
    re-validated the way an auto-scraped displayAddress would be.
    Everything else (price, days on market, property type) comes from
    scraping the listing, same as the automated pipeline — an admin
    correcting a bad address shouldn't also have to retype numbers the
    listing already states correctly.

    Deliberately unauthenticated — see the ops console page itself for why.
    """
    if payload.country == "US":
        return await _create_us_prospect_manually(payload, background_tasks, db)

    existing = await db.execute(
        select(StaleListingProspect.id).where(same_rightmove_listing(str(payload.rightmove_url))).limit(1)
    )
    if existing.first():
        raise HTTPException(status_code=409, detail="This Rightmove listing has already been prospected.")

    try:
        scraped = await scrape_single_listing(str(payload.rightmove_url))
    except Exception as exc:
        logger.warning("Prospect scrape failed for %s: %s", payload.rightmove_url, exc)
        scraped = {}

    snapshot = snapshot_from_scrape(scraped, str(payload.rightmove_url))
    address = payload.address.strip()

    # Best-effort postcode/city extraction from the free-text address, purely
    # to populate the denormalised postcode/city columns (search/filtering) —
    # property_address itself always uses the admin's exact typed text.
    postcode, city = _derive_postcode_and_city(address)
    if postcode:
        snapshot["postcode"] = postcode

    price = extract_price(snapshot.get("price"))
    if price is None or price < 500000:
        raise HTTPException(
            status_code=400,
            detail="Could not read an asking price above GBP 500,000 from this listing — check the Rightmove URL scraped correctly.",
        )
    if not is_target_property_type(snapshot.get("property_type") or ""):
        raise HTTPException(
            status_code=400,
            detail="Prospect must be a detached, semi-detached, or terraced house — flats, apartments, and other property types are not targeted.",
        )

    listed_date = parse_listed_date(snapshot.get("listed_date"))
    duration_days = (datetime.now(timezone.utc) - listed_date).days if listed_date else None
    if duration_days is None or duration_days < 180:
        raise HTTPException(
            status_code=400,
            detail=(
                "Could not read a listed date from this listing to confirm it's been on the market 6+ months — "
                "check the Rightmove URL scraped correctly."
                if duration_days is None
                else "Prospect must have been listed for at least 6 months."
            ),
        )

    prospect, token, letter_path = await create_prospect_from_listing_snapshot(
        db,
        rightmove_url=str(payload.rightmove_url),
        property_address=address,
        listing_snapshot=snapshot,
        asking_price=float(price),
        listing_duration_days=duration_days,
        listed_date=listed_date,
        city=city,
        is_manual=True,
    )
    preview_url = f"{_frontend_base_url()}/stale-listings/prospect/{token}"
    await db.commit()
    await db.refresh(prospect)

    # The automated discovery pipeline records every qualifying candidate to
    # the "Stale Listing Addresses" sheet (the physical-mail source list) as
    # soon as it's found — a manually-created prospect skips discovery
    # entirely, so it never got that row. Add it now, with the property
    # code already known, so it doesn't need the separate backfill call
    # discovery's version relies on.
    background_tasks.add_task(
        google_sheets.record_stale_listing_address,
        {
            "rightmove_id": snapshot.get("rightmove_id"),
            "property_code": prospect.property_code,
            "property_address": address,
            "postcode": prospect.postcode or "",
            "city": prospect.city or "",
            "asking_price": price,
            "listed_date": listed_date,
            "listing_duration_days": duration_days,
            "property_type": snapshot.get("property_type"),
            "bedrooms": snapshot.get("bedrooms") or "",
            "bathrooms": snapshot.get("bathrooms") or "",
            "listing_url": str(payload.rightmove_url),
            "source_status": "manual_console",
        },
    )

    admin_email = (get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
    email_sent = False
    if admin_email:
        background_tasks.add_task(
            send_prospect_letter_to_admin,
            str(prospect.id),
            token,
            _frontend_base_url(),
        )
        prospect.processing_status = "email_queued"
        await db.commit()

    return StaleProspectAdminCreateResponse(
        prospect_id=str(prospect.id),
        property_code=prospect.property_code,
        preview_url=preview_url,
        qr_url=preview_url,
        letter_pdf_path=letter_path,
        email_sent=email_sent,
    )


@public_router.post("/prospects-console/prospects/bulk-upload", response_model=StaleProspectDiscoveryRunResponse)
async def bulk_upload_stale_prospects(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    override_duration_check: bool = Form(
        default=False,
        description="Skip the 180-day listing-duration check for this batch (price and property "
        "type still apply). For a batch the admin has already manually confirmed is worth "
        "prospecting despite Rightmove's current listing-date signal showing under 180 days.",
    ),
    country: str = Form(default="UK", pattern="^(UK|US)$"),
    override_type_check: bool = Form(
        default=False,
        description="Skip the property-type rule (detached/semi-detached/terraced only) for this "
        "batch, for rows chosen by hand although Rightmove lists them as e.g. House or Bungalow. "
        "The price minimum still applies. UK only.",
    ),
    db: AsyncSession = Depends(get_db),
) -> StaleProspectDiscoveryRunResponse:
    """Console CSV-upload field: run every row through the exact same
    scrape -> validate -> create-prospect -> letter pipeline as the single
    "add prospect manually" form above, just bulk. Expects a CSV with
    `rightmove_url` and `address` columns (any extra columns, e.g. from a
    manually-fetched export, are ignored). Processing happens in the
    background — this returns immediately with a run_id the console polls
    via the endpoint below.

    Deliberately unauthenticated, matching create_stale_prospect_manually
    above — see that endpoint's docstring for why.
    """
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file.")

    raw = await file.read()
    try:
        text_content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_content = raw.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text_content))
    if country == "US":
        # Zillow CSVs only need a listing URL; the address column is optional
        # (Zillow's own address is used when it's blank).
        url_columns = [c for c in ("zillow_url", "listing_url", "url", "rightmove_url") if c in (reader.fieldnames or [])]
        if not url_columns:
            raise HTTPException(
                status_code=400,
                detail="CSV must have a 'zillow_url' column (an optional 'address' column overrides the printed address).",
            )
        rows = []
        for row in reader:
            row_url = next(((row.get(c) or "").strip() for c in url_columns if (row.get(c) or "").strip()), "")
            if row_url:
                rows.append({"rightmove_url": row_url, "address": (row.get("address") or "").strip()})
        if not rows:
            raise HTTPException(status_code=400, detail="No rows with a zillow_url found in that CSV.")
    else:
        if not reader.fieldnames or "rightmove_url" not in reader.fieldnames or "address" not in reader.fieldnames:
            raise HTTPException(
                status_code=400,
                detail="CSV must have 'rightmove_url' and 'address' columns.",
            )
        rows = [
            {
                "rightmove_url": (row.get("rightmove_url") or "").strip(),
                "address": (row.get("address") or "").strip(),
                "price": (row.get("price") or "").strip(),
            }
            for row in reader
            if (row.get("rightmove_url") or "").strip()
        ]
        if not rows:
            raise HTTPException(status_code=400, detail="No rows with a rightmove_url found in that CSV.")

    run = StaleListingDiscoveryRun(
        status="running",
        country=country,
        dry_run=False,
        location_names=json.dumps(["csv_upload"]),
        min_price=us_stale_discovery.min_price_default() if country == "US" else 500000,
        min_days_on_market=us_stale_discovery.min_days_default() if country == "US" else 180,
        max_candidates=len(rows),
        max_pages_per_location=0,
        started_at=datetime.now(timezone.utc),
        result_json=json.dumps({"created": [], "skipped": [], "failed": []}),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    background_tasks.add_task(
        run_bulk_csv_upload, str(run.id), rows, override_duration_check, country, override_type_check
    )
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


@public_router.get("/prospects-console/us-scan/config")
async def us_scan_config() -> dict:
    """What the America console's 'Scan Zillow' panel needs to render: the
    built-in market list, defaults, and whether the proxy is configured."""
    return {
        "proxy_configured": zillow_scraper.proxy_configured(),
        "regions": [label for label, _slug in zillow_scraper.SEARCH_REGIONS],
        "min_price": us_stale_discovery.min_price_default(),
        "min_days_on_market": us_stale_discovery.min_days_default(),
    }


@public_router.post("/prospects-console/us-scan", response_model=StaleProspectDiscoveryRunResponse)
async def start_us_scan(
    payload: StaleProspectUsScanRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectDiscoveryRunResponse:
    """On-demand Zillow discovery for the America console. Unauthenticated
    like every prospects-console endpoint, so it is deliberately bounded: one
    scan at a time, and a capped candidate budget per run, because each scan
    spends residential-proxy credits."""
    if not zillow_scraper.proxy_configured():
        raise HTTPException(
            status_code=400,
            detail="ZILLOW_SCRAPER_PROXY_URL is not set on the server. Zillow blocks direct requests, so add a residential proxy URL to the backend environment first.",
        )
    if await us_stale_discovery.active_us_run_exists():
        raise HTTPException(status_code=409, detail="A Zillow scan is already running. Wait for it to finish first.")

    locations = [item.strip() for item in (payload.location_names or []) if item.strip()]
    run = StaleListingDiscoveryRun(
        status="running",
        started_at=datetime.now(timezone.utc),
        country="US",
        dry_run=payload.dry_run,
        location_names=json.dumps(locations),
        min_price=payload.min_price,
        min_days_on_market=payload.min_days_on_market,
        max_candidates=payload.max_candidates,
        max_pages_per_location=payload.max_tail_pages,
        result_json=json.dumps({"eligible": [], "created": [], "skipped": [], "failed": []}),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    background_tasks.add_task(
        us_stale_discovery.run_us_discovery,
        str(run.id),
        us_stale_discovery.UsDiscoveryParams(
            dry_run=payload.dry_run,
            location_names=locations or None,
            max_candidates=payload.max_candidates,
            max_tail_pages=payload.max_tail_pages,
            min_price=payload.min_price,
            min_days_on_market=payload.min_days_on_market,
        ),
    )
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


@public_router.get(
    "/prospects-console/prospects/bulk-upload/{run_id}",
    response_model=StaleProspectDiscoveryRunResponse,
)
async def bulk_upload_status(run_id: str, db: AsyncSession = Depends(get_db)) -> StaleProspectDiscoveryRunResponse:
    """Poll a bulk-upload run's progress. Unauthenticated, matching every
    other prospects-console endpoint on this router."""
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Run not found.")
    run = await db.get(StaleListingDiscoveryRun, run_uuid)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


def _console_list_item(prospect: StaleListingProspect) -> StaleProspectConsoleListItem:
    snapshot = json.loads(prospect.listing_snapshot_json or "{}")
    images = snapshot.get("images") if isinstance(snapshot.get("images"), list) else []
    image_url = snapshot.get("image") or (images[0] if images else None)
    return StaleProspectConsoleListItem(
        prospect_id=str(prospect.id),
        property_code=prospect.property_code,
        property_address=address_with_full_postcode(prospect.property_address, prospect.postcode),
        postcode=prospect.postcode,
        city=prospect.city,
        rightmove_url=prospect.rightmove_url,
        asking_price=prospect.asking_price,
        listing_duration_days=prospect.listing_duration_days,
        property_type=prospect.property_type,
        bedrooms=prospect.bedrooms,
        bathrooms=prospect.bathrooms,
        image_url=image_url,
        processing_status=prospect.processing_status,
        payment_status=prospect.payment_status,
        is_manual=prospect.is_manual,
        lead_source=prospect.lead_source,
        treated_at=prospect.treated_at.isoformat() if prospect.treated_at else None,
        created_at=prospect.created_at.isoformat(),
        code_looked_up_at=prospect.code_looked_up_at.isoformat() if prospect.code_looked_up_at else None,
        letter_version=prospect.letter_version,
        came_from=attribution.summary(prospect),
        test_order=attribution.is_test_order(prospect),
        trustpilot_invited_at=_iso(prospect.trustpilot_invited_at),
    )


@public_router.get("/prospects-console/prospects", response_model=StaleProspectConsoleListResponse)
async def list_console_prospects(
    db: AsyncSession = Depends(get_db),
    city: str | None = Query(default=None),
    treated: bool | None = Query(default=None),
    q: str | None = Query(default=None, description="Search property address or property code"),
    codes: str | None = Query(
        default=None,
        description="Filter to an exact set of property codes — any mix of commas/whitespace/newlines "
        "(e.g. pasted straight from a spreadsheet column). Composes with the other filters (AND), so "
        "e.g. codes + treated=false narrows a known list down to just the untreated ones.",
    ),
    has_house_number: bool | None = Query(
        default=None,
        description="true: only prospects whose property_address starts with a number (a normal "
        "'123 Some Street' address -- the common case). false: only ones that don't (named "
        "properties like 'Rose Cottage', flat-only addresses, etc.). Omit for no filtering.",
    ),
    country: str = Query(default="UK", pattern="^(UK|US)$", description="Which market's prospects to list."),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> StaleProspectConsoleListResponse:
    filters = [StaleListingProspect.country == country, StaleListingProspect.audience == "owner"]
    if city:
        filters.append(StaleListingProspect.city == city)
    if treated is True:
        filters.append(StaleListingProspect.treated_at.is_not(None))
    elif treated is False:
        filters.append(StaleListingProspect.treated_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        filters.append(
            or_(
                StaleListingProspect.property_address.ilike(like),
                StaleListingProspect.property_code.ilike(like),
                StaleListingProspect.postcode.ilike(like),
            )
        )
    if codes:
        code_list = sorted({c for raw in re.split(r"[\s,]+", codes.strip()) if (c := normalize_property_code(raw))})
        if code_list:
            filters.append(StaleListingProspect.property_code.in_(code_list))
    if has_house_number is True:
        filters.append(StaleListingProspect.property_address.op("~")(r"^\s*\d+"))
    elif has_house_number is False:
        filters.append(StaleListingProspect.property_address.op("!~")(r"^\s*\d+"))

    count_result = await db.execute(
        select(func.count()).select_from(StaleListingProspect).where(*filters)
    )
    total = int(count_result.scalar() or 0)

    result = await db.execute(
        select(StaleListingProspect)
        .where(*filters)
        .order_by(StaleListingProspect.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [_console_list_item(p) for p in result.scalars().all()]

    cities_result = await db.execute(
        select(StaleListingProspect.city)
        .where(StaleListingProspect.city.is_not(None), StaleListingProspect.country == country)
        .distinct()
        .order_by(StaleListingProspect.city.asc())
    )
    # `city` is denormalised free text — clean for the ~106 automated-discovery
    # locations (candidate.city is always one of KNOWN_LOCATIONS' own names),
    # but bulk-CSV/manual-add rows derive it by guessing the last comma part
    # of a hand-typed address, which produces postcodes ("PE2"), street names
    # ("Park Road"), counties ("West Midlands"), and marketing copy as "city"
    # values. That grew this dropdown to 700+ entries, most appearing once.
    # Confirmed live: of 727 distinct values, 443 occur exactly once. Filter
    # the dropdown to known real locations rather than every raw string ever
    # parsed — the prospects themselves aren't touched, they're still found
    # via "All locations" or the address/postcode search either way.
    _known_lower = {name.lower() for name, _ in KNOWN_LOCATIONS}
    cities = [
        c for (c,) in cities_result.all()
        if c and (country == "US" or c.strip().lower() in _known_lower)
    ]

    from app.services.property_code_capacity import TOTAL_CODES, codes_in_use

    return StaleProspectConsoleListResponse(
        items=items, total=total, cities=cities,
        property_codes_used=await codes_in_use(db), property_codes_total=TOTAL_CODES,
    )


def _prospect_funnel_status(p: StaleListingProspect) -> str:
    """Furthest stage this prospect reached. Must stay in step with
    _FUNNEL_STATUS_FILTERS, which partition the same prospects the same way."""
    if p.payment_status == "completed":
        return "paid"
    if p.checkout_visited_at is not None:
        return "reached_checkout"
    if p.contact_details_submitted_at is not None:
        return "details_submitted"
    return "looked_up"


# Mutually exclusive and together exhaustive: every looked-up prospect is in
# exactly one, so the stage counts add up to the funnel total.
# "reached_checkout": shown the checkout page (Payment, or the analyst-review funnel's
# Preview & pay) but hasn't paid; checkout_visited_at is recorded by every
# funnel's wizard (POST /prospects/checkout-visit).
_FUNNEL_STATUS_FILTERS = {
    "looked_up": lambda: and_(
        StaleListingProspect.contact_details_submitted_at.is_(None),
        StaleListingProspect.checkout_visited_at.is_(None),
        StaleListingProspect.payment_status != "completed",
    ),
    "details_submitted": lambda: and_(
        StaleListingProspect.contact_details_submitted_at.is_not(None),
        StaleListingProspect.checkout_visited_at.is_(None),
        StaleListingProspect.payment_status != "completed",
    ),
    "reached_checkout": lambda: and_(
        StaleListingProspect.checkout_visited_at.is_not(None),
        StaleListingProspect.payment_status != "completed",
    ),
    "paid": lambda: StaleListingProspect.payment_status == "completed",
}

# Which funnel a prospect came through, for the Follow Up filter: the letter
# (/check, /check/agent), the Meta (/assess/...) or Google (/g/...) ads pages,
# the analyst-review pages (/review/...) or the seller page (/sell).
_FUNNEL_SOURCE_FILTERS = {
    "letter": lambda: or_(
        StaleListingProspect.lead_source.is_(None),
        and_(
            StaleListingProspect.lead_source.not_like("meta\\_%"),
            StaleListingProspect.lead_source.not_like("google\\_%"),
            StaleListingProspect.lead_source.not_like("review\\_%"),
            StaleListingProspect.lead_source.not_like("sell\\_%"),
            StaleListingProspect.lead_source.not_like("rm\\_%"),
            StaleListingProspect.lead_source.not_like("meta2\\_%"),
            StaleListingProspect.lead_source.not_like("promo\\_%"),
            StaleListingProspect.lead_source.not_like("campaign\\_%"),
        ),
    ),
    "meta": lambda: StaleListingProspect.lead_source.like("meta\\_%"),
    "google": lambda: StaleListingProspect.lead_source.like("google\\_%"),
    "review": lambda: StaleListingProspect.lead_source.like("review\\_%"),
    "sell": lambda: StaleListingProspect.lead_source.like("sell\\_%"),
    "rm": lambda: StaleListingProspect.lead_source.like("rm\\_%"),
    "meta2": lambda: StaleListingProspect.lead_source.like("meta2\\_%"),
    "promo": lambda: StaleListingProspect.lead_source.like("promo\\_%"),
    "campaign": lambda: StaleListingProspect.lead_source.like("campaign\\_%"),
}


def _awaiting_review_filter():
    return and_(
        StaleListingProspect.payment_status == "completed",
        StaleListingProspect.analyst_review_due_at.is_not(None),
        StaleListingProspect.report_released_at.is_(None),
    )


def _addons_paid_filter():
    """Bought at least one optional service (Listing Rewrite, Relaunch
    Strategy) after their report: a paid add-on order."""
    from app.models.models import StaleProspectAddonOrder

    return StaleListingProspect.id.in_(
        select(StaleProspectAddonOrder.prospect_id).where(StaleProspectAddonOrder.status == "completed")
    )


async def _paid_addon_orders(db: AsyncSession, prospect_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The paid add-on orders of the prospects on a console page, oldest first."""
    from app.models.models import StaleProspectAddonOrder

    if not prospect_ids:
        return {}
    rows = (await db.execute(
        select(StaleProspectAddonOrder)
        .where(StaleProspectAddonOrder.prospect_id.in_(prospect_ids), StaleProspectAddonOrder.status == "completed")
        .order_by(StaleProspectAddonOrder.paid_at.asc().nulls_last(), StaleProspectAddonOrder.created_at.asc())
    )).scalars().all()
    out: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for order in rows:
        try:
            items = json.loads(order.items_json or "[]")
        except ValueError:
            items = []
        out.setdefault(order.prospect_id, []).append({
            "items": [str(i.get("name") or i.get("key")) for i in items if isinstance(i, dict) and (i.get("name") or i.get("key"))],
            "amount": order.amount,
            "currency": order.currency,
            "payment_method": order.payment_method,
            "reference": order.reference,
            "paid_at": _iso(order.paid_at or order.created_at),
            "team_emailed_at": _iso(order.team_emailed_at),
            "came_from": attribution.order_summary(order),
        })
    return out


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# ── Compare report models (console > Compare models) ─────────────────────
# Admin only: a run spends money on the OpenAI account.


@admin_router.get("/prospects-console/model-comparison/models")
async def model_comparison_models(_admin=Depends(require_admin)) -> dict[str, Any]:
    from app.services import model_comparison

    try:
        available = await model_comparison.openai_models()
        error = None
    except Exception as exc:  # noqa: BLE001
        available, error = [], str(exc)[:200]
    return {
        "current": {"provider": model_comparison.CURRENT[0], "model": model_comparison.CURRENT[1]},
        "openai_models": available,
        "openai_configured": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
        "error": error,
        "suggested": [m for m in model_comparison.SUGGESTED if m in available],
        "prices": model_comparison.PRICES,
        "prices_as_of": model_comparison.PRICES_AS_OF,
    }


@admin_router.get("/prospects-console/model-comparison")
async def model_comparison_status(_admin=Depends(require_admin)) -> dict[str, Any]:
    from app.services import model_comparison

    state = await model_comparison.load_state()
    return {**state, "running": model_comparison.is_running(state), "summary": model_comparison.summary(state)}


@admin_router.post("/prospects-console/model-comparison")
async def model_comparison_start(payload: dict[str, Any], _admin=Depends(require_admin)) -> dict[str, Any]:
    """Start a run: the current model plus up to two OpenAI models, on
    5-30 recent listings."""
    from app.services import model_comparison

    if model_comparison.is_running(await model_comparison.load_state()):
        raise HTTPException(status_code=409, detail="A comparison is already running.")
    wanted = [str(m) for m in (payload.get("models") or []) if isinstance(m, str)][:2]
    available = set(await model_comparison.openai_models())
    unknown = [m for m in wanted if m not in available]
    if not wanted or unknown:
        raise HTTPException(status_code=422, detail=f"Choose one or two OpenAI models your key can use{': ' + ', '.join(unknown) if unknown else ''}.")
    try:
        limit = max(5, min(30, int(payload.get("listings") or 25)))
    except (TypeError, ValueError):
        limit = 25
    models = [model_comparison.CURRENT] + [("openai", m) for m in dict.fromkeys(wanted)]
    model_comparison.start(models, limit)
    return {"started": True, "models": [m for _p, m in models], "listings": limit}


# When the report checks (report_guard.py) went live: free previews seen
# before this showed the AI's text unchecked.
_REPORT_CHECKS_LIVE_AT = datetime(2026, 10, 31, tzinfo=timezone.utc)


def _funnel_of(lead_source: str | None) -> str:
    for name in ("meta", "google", "review", "sell", "rm", "meta2", "promo", "campaign"):
        if (lead_source or "").startswith(f"{name}_"):
            return name
    return "letter"


@public_router.get("/prospects-console/rewrite-reports-v2")
async def rewrite_reports_v2_status() -> dict[str, Any]:
    """Progress of the 20-factor rewrite over the latest 100 unpaid reports."""
    from app.services import report_v2_migration

    return await report_v2_migration.status()


@public_router.post("/prospects-console/rewrite-reports-v2")
async def rewrite_reports_v2_run(
    limit: int = Query(default=0, ge=0, le=100),
) -> dict[str, Any]:
    """Rewrite one batch of the latest 100 unpaid reports into the 20-factor
    structure (homeowner and agent, UK; paid and analyst-edited ones skipped).
    Click again until it reports done. This makes billed AI calls."""
    from app.services import report_v2_migration

    return await report_v2_migration.run_batch(limit=limit or report_v2_migration.BATCH_SIZE)


@public_router.get("/prospects-console/upgrade-reports-v2")
async def upgrade_reports_v2_status() -> dict[str, Any]:
    """How many 20-factor reports from the first writer still need rebuilding."""
    from app.services import report_v2_migration

    return await report_v2_migration.upgrade_status()


@public_router.post("/prospects-console/upgrade-reports-v2")
async def upgrade_reports_v2_run(limit: int = Query(default=0, ge=0, le=100)) -> dict[str, Any]:
    """Rebuild one batch of 20-factor reports written by the first writer, paid
    ones included (they get the full write again). Click until done. Billed."""
    from app.services import report_v2_migration

    return await report_v2_migration.run_upgrade_batch(limit=limit or report_v2_migration.BATCH_SIZE)


@public_router.post("/prospects-console/prospects/{prospect_id}/rebuild-report")
async def rebuild_console_prospect_report(prospect_id: str) -> dict[str, Any]:
    """Rebuild one property's 20-factor report now with the current writer
    (and the full paid write if it's been bought). Billed AI calls."""
    from app.services import report_v2_migration

    try:
        pid = uuid.UUID(prospect_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Prospect not found.") from exc
    result = await report_v2_migration.rebuild_one_now(pid)
    if result.get("error") == "not found":
        raise HTTPException(status_code=404, detail="Prospect not found.")
    return result


@public_router.post("/prospects-console/prospects/{prospect_id}/write-full-report")
async def write_console_locked_paid_report(prospect_id: str) -> dict[str, Any]:
    """Write an unpaid property's full paid report now, kept locked until they
    pay (it opens at once when they do). Read it with full-report.pdf. Billed
    AI calls."""
    from app.services import report_v2_migration

    try:
        pid = uuid.UUID(prospect_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Prospect not found.") from exc
    result = await report_v2_migration.write_locked_paid_report(pid)
    if result.get("error") == "not found":
        raise HTTPException(status_code=404, detail="Prospect not found.")
    return result


def _dataset_filters(
    date_from: str | None, date_to: str | None, channel: str | None, region: str | None, district: str | None,
    property_type: str | None, price_band: str | None, audience: str | None, report_format: str | None,
    funnel: str | None, include_copies: bool, country: str,
) -> dict[str, Any]:
    def day(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value[:10]).replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Dates are YYYY-MM-DD.") from exc

    return {"date_from": day(date_from), "date_to": day(date_to), "channel": channel, "region": region,
            "district": district, "property_type": property_type, "price_band": price_band, "audience": audience,
            "report_format": report_format, "funnel": funnel, "include_copies": include_copies, "country": country}


@public_router.get("/prospects-console/dataset/stats")
async def dataset_stats(
    date_from: str | None = Query(default=None), date_to: str | None = Query(default=None),
    channel: str | None = Query(default=None), region: str | None = Query(default=None),
    district: str | None = Query(default=None, max_length=8), property_type: str | None = Query(default=None),
    price_band: str | None = Query(default=None), audience: str | None = Query(default=None, pattern="^(owner|agent)$"),
    report_format: str | None = Query(default=None, pattern="^(v1|v2|none)$"),
    funnel: str | None = Query(default=None, pattern="^(all|engaged|paid)$"),
    include_copies: bool = Query(default=False), country: str = Query(default="UK", pattern="^(UK|US)$"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """The in-house assessment dataset's statistics (assessment_dataset.py):
    what the reports found, across every assessment, filtered. Open to anyone
    with the console link, like the console itself: it holds no personal details."""
    from app.services import assessment_dataset

    filters = _dataset_filters(date_from, date_to, channel, region, district, property_type, price_band, audience,
                               report_format, funnel, include_copies, country)
    return await assessment_dataset.stats(db, filters)


@public_router.get("/prospects-console/dataset/export.csv")
async def dataset_export(
    date_from: str | None = Query(default=None), date_to: str | None = Query(default=None),
    channel: str | None = Query(default=None), region: str | None = Query(default=None),
    district: str | None = Query(default=None, max_length=8), property_type: str | None = Query(default=None),
    price_band: str | None = Query(default=None), audience: str | None = Query(default=None, pattern="^(owner|agent)$"),
    report_format: str | None = Query(default=None, pattern="^(v1|v2|none)$"),
    funnel: str | None = Query(default=None, pattern="^(all|engaged|paid)$"),
    include_copies: bool = Query(default=False), country: str = Query(default="UK", pattern="^(UK|US)$"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """The filtered dataset as CSV, one row per assessment (no personal details)."""
    from app.services import assessment_dataset

    filters = _dataset_filters(date_from, date_to, channel, region, district, property_type, price_band, audience,
                               report_format, funnel, include_copies, country)
    rows = await assessment_dataset.load_rows(db, filters)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(
        content=assessment_dataset.export_csv(rows), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="havlo-assessments-{stamp}.csv"',
                 "Cache-Control": "no-store"},
    )


@admin_router.post("/prospects-console/dataset/sync")
async def dataset_sync(_admin=Depends(require_admin)) -> dict[str, Any]:
    """Pull new and changed assessments into the dataset now (it also runs by
    itself every few minutes)."""
    from app.services import assessment_dataset

    return await assessment_dataset.run_sync()


@admin_router.get("/prospects-console/meta-audience.csv")
async def meta_audience_export(db: AsyncSession = Depends(get_db), _admin=Depends(require_admin)) -> Response:
    """Everyone who left their details on a seller page and didn't buy, as a
    customer list for Meta's audiences (meta_audience.py). Admin only."""
    from app.services import meta_audience

    audience = await meta_audience.rows(db)
    logger.info("Meta audience exported: %d people.", len(audience))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(content=meta_audience.to_csv(audience), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="havlo-meta-audience-{stamp}.csv"',
                             "Cache-Control": "no-store"})


@admin_router.get("/prospects-console/meta-buyers.csv")
async def meta_buyers_export(db: AsyncSession = Depends(get_db), _admin=Depends(require_admin)) -> Response:
    """Every homeowner who has bought a report, in the same format, so Meta
    keeps them out of the ads for new customers too (meta_audience.buyers). Admin only."""
    from app.services import meta_audience

    audience = await meta_audience.buyers(db)
    logger.info("Meta buyers list exported: %d people.", len(audience))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(content=meta_audience.to_csv(audience), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="havlo-meta-buyers-{stamp}.csv"',
                             "Cache-Control": "no-store"})


class AgencyPromoCreate(BaseModel):
    agency_name: str = Field(..., min_length=1, max_length=255)
    max_uses: int = Field(..., ge=1, le=10000)
    code: Optional[str] = Field(None, max_length=30)


class AgencyPromoUpdate(BaseModel):
    max_uses: Optional[int] = Field(None, ge=1, le=10000)
    active: Optional[bool] = None


def _agency_promo_row(row: AgencyPromoCode) -> dict[str, Any]:
    return {
        "id": str(row.id), "code": row.code, "agency_name": row.agency_name,
        "max_uses": row.max_uses, "used_count": row.used_count,
        "remaining": max(row.max_uses - row.used_count, 0), "active": row.active,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
    }


# Agency promo codes (console "Promo codes" tab; app/services/agency_promo.py).
# Open without a sign-in or code, like the console's other tabs: the user's
# choice (Dec 2026), knowing anyone who finds the console could make codes.
@public_router.get("/prospects-console/promo-codes")
async def list_agency_promo_codes(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    rows = (await db.execute(select(AgencyPromoCode).order_by(AgencyPromoCode.created_at.desc()))).scalars().all()
    return {"codes": [_agency_promo_row(r) for r in rows]}


@public_router.get("/prospects-console/promo-codes/suggest")
async def suggest_agency_promo_code(
    agency_name: str = Query(..., min_length=1, max_length=255),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    return {"code": await agency_promo.suggest_code(db, agency_name)}


@public_router.post("/prospects-console/promo-codes")
async def create_agency_promo_code(
    payload: AgencyPromoCreate, db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    name = payload.agency_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Enter the agency's name.")
    code = agency_promo.normalize(payload.code) or await agency_promo.suggest_code(db, name)
    if not agency_promo.CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="A code is 3 to 30 letters and numbers, with no spaces or symbols.")
    if code == agency_promo.normalize(get_settings().STALE_PROSPECT_PROMO_CODE):
        raise HTTPException(status_code=409, detail=f"{code} is already in use. Try another code.")
    if (await db.execute(select(AgencyPromoCode.id).where(AgencyPromoCode.code == code))).first():
        raise HTTPException(status_code=409, detail=f"{code} is already in use. Try another code.")
    row = AgencyPromoCode(code=code, agency_name=name, max_uses=payload.max_uses, used_count=0, active=True)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _agency_promo_row(row)


@public_router.patch("/prospects-console/promo-codes/{code_id}")
async def update_agency_promo_code(
    code_id: str, payload: AgencyPromoUpdate, db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        row = await db.get(AgencyPromoCode, uuid.UUID(code_id))
    except ValueError:
        row = None
    if row is None:
        raise HTTPException(status_code=404, detail="Promo code not found.")
    if payload.max_uses is not None:
        if payload.max_uses < row.used_count:
            raise HTTPException(status_code=400, detail=f"{row.used_count} reports have already been unlocked with {row.code}.")
        row.max_uses = payload.max_uses
    if payload.active is not None:
        row.active = payload.active
    await db.commit()
    await db.refresh(row)
    return _agency_promo_row(row)


# Read-only, and open like the console's other tabs (the user's choice, Dec 2026).
@public_router.get("/prospects-console/market-listings/track-records")
async def market_track_records(
    area: str = Query(default="", max_length=8), property_type: str = Query(default="", max_length=20),
    min_price: int | None = Query(default=None, ge=0), max_price: int | None = Query(default=None, ge=0),
    bedrooms: int | None = Query(default=None, ge=1, le=10), months: int = Query(default=12, ge=1, le=60),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Every Rightmove listing and agent the platform has seen
    (listing_records.py), and each branch's track record: how many of its
    listings agreed a sale within 180 days. For the agent referral service."""
    from app.services import listing_records

    return await listing_records.track_records(
        db, area=area, months=months, property_type=property_type, min_price=min_price, max_price=max_price,
        bedrooms=bedrooms)


@public_router.get("/prospects-console/report-accuracy")
async def report_accuracy(
    db: AsyncSession = Depends(get_db),
    country: str = Query(default="UK", pattern="^(UK|US)$"),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> dict[str, Any]:
    """How many free previews people saw before the report checks contained a
    claim the checks now remove, and whether those people paid less often.
    Runs today's checks over the first three findings each prospect was
    shown (the stored preview). Reports an analyst edited are left out."""
    from app.services import report_guard, report_regeneration
    from app.services.stale_prospect_service import _safe_json, prospect_report_facts

    # Rewritten reports: judge the preview people actually saw (kept aside).
    saw_before = await report_regeneration.backup()
    rows = (await db.execute(
        select(StaleListingProspect)
        .where(
            StaleListingProspect.contact_details_submitted_at.is_not(None),
            StaleListingProspect.country == country,
            StaleListingProspect.agent_edited_report_json.is_(None),
        )
        .order_by(StaleListingProspect.contact_details_submitted_at.desc())
        .limit(limit)
    )).scalars().all()

    def bucket() -> dict[str, int]:
        return {"previews": 0, "paid": 0}

    groups = {"affected": bucket(), "clean": bucket()}
    funnels: dict[str, dict[str, dict[str, int]]] = {}
    rules: dict[str, int] = {}
    examples: list[dict[str, Any]] = []
    after = bucket()
    for p in rows:
        seen_at = p.contact_details_submitted_at
        if seen_at.tzinfo is None:
            seen_at = seen_at.replace(tzinfo=timezone.utc)
        if seen_at >= _REPORT_CHECKS_LIVE_AT:
            # Only checked reports since: the before/after payment rates are
            # the real test of whether bad claims cost sales.
            after["previews"] += 1
            after["paid"] += int(p.payment_status == "completed")
            continue
        original = saw_before.get(str(p.id)) or {}
        report = _safe_json(original.get("report_json") or p.report_json)
        preview_seen = _safe_json(original.get("preview_json") or p.preview_json)
        shown = (preview_seen.get("key_issues") or report.get("key_findings") or [])[:3]
        if not shown:
            continue
        removed: list[dict[str, Any]] = []
        report_guard.clean_findings(shown, prospect_report_facts(p, report), removed)
        removed = [r for r in removed if r["rule"] != "emptied"]
        key = "affected" if removed else "clean"
        paid = p.payment_status == "completed"
        funnel = funnels.setdefault(_funnel_of(p.lead_source), {"affected": bucket(), "clean": bucket()})
        for target in (groups[key], funnel[key]):
            target["previews"] += 1
            target["paid"] += int(paid)
        for rule in {r["rule"] for r in removed}:
            rules[rule] = rules.get(rule, 0) + 1
        if removed and len(examples) < 15:
            examples.append({
                "property_code": p.property_code,
                "address": p.property_address,
                "funnel": _funnel_of(p.lead_source),
                "paid": paid,
                "seen_at": seen_at.isoformat(),
                "removed": removed[:4],
            })
    return {
        "country": country,
        "checks_live_at": _REPORT_CHECKS_LIVE_AT.isoformat(),
        "before_checks": groups,
        "seen_after_checks": after["previews"],
        "after_checks": after,
        "by_funnel": funnels,
        "by_rule": dict(sorted(rules.items(), key=lambda item: -item[1])),
        "examples": examples,
        "limited_to": limit,
        "regeneration": await report_regeneration.status(),
    }


@public_router.get("/prospects-console/abandoned", response_model=StaleProspectAbandonedResponse)
async def list_abandoned_prospects(
    db: AsyncSession = Depends(get_db),
    include_unsubscribed: bool = Query(default=False),
    stage: str | None = Query(
        default=None,
        description="Funnel stage to filter to: looked_up | details_submitted | reached_checkout | paid. "
        "Omit for every stage.",
    ),
    source: str | None = Query(
        default=None, description="Funnel to filter to: letter | meta | google | review | sell | rm | meta2 | promo | campaign. Omit for every funnel."
    ),
    audience: str | None = Query(default=None, pattern="^(owner|agent)$", description="Homeowners or agencies only."),
    awaiting_review: bool = Query(
        default=False, description="Only paid analyst-review reports still held for the analyst."
    ),
    addons_paid: bool = Query(
        default=False, description="Only people who've paid for an optional service (Listing Rewrite, Relaunch Strategy)."
    ),
    include_tests: bool = Query(
        default=False, description="Include leads marked as tests (left out of the list and the counts otherwise)."
    ),
    q: str | None = Query(default=None, description="Search property address, property code, contact name, or contact email"),
    country: str = Query(default="UK", pattern="^(UK|US)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> StaleProspectAbandonedResponse:
    """Every prospect a customer actually interacted with by code/token —
    the Follow Up console worklist. Covers the full funnel from "just
    looked up the code" through details-submitted-but-unpaid and paid;
    `stage` narrows to one of those, and stage_counts gives every stage's
    size under the same search/unsubscribe filters. Excludes anyone who's
    unsubscribed unless include_unsubscribed is set, since they've
    explicitly opted out of further contact."""
    if stage is not None and stage not in _FUNNEL_STATUS_FILTERS:
        raise HTTPException(status_code=422, detail=f"stage must be one of {sorted(_FUNNEL_STATUS_FILTERS)}.")
    if source is not None and source not in _FUNNEL_SOURCE_FILTERS:
        raise HTTPException(status_code=422, detail=f"source must be one of {sorted(_FUNNEL_SOURCE_FILTERS)}.")

    filters = [StaleListingProspect.code_looked_up_at.is_not(None), StaleListingProspect.country == country]
    if source:
        filters.append(_FUNNEL_SOURCE_FILTERS[source]())
    if audience:
        filters.append(StaleListingProspect.audience == audience)
    if not include_unsubscribed:
        filters.append(StaleListingProspect.unsubscribed_at.is_(None))
    if not include_tests:
        filters.append(StaleListingProspect.test_lead_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        filters.append(
            or_(
                StaleListingProspect.property_address.ilike(like),
                StaleListingProspect.property_code.ilike(like),
                StaleListingProspect.contact_name.ilike(like),
                StaleListingProspect.contact_email.ilike(like),
                StaleListingProspect.rightmove_url.ilike(like),
                StaleListingProspect.agent_account_id.in_(
                    select(StaleAgentAccount.id).where(StaleAgentAccount.agent_code.ilike(like))
                ),
            )
        )

    stage_counts = {name: 0 for name in _FUNNEL_STATUS_FILTERS}
    for name, stage_filter in _FUNNEL_STATUS_FILTERS.items():
        stage_result = await db.execute(
            select(func.count()).select_from(StaleListingProspect).where(*filters, stage_filter())
        )
        stage_counts[name] = int(stage_result.scalar() or 0)
    awaiting_result = await db.execute(
        select(func.count()).select_from(StaleListingProspect).where(*filters, _awaiting_review_filter())
    )
    awaiting_count = int(awaiting_result.scalar() or 0)
    addons_result = await db.execute(
        select(func.count()).select_from(StaleListingProspect).where(*filters, _addons_paid_filter())
    )
    addons_count = int(addons_result.scalar() or 0)

    if stage:
        filters.append(_FUNNEL_STATUS_FILTERS[stage]())
    if awaiting_review:
        filters.append(_awaiting_review_filter())
    if addons_paid:
        filters.append(_addons_paid_filter())
    count_result = await db.execute(
        select(func.count()).select_from(StaleListingProspect).where(*filters)
    )
    total = int(count_result.scalar() or 0)

    emails_sent_count = (
        select(func.count())
        .select_from(StaleProspectAbandonmentEmail)
        .where(StaleProspectAbandonmentEmail.prospect_id == StaleListingProspect.id)
        .correlate(StaleListingProspect)
        .scalar_subquery()
    )
    sms_sent_count = (
        select(func.count())
        .select_from(StaleProspectAbandonmentSms)
        .where(StaleProspectAbandonmentSms.prospect_id == StaleListingProspect.id)
        .correlate(StaleListingProspect)
        .scalar_subquery()
    )
    # Most recent thing that actually happened, whichever stage it was —
    # a NULL contact_details_submitted_at (e.g. a looked-up-only prospect)
    # would otherwise sort first under a plain DESC order.
    last_activity_at = func.coalesce(
        StaleListingProspect.unlocked_at,
        StaleListingProspect.checkout_visited_at,
        StaleListingProspect.contact_details_submitted_at,
        StaleListingProspect.property_confirmed_at,
        StaleListingProspect.code_looked_up_at,
    )
    result = await db.execute(
        select(StaleListingProspect, emails_sent_count, sms_sent_count)
        .where(*filters)
        .order_by(last_activity_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = result.all()
    # An agency's copy carries the agency it belongs to; show that agency's
    # code alongside the property code, as owner lookups show theirs.
    account_ids = {p.agent_account_id for p, _, _ in rows if p.agent_account_id}
    agent_codes: dict[uuid.UUID, str] = {}
    if account_ids:
        code_rows = await db.execute(
            select(StaleAgentAccount.id, StaleAgentAccount.agent_code).where(StaleAgentAccount.id.in_(account_ids))
        )
        agent_codes = {account_id: code for account_id, code in code_rows.all()}
    addon_orders = await _paid_addon_orders(db, [p.id for p, _, _ in rows])
    items = [
        StaleProspectAbandonedItem(
            prospect_id=str(p.id),
            property_code=p.property_code,
            property_address=address_with_full_postcode(p.property_address, p.postcode),
            postcode=p.postcode,
            city=p.city,
            asking_price=p.asking_price,
            contact_name=p.contact_name,
            contact_email=p.contact_email,
            contact_phone=p.contact_phone,
            payment_status=p.payment_status,
            status=_prospect_funnel_status(p),
            code_looked_up_at=p.code_looked_up_at.isoformat() if p.code_looked_up_at else None,
            property_confirmed_at=p.property_confirmed_at.isoformat() if p.property_confirmed_at else None,
            contact_details_submitted_at=p.contact_details_submitted_at.isoformat() if p.contact_details_submitted_at else None,
            abandonment_emails_sent=emails_sent,
            abandonment_sms_sent=sms_sent,
            unsubscribed_at=p.unsubscribed_at.isoformat() if p.unsubscribed_at else None,
            sms_unsubscribed_at=p.sms_unsubscribed_at.isoformat() if p.sms_unsubscribed_at else None,
            sms_stopped_at=p.sms_stopped_at.isoformat() if p.sms_stopped_at else None,
            sms_stopped_reason=p.sms_stopped_reason,
            treated_at=p.treated_at.isoformat() if p.treated_at else None,
            audience=p.audience or "owner",
            agent_company=(p.agent_brand or p.agent_company_name) if p.audience == "agent" else None,
            agent_code=agent_codes.get(p.agent_account_id) if p.agent_account_id else None,
            lead_source=p.lead_source if p.lead_source in ads_funnel.NURTURED_LEAD_SOURCES else None,
            rightmove_url=p.rightmove_url if p.lead_source in ads_funnel.NURTURED_LEAD_SOURCES else None,
            checkout_visited_at=_iso(p.checkout_visited_at),
            unlocked_at=_iso(p.unlocked_at),
            analyst_review_due_at=_iso(p.analyst_review_due_at),
            report_released_at=_iso(p.report_released_at),
            report_ready_emailed_at=_iso(p.report_ready_emailed_at),
            addon_orders=addon_orders.get(p.id, []),
            came_from=attribution.summary(p),
            test_order=attribution.is_test_order(p),
            test_lead=p.test_lead_at is not None,
            trustpilot_invited_at=_iso(p.trustpilot_invited_at),
        )
        for p, emails_sent, sms_sent in rows
    ]
    return StaleProspectAbandonedResponse(
        items=items, total=total, stage_counts=stage_counts, awaiting_review=awaiting_count, addons_paid=addons_count,
    )


@public_router.post(
    "/prospects-console/prospects/{prospect_id}/release-report",
    response_model=StaleProspectReleaseReportResponse,
)
async def release_console_prospect_report(
    prospect_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectReleaseReportResponse:
    """"Release now" for an analyst-review funnel report held for the analyst:
    opens it to the customer and emails them its link straight away, rather
    than waiting out the 48 hours (app/services/analyst_review.py)."""
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")
    if prospect.payment_status != "completed":
        raise HTTPException(status_code=409, detail="This report hasn't been paid for yet.")
    released = analyst_review.release(prospect)
    await db.commit()
    if prospect.report_released_at is not None:
        background_tasks.add_task(analyst_review.deliver_report_ready, prospect.id)
    return StaleProspectReleaseReportResponse(
        prospect_id=str(prospect.id), released=released, report_released_at=_iso(prospect.report_released_at)
    )


@public_router.get("/prospects-console/prospects/{prospect_id}", response_model=StaleProspectConsoleDetail)
async def get_console_prospect(prospect_id: str, db: AsyncSession = Depends(get_db)) -> StaleProspectConsoleDetail:
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    base = _console_list_item(prospect)
    return StaleProspectConsoleDetail(
        **base.model_dump(),
        listing_snapshot=json.loads(prospect.listing_snapshot_json or "{}"),
        report_data=json.loads(current_report_json(prospect) or "{}"),
        is_edited=bool(prospect.agent_edited_report_json),
        letter_pdf_path=prospect.letter_pdf_path,
        contact_name=prospect.contact_name,
        contact_email=prospect.contact_email,
        contact_phone=prospect.contact_phone,
    )


@public_router.post("/prospects-console/prospects/{prospect_id}/test-lead")
async def mark_console_test_lead(prospect_id: str, test: bool = Query(default=True),
                                 db: AsyncSession = Depends(get_db)) -> dict:
    """Mark a lead as a test (or not): a test is left out of the Follow Up list
    and counts and is never counted as a sale (attribution.is_test_order)."""
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")
    prospect.test_lead_at = (prospect.test_lead_at or datetime.now(timezone.utc)) if test else None
    await db.commit()
    return {"prospect_id": prospect_id, "test_lead": prospect.test_lead_at is not None}


@public_router.patch("/prospects-console/prospects/{prospect_id}/report", response_model=StaleProspectConsoleDetail)
async def update_console_prospect_report(
    prospect_id: str,
    payload: StaleProspectConsoleEditRequest,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectConsoleDetail:
    """Saves an edit as agent_edited_report_json (report_json, the original
    AI output, is never overwritten) and regenerates the letter PDF from the
    edited data — see current_report_json for the read-side precedence."""
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    prospect.agent_edited_report_json = json.dumps(payload.report_data, ensure_ascii=False)
    try:
        # generate_letter_pdf needs the raw QR token, and only hashes are
        # stored, so regenerating means issuing a fresh one. Any earlier
        # token keeps working -- see StaleListingProspect.qr_token_hashes.
        new_token = create_access_token()
        record_qr_token(prospect, new_token)
        # generate_letter_pdf is synchronous (ReportLab drawing plus a
        # blocking httpx.get for the listing photo) — running it directly
        # in this async endpoint blocks the whole worker's event loop for
        # as long as it takes. to_thread hands it to a worker thread
        # instead; wait_for is a hard backstop so a genuinely stuck photo
        # fetch (its own 5s timeout notwithstanding) can never hang this
        # request indefinitely — it just skips the letter this time.
        letter_path = await asyncio.wait_for(
            asyncio.to_thread(generate_letter_pdf, prospect, new_token, _frontend_base_url()),
            timeout=20.0,
        )
        prospect.letter_pdf_path = letter_path
    except Exception as exc:
        logger.warning("Letter regeneration failed for prospect %s after report edit: %s", prospect_id, exc)
    await db.commit()
    await db.refresh(prospect)

    base = _console_list_item(prospect)
    return StaleProspectConsoleDetail(
        **base.model_dump(),
        listing_snapshot=json.loads(prospect.listing_snapshot_json or "{}"),
        report_data=json.loads(current_report_json(prospect) or "{}"),
        is_edited=bool(prospect.agent_edited_report_json),
        letter_pdf_path=prospect.letter_pdf_path,
        contact_name=prospect.contact_name,
        contact_email=prospect.contact_email,
        contact_phone=prospect.contact_phone,
    )


@public_router.patch("/prospects-console/prospects/{prospect_id}/address", response_model=StaleProspectConsoleDetail)
async def update_console_prospect_address(
    prospect_id: str,
    payload: StaleProspectConsoleAddressEditRequest,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectConsoleDetail:
    """Lets an admin correct property_address by hand — e.g. a scraped
    displayAddress that's missing the house number/name a scrape or manual
    typo got wrong. property_address is the single source every other
    surface reads from (the letter PDF, the full report PDF, the QR
    landing page's own lookup, the console list/detail views), so editing
    it here is enough for all of them EXCEPT the already-generated letter
    PDF file sitting on disk (download_console_letter_pdf serves that file
    as-is if one already exists) — same regenerate-immediately pattern as
    update_console_prospect_report above, including issuing a fresh QR
    token, so a letter already printed against the old address doesn't
    keep pointing at a now-stale one.

    Also re-derives postcode/city from the new text (best-effort, same
    heuristic as the manual-create form) since those are denormalised
    columns used for search and the console's location filter — leaving
    them at their old values after an address edit would silently
    mismatch the two."""
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    address = payload.property_address.strip()
    if not address:
        raise HTTPException(status_code=400, detail="Address cannot be empty.")

    prospect.property_address = address
    postcode, city = _derive_postcode_and_city(address)
    if postcode:
        prospect.postcode = postcode
    if city:
        prospect.city = city

    try:
        new_token = create_access_token()
        record_qr_token(prospect, new_token)
        letter_path = await asyncio.wait_for(
            asyncio.to_thread(generate_letter_pdf, prospect, new_token, _frontend_base_url()),
            timeout=20.0,
        )
        prospect.letter_pdf_path = letter_path
    except Exception as exc:
        logger.warning("Letter regeneration failed for prospect %s after address edit: %s", prospect_id, exc)
    await db.commit()
    await db.refresh(prospect)

    base = _console_list_item(prospect)
    return StaleProspectConsoleDetail(
        **base.model_dump(),
        listing_snapshot=json.loads(prospect.listing_snapshot_json or "{}"),
        report_data=json.loads(current_report_json(prospect) or "{}"),
        is_edited=bool(prospect.agent_edited_report_json),
        letter_pdf_path=prospect.letter_pdf_path,
        contact_name=prospect.contact_name,
        contact_email=prospect.contact_email,
        contact_phone=prospect.contact_phone,
    )


@public_router.patch("/prospects-console/prospects/{prospect_id}/treated", response_model=StaleProspectConsoleListItem)
async def set_console_prospect_treated(
    prospect_id: str,
    payload: StaleProspectConsoleTreatedRequest,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectConsoleListItem:
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    prospect.treated_at = datetime.now(timezone.utc) if payload.treated else None
    await db.commit()
    await db.refresh(prospect)
    return _console_list_item(prospect)


# Wrong delete codes per client, so the short code can't simply be guessed
# against this unauthenticated endpoint: 5 misses locks that client out for
# 15 minutes. In-process only — fine for a single API instance.
_DELETE_MAX_FAILURES = 5
_DELETE_LOCKOUT_SECONDS = 15 * 60
_delete_failures: dict[str, list[float]] = {}


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _recent_delete_failures(client: str) -> list[float]:
    cutoff = time.monotonic() - _DELETE_LOCKOUT_SECONDS
    recent = [t for t in _delete_failures.get(client, []) if t > cutoff]
    if recent:
        _delete_failures[client] = recent
    else:
        _delete_failures.pop(client, None)
    return recent


@public_router.post("/prospects-console/prospects/{prospect_id}/delete", response_model=StaleProspectConsoleDeleteResponse)
async def delete_console_prospect(
    prospect_id: str,
    payload: StaleProspectConsoleDeleteRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectConsoleDeleteResponse:
    """Permanently delete a prospect (e.g. one created or looked up while
    testing) with its report, letter, follow-up log and monitor. Needs the
    delete code (STALE_PROSPECT_DELETE_CODE). Deleting an owner prospect
    leaves any agency copies of it in place; delete those separately."""
    client = _client_key(request)
    if len(_recent_delete_failures(client)) >= _DELETE_MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many wrong codes. Try again in 15 minutes.")
    configured = get_settings().STALE_PROSPECT_DELETE_CODE.strip()
    submitted = payload.code.strip()
    if not configured or not hmac.compare_digest(submitted.encode(), configured.encode()):
        _delete_failures.setdefault(client, []).append(time.monotonic())
        raise HTTPException(status_code=403, detail="That delete code is not correct.")

    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    # The foreign keys cascade in Postgres, but remove dependents explicitly
    # so this also holds where cascades aren't enforced (e.g. SQLite).
    monitor_ids = select(StaleListingMonitor.id).where(StaleListingMonitor.prospect_id == prospect.id)
    await db.execute(delete(StaleListingMonitorEvent).where(StaleListingMonitorEvent.monitor_id.in_(monitor_ids)))
    await db.execute(delete(StaleListingMonitor).where(StaleListingMonitor.prospect_id == prospect.id))
    await db.execute(delete(StaleProspectAbandonmentEmail).where(StaleProspectAbandonmentEmail.prospect_id == prospect.id))
    await db.execute(delete(StaleProspectAbandonmentSms).where(StaleProspectAbandonmentSms.prospect_id == prospect.id))
    await db.execute(delete(StaleProspectPostPurchaseEmail).where(StaleProspectPostPurchaseEmail.prospect_id == prospect.id))
    await db.delete(prospect)
    await db.commit()
    logger.info("Prospect %s (%s) deleted from the prospects console.", prospect_id, prospect.property_code)
    return StaleProspectConsoleDeleteResponse(deleted=True, prospect_id=prospect_id)


@public_router.get("/prospects-console/prospects/{prospect_id}/letter.pdf")
async def download_console_letter_pdf(prospect_id: str, db: AsyncSession = Depends(get_db)) -> FileResponse:
    """Serves the letter PDF, regenerating it first if it's not sitting on
    disk. There was previously no way to reach this file over HTTP at all
    — every prior delivery path (send_prospect_letter_to_admin) reads it
    straight off disk into an email attachment in the same request/
    background task that just generated it, so this is the first thing
    that ever tries to read a letter PDF that might be from a while ago.

    Railway's filesystem is ephemeral per deploy — a PDF generated by an
    earlier container is simply gone once that container's been replaced,
    regardless of how recently the prospect itself was created. Since the
    letter is fully deterministic from the current report data plus a
    token, regenerating it here is simpler and more correct than trying to
    keep the file alive with persistent storage: it's a cheap derived
    artifact, not something that needs to durably exist.
    """
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    # Regenerate-if-needed (missing from disk, or this is the first real
    # download so the print date needs to lock in now) is shared with the
    # bulk letters-ZIP job — see ensure_letter_pdf_path's docstring.
    try:
        path = await ensure_letter_pdf_path(db, prospect)
        await db.commit()
        await db.refresh(prospect)
    except Exception as exc:
        logger.warning("On-demand letter regeneration failed for prospect %s: %s", prospect_id, exc)
        raise HTTPException(status_code=500, detail="Could not generate the letter PDF — try again in a moment.") from exc

    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"Havlo-letter-{prospect.property_code}.pdf",
        # Without this, browsers (and target="_blank" tab-reuse in
        # particular) can serve a cached copy of this same stable URL
        # instead of re-fetching — confirmed live: after an admin edits
        # the report and the letter is genuinely regenerated on disk, the
        # console kept showing the pre-edit PDF because the browser never
        # asked the server for it again.
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@public_router.get("/prospects-console/prospects/{prospect_id}/full-report.pdf")
async def download_console_full_report_pdf(prospect_id: str, db: AsyncSession = Depends(get_db)) -> FileResponse:
    """Serves the Full Property Assessment report as a real PDF (built with
    ReportLab — see generate_full_report_pdf's docstring), replacing the
    console's previous "Print / save full report as PDF" button, which just
    called window.print() on the on-screen preview modal — a plain browser
    print of a page never laid out for paper, producing pages of near-blank
    browser-paginated output with Chrome's own chrome stamped on it.

    Always regenerates (no on-disk cache check, unlike the letter endpoint
    above) — there's no print-date lock-in reason here, and an admin who
    just edited the report should never be served a stale cached copy.
    """
    try:
        prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    except ValueError:
        prospect = None
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")

    from app.services import report_writer

    intel = agent_report.stored_intel(prospect) if prospect.audience == "agent" else None
    current = json.loads(current_report_json(prospect) or "{}")
    # A 20-factor report: its own layout, and the full paid version written
    # ahead of payment if there is one (write-full-report).
    v2_report = current.get(PAID_READY_KEY) if isinstance(current.get(PAID_READY_KEY), dict) else current
    try:
        if report_writer.report_is_v2(current) and not agent_report.is_current(intel):
            path = await asyncio.wait_for(
                asyncio.to_thread(report_v2_pdf.generate_v2_report_pdf, prospect, v2_report), timeout=60.0,
            )
        elif agent_report.is_current(intel):
            # An agency's copy: its agent report, which includes the assessment.
            path = await asyncio.wait_for(
                asyncio.to_thread(agent_report_pdf.generate_agent_report_pdf, prospect, intel, None), timeout=45.0,
            )
        else:
            path = await asyncio.wait_for(
                asyncio.to_thread(generate_full_report_pdf, prospect),
                timeout=25.0,
            )
    except Exception as exc:
        logger.warning("Full-report PDF generation failed for prospect %s: %s", prospect_id, exc)
        raise HTTPException(status_code=500, detail="Could not generate the report PDF — try again in a moment.") from exc

    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"Havlo-full-report-{prospect.property_code}.pdf",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@public_router.post("/prospects-console/prospects/letter-versions")
async def assign_letter_versions(payload: LetterVersionsRequest, db: AsyncSession = Depends(get_db)) -> dict:
    """Record which test version of the letter (1-5) each prospect is sent;
    their letters are then built in that version. Same (unauthenticated)
    footing as the rest of /prospects-console."""
    wanted: dict[uuid.UUID, int] = {}
    for a in payload.assignments:
        try:
            wanted[uuid.UUID(a.prospect_id)] = a.version
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid prospect id: {a.prospect_id}")
    prospects = (await db.execute(
        select(StaleListingProspect).where(StaleListingProspect.id.in_(list(wanted)))
    )).scalars().all()
    for prospect in prospects:
        prospect.letter_version = wanted[prospect.id]
    await db.commit()
    counts: dict[int, int] = {}
    for prospect in prospects:
        counts[prospect.letter_version] = counts.get(prospect.letter_version, 0) + 1
    return {"updated": len(prospects), "not_found": len(wanted) - len(prospects),
            "by_version": {str(v): n for v, n in sorted(counts.items())}}


@public_router.post(
    "/prospects-console/prospects/letters-zip",
    response_model=StaleProspectDiscoveryRunResponse,
)
async def start_letters_zip(
    payload: StaleProspectLettersZipRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> StaleProspectDiscoveryRunResponse:
    """Console's "Generate Folder" letters tab: build a downloadable ZIP of
    the letter PDFs for an admin-picked selection of prospects. Creates a
    StaleListingDiscoveryRun row purely to reuse its existing
    tracking/polling/storage plumbing (same convention as
    location_names=["csv_upload"] for bulk uploads) — the actual zipping
    happens in the background since regenerating hundreds of PDFs can take
    a while; the console polls the run below and shows a download button
    once letters_zip_status is "ready".

    Deliberately unauthenticated, matching every other prospects-console
    endpoint on this router.
    """
    run = StaleListingDiscoveryRun(
        status="completed",
        dry_run=False,
        location_names=json.dumps(["manual_letters_zip"]),
        min_price=0,
        min_days_on_market=0,
        max_candidates=len(payload.prospect_ids),
        max_pages_per_location=0,
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
        result_json=json.dumps({"created": [], "skipped": [], "failed": []}),
        letters_zip_status="queued",
        letters_zip_total=len(payload.prospect_ids),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    background_tasks.add_task(build_letters_zip_for_run, str(run.id), payload.prospect_ids)
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


@public_router.get(
    "/prospects-console/prospects/letters-zip/{run_id}",
    response_model=StaleProspectDiscoveryRunResponse,
)
async def letters_zip_status_endpoint(run_id: str, db: AsyncSession = Depends(get_db)) -> StaleProspectDiscoveryRunResponse:
    """Poll a letters-ZIP job's progress — used both for the console's
    ad-hoc "Generate Folder" selection and, on the same bulk-upload run
    object, for the auto-built ZIP that follows a CSV upload. Unauthenticated,
    matching every other prospects-console endpoint on this router."""
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Run not found.")
    run = await db.get(StaleListingDiscoveryRun, run_uuid)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


@public_router.get("/prospects-console/prospects/letters-zip/{run_id}/download")
async def download_letters_zip(run_id: str, db: AsyncSession = Depends(get_db)) -> Response:
    """Serves a finished letters ZIP straight out of the run row (stored as
    bytea, not a disk file — see the model column comments for why).
    Unauthenticated, matching every other prospects-console endpoint on
    this router."""
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Run not found.")
    run = await db.get(StaleListingDiscoveryRun, run_uuid)
    if not run or not run.letters_zip_data:
        raise HTTPException(status_code=404, detail="This letters ZIP isn't ready (or doesn't exist).")
    return Response(
        content=run.letters_zip_data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{run.letters_zip_filename or "havlo-letters.zip"}"'},
    )


@public_router.get("/prospects-console/prospects/letters-zip/{run_id}/pdf")
async def download_letters_merged_pdf(run_id: str, db: AsyncSession = Depends(get_db)) -> FileResponse:
    """Serves the same run's letters as one merged PDF instead of a zip of
    separate files — built alongside the zip in build_letters_zip_for_run.

    Written to disk rather than stored on the run row: a merged PDF for a
    few hundred photo-carrying letters is large enough (tens of MB) that
    writing it as a single database value hit Supabase's own server-side
    statement_timeout, independent of anything on our end -- confirmed
    live on a real 197-letter run. A disk file has no such limit. The
    tradeoff is Railway's filesystem being per-worker and ephemeral, same
    as every individual letter PDF -- if the worker that built this file
    isn't the one serving this request, it won't be here; there's no
    stored list of which prospects made up this run to rebuild it from,
    so for now this just asks for a fresh "Generate Folder" rather than
    silently regenerating (which the individual-letter endpoint can do
    cheaply for one PDF, but this can't for a few hundred without making
    this GET itself minutes long)."""
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Run not found.")
    run = await db.get(StaleListingDiscoveryRun, run_uuid)
    if not run or not run.letters_pdf_filename:
        raise HTTPException(status_code=404, detail="This merged letters PDF isn't ready (or doesn't exist).")
    path = merged_letters_pdf_path(run_id)
    if not path.is_file():
        raise HTTPException(
            status_code=404,
            detail="This merged PDF isn't on this server anymore — rebuild it from Generate Folder and download again right away.",
        )
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=run.letters_pdf_filename,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@admin_router.post(
    "/admin/prospects/discovery-runs",
    response_model=StaleProspectDiscoveryRunResponse,
)
async def create_stale_prospect_discovery_run(
    payload: StaleProspectDiscoveryRunRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StaleProspectDiscoveryRunResponse:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")

    locations = [item.strip() for item in (payload.location_names or []) if item.strip()]
    run = StaleListingDiscoveryRun(
        status="queued",
        dry_run=payload.dry_run,
        location_names=json.dumps(locations),
        min_price=payload.min_price,
        min_days_on_market=payload.min_days_on_market,
        max_candidates=payload.max_candidates,
        max_pages_per_location=payload.max_pages_per_location,
        started_by_user_id=current_user.id,
        result_json=json.dumps({"eligible": [], "created": [], "skipped": [], "failed": []}),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    background_tasks.add_task(
        run_discovery,
        str(run.id),
        DiscoveryParams(
            dry_run=payload.dry_run,
            location_names=locations or None,
            max_candidates=payload.max_candidates,
            max_pages_per_location=payload.max_pages_per_location,
            min_price=payload.min_price,
            min_days_on_market=payload.min_days_on_market,
        ),
    )
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


@admin_router.get(
    "/admin/prospects/discovery-runs",
    response_model=list[StaleProspectDiscoveryRunResponse],
)
async def list_stale_prospect_discovery_runs(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[StaleProspectDiscoveryRunResponse]:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    result = await db.execute(
        select(StaleListingDiscoveryRun)
        .order_by(StaleListingDiscoveryRun.created_at.desc())
        .limit(10)
    )
    return [
        StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))
        for run in result.scalars().all()
    ]


@admin_router.get(
    "/admin/prospects/discovery-runs/{run_id}",
    response_model=StaleProspectDiscoveryRunResponse,
)
async def get_stale_prospect_discovery_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StaleProspectDiscoveryRunResponse:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    try:
        run_uuid = uuid.UUID(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Discovery run not found.") from exc
    run = await db.get(StaleListingDiscoveryRun, run_uuid)
    if not run:
        raise HTTPException(status_code=404, detail="Discovery run not found.")
    return StaleProspectDiscoveryRunResponse(**serialize_discovery_run(run))


@admin_router.post("/admin/prospects/backfill-postcodes")
async def backfill_stale_prospect_postcodes(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict:
    """Re-scrape each postcode-less prospect's Rightmove listing to fill in
    its postcode. One-off backfill for prospects discovered before the
    postcode column existed (Rightmove's displayAddress never carries the
    full postcode; the detail-page PAGE_MODEL does, via separate outcode/
    incode fields — see _combine_postcode in listing_scraper.py) — safe to
    re-run any time, it only ever touches rows still missing one.
    """
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")

    from app.services.listing_scraper import scrape_single_listing

    result = await db.execute(
        select(StaleListingProspect)
        .where(StaleListingProspect.postcode.is_(None))
        .order_by(StaleListingProspect.created_at.asc())
        .limit(limit)
    )
    prospects = list(result.scalars().all())
    if not prospects:
        return {"total": 0, "updated": 0, "outcode_only": 0, "failed": 0, "failures": []}

    semaphore = asyncio.Semaphore(5)
    failures: list[dict] = []
    updated = 0
    outcode_only = 0

    async def _backfill_one(prospect: StaleListingProspect) -> None:
        nonlocal updated, outcode_only
        async with semaphore:
            try:
                scraped = await scrape_single_listing(prospect.rightmove_url)
                postcode = (scraped.get("postcode") or "").strip()
                if not postcode:
                    failures.append({
                        "property_code": prospect.property_code,
                        "rightmove_url": prospect.rightmove_url,
                        "reason": "no_postcode_in_listing"
                        + (" (listing may be blocked/removed)" if scraped.get("blocked") else ""),
                    })
                    return
                prospect.postcode = postcode
                updated += 1
                if " " not in postcode:
                    outcode_only += 1
                from app.services import google_sheets
                await asyncio.to_thread(
                    google_sheets.update_stale_listing_postcode,
                    rightmove_id=prospect.rightmove_id or "",
                    listing_url=prospect.rightmove_url,
                    postcode=postcode,
                )
            except Exception as exc:
                failures.append({
                    "property_code": prospect.property_code,
                    "rightmove_url": prospect.rightmove_url,
                    "reason": str(exc)[:200],
                })

    await asyncio.gather(*(_backfill_one(p) for p in prospects))
    await db.commit()

    return {
        "total": len(prospects),
        "updated": updated,
        "outcode_only": outcode_only,
        "failed": len(failures),
        "failures": failures,
    }


@admin_router.post("/admin/prospects/sync-to-sheets")
async def sync_stale_prospects_to_sheets(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Reconcile the Stale Listing Addresses Google Sheet against every
    prospect in the database, adding any rows the sheet is missing.

    record_stale_listing_address() writes one row per prospect at discovery
    time and is best-effort (a Sheets outage must never break discovery) —
    under sustained rate limiting from concurrent discovery cycles, some of
    those single-row writes can be silently dropped, so the sheet's row
    count can fall behind the database's. This reads the sheet once,
    figures out which prospects are missing (matched by Rightmove ID or
    listing URL, same as the live write path), and adds them in a few
    batched writes. Safe to re-run any time — already-present rows are
    left untouched.
    """
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")

    from app.services import google_sheets

    result = await db.execute(select(StaleListingProspect).where(StaleListingProspect.audience == "owner"))
    prospects = list(result.scalars().all())

    listing_dicts = [
        {
            "rightmove_id": p.rightmove_id or "",
            "listing_url": p.rightmove_url,
            "property_code": p.property_code,
            "property_address": p.property_address,
            "postcode": p.postcode or "",
            "city": p.city or "",
            "asking_price": p.asking_price,
            "listed_date": p.listed_date,
            "listing_duration_days": p.listing_duration_days,
            "property_type": p.property_type,
            "bedrooms": p.bedrooms,
            "bathrooms": p.bathrooms,
            "discovery_run_id": str(p.discovery_run_id) if p.discovery_run_id else "",
            "source_status": p.source_status or ("manual_console" if p.is_manual else "stale_180_days_plus"),
        }
        for p in prospects
    ]

    sync_result = await asyncio.to_thread(google_sheets.sync_all_stale_listing_addresses, listing_dicts)
    return sync_result


@admin_router.post("/admin/prospects/regenerate-letters")
async def regenerate_all_stale_prospect_letters(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=2000, ge=1, le=5000),
) -> dict:
    """Regenerate every prospect's letter PDF against current drawing code
    (fonts/spacing/layout) — a one-off catch-up after a design change,
    rather than waiting for each one to self-heal lazily on next download.

    Explicit, deliberate action rather than something to run casually:
    regenerating mints a fresh QR access token per prospect (the raw token
    is never persisted, only its hash — see generate_letter_pdf's other
    call sites — so there is no way to regenerate a PDF while keeping its
    existing QR code valid). That invalidates the QR code on any physical
    letter already mailed with the old one. Confirmed with the business
    before wiring this up that nothing has been mailed yet.
    """
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")

    result = await db.execute(
        select(StaleListingProspect)
        .where(StaleListingProspect.audience == "owner")  # agent copies have no letter
        .order_by(StaleListingProspect.created_at.asc()).limit(limit)
    )
    prospects = list(result.scalars().all())
    if not prospects:
        return {"total": 0, "regenerated": 0, "failed": 0, "failures": []}

    semaphore = asyncio.Semaphore(5)
    failures: list[dict] = []
    regenerated = 0

    async def _regenerate_one(prospect: StaleListingProspect) -> None:
        nonlocal regenerated
        async with semaphore:
            try:
                new_token = create_access_token()
                record_qr_token(prospect, new_token)
                prospect.letter_pdf_path = await asyncio.wait_for(
                    asyncio.to_thread(generate_letter_pdf, prospect, new_token, _frontend_base_url()),
                    timeout=20.0,
                )
                regenerated += 1
            except Exception as exc:
                failures.append({
                    "property_code": prospect.property_code,
                    "reason": str(exc)[:200],
                })

    await asyncio.gather(*(_regenerate_one(p) for p in prospects))
    await db.commit()

    return {
        "total": len(prospects),
        "regenerated": regenerated,
        "failed": len(failures),
        "failures": failures,
    }


@admin_router.get("/admin/prospects/email-diagnostics")
async def stale_prospect_email_diagnostics(
    current_user: User = Depends(get_current_user),
) -> dict:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    settings = get_settings()
    diagnostics = email_service.diagnostics()
    diagnostics["admin_notify_email_set"] = bool((settings.ADMIN_NOTIFY_EMAIL or "").strip())
    diagnostics["admin_notify_email"] = settings.ADMIN_NOTIFY_EMAIL or None
    return diagnostics


@admin_router.post("/admin/prospects/email-test")
async def send_stale_prospect_test_email(
    current_user: User = Depends(get_current_user),
) -> dict:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    to_email = (get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
    if not to_email:
        raise HTTPException(status_code=400, detail="ADMIN_NOTIFY_EMAIL is not configured.")
    sent = await asyncio.to_thread(email_service.send_test_email, to_email)
    if not sent:
        raise HTTPException(
            status_code=502,
            detail="Email provider did not accept the test email. Check RESEND_API_KEY, EMAIL_FROM and verified sender/domain.",
        )
    return {"ok": True, "to_email": to_email}


@admin_router.post("/admin/ads-emails/test")
async def send_ads_flow_test_email(
    flow: str = Query(..., pattern="^(vendor|agent|url_reminder)$"),
    stage: int = Query(..., ge=1, le=104),
    branch: str = Query("main", pattern="^(main|checkout|closed)$"),
    to_email: str | None = Query(None, description="Defaults to ADMIN_NOTIFY_EMAIL if omitted."),
    current_user: User = Depends(get_current_user),
) -> dict:
    """QA helper: send one email of the ads funnel flows (see
    app/services/ads_nurture.py) with sample details. Nothing is recorded
    and the links point at a sample property."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    recipient = (to_email or get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
    if not recipient:
        raise HTTPException(status_code=400, detail="Provide to_email or configure ADMIN_NOTIFY_EMAIL.")
    content = ads_nurture.flow_content(flow)
    if branch not in content or not any(int(e["stage"]) == stage for e in content[branch]):
        raise HTTPException(status_code=404, detail=f"{flow} has no {branch} email {stage}.")
    if flow == "url_reminder":
        sample = AdsUrlReminderLead(id=uuid.uuid4(), audience="owner", first_name="Sam", email=recipient)
        email = ads_nurture.render_reminder_email(sample, stage)
    else:
        sample = StaleListingProspect(
            id=uuid.uuid4(), audience="agent" if flow == "agent" else "owner",
            property_address="12 Oak Lane, Guildford, GU1", postcode="GU1 3AB",
        )
        email = ads_nurture.render_nurture_email(sample, branch, stage)
    sent = await asyncio.to_thread(email_service.send_ads_flow_email_sync, to_email=recipient, first_name="Sam", **email)
    if not sent:
        raise HTTPException(
            status_code=502,
            detail="Email provider did not accept the test email. Check RESEND_API_KEY, EMAIL_FROM and verified sender/domain.",
        )
    return {"ok": True, "to_email": recipient, "flow": flow, "branch": branch, "stage": stage, "subject": email["subject"]}


@admin_router.post("/admin/prospects/{prospect_id}/abandonment-test-email")
async def send_stale_prospect_abandonment_test_email(
    prospect_id: str,
    stage: int = Query(..., ge=1, le=12, description="Which of the 12 drip stages to preview (1-12)."),
    to_email: str | None = Query(None, description="Defaults to ADMIN_NOTIFY_EMAIL if omitted."),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """QA helper: send any one of the 12 abandonment-drip stages for a real
    prospect's data right now, without waiting for its timer and without
    recording it as sent (the real automated send loop is untouched)."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")
    recipient = (to_email or get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
    if not recipient:
        raise HTTPException(status_code=400, detail="Provide to_email or configure ADMIN_NOTIFY_EMAIL.")

    from app.services.stale_prospect_abandonment import build_unsubscribe_url

    sent = await asyncio.to_thread(
        email_service.send_stale_prospect_abandonment_email_sync,
        to_email=recipient,
        first_name=(prospect.contact_name or "Test").split(" ")[0] or "Test",
        stage=stage,
        asking_price=prospect.asking_price,
        price=unlock_price_for(prospect),
        property_code=prospect.property_code,
        unsubscribe_url=build_unsubscribe_url(prospect.id),
    )
    if not sent:
        raise HTTPException(
            status_code=502,
            detail="Email provider did not accept the test email. Check RESEND_API_KEY, EMAIL_FROM and verified sender/domain.",
        )
    return {"ok": True, "to_email": recipient, "stage": stage, "prospect_id": str(prospect.id)}


@admin_router.post("/admin/prospects/{prospect_id}/post-purchase-test-email")
async def send_stale_prospect_post_purchase_test_email(
    prospect_id: str,
    stage: int = Query(..., ge=1, le=12, description="Which of the 12 post-purchase stages to preview (1-12)."),
    to_email: str | None = Query(None, description="Defaults to ADMIN_NOTIFY_EMAIL if omitted."),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """QA helper: send any one of the 12 post-purchase-drip stages for a
    real prospect's data right now, without waiting for its timer and
    without recording it as sent."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")
    recipient = (to_email or get_settings().ADMIN_NOTIFY_EMAIL or "").strip()
    if not recipient:
        raise HTTPException(status_code=400, detail="Provide to_email or configure ADMIN_NOTIFY_EMAIL.")

    from app.services.stale_prospect_abandonment import build_unsubscribe_url

    sent = await asyncio.to_thread(
        email_service.send_stale_prospect_post_purchase_email_sync,
        to_email=recipient,
        first_name=(prospect.contact_name or "Test").split(" ")[0] or "Test",
        stage=stage,
        asking_price=prospect.asking_price,
        price=unlock_price_for(prospect),
        property_code=prospect.property_code,
        unsubscribe_url=build_unsubscribe_url(prospect.id),
    )
    if not sent:
        raise HTTPException(
            status_code=502,
            detail="Email provider did not accept the test email. Check RESEND_API_KEY, EMAIL_FROM and verified sender/domain.",
        )
    return {"ok": True, "to_email": recipient, "stage": stage, "prospect_id": str(prospect.id)}


def _stale_listing_confirmation_page(message: str) -> HTMLResponse:
    """Shared confirmation/error page for every unsubscribe link (email,
    long-form SMS, short-form SMS). Plain flex/block CSS on real <div>s
    rather than an email-style nested-table layout — the previous version
    used <table width="480"> for the card, and padding set directly on a
    <table> element (rather than a td/div) is unreliably applied by mobile
    browsers. On narrow phone screens that meant no actual side margin,
    so the 480px-wide card ran off the right edge of the viewport instead
    of shrinking to fit (confirmed live on iOS Safari — the card was cut
    off and text truncated). width:100%/max-width on a div does not have
    that failure mode."""
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>StaleListings</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 0; background: #F5F6F8; font-family: Arial, Helvetica, sans-serif; }}
  .wrap {{ min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 40px 16px; }}
  .card {{ width: 100%; max-width: 480px; background: #FFFFFF; border-radius: 14px; border: 1px solid rgba(207,207,206,0.4); padding: 32px 24px; text-align: center; }}
  .card h1 {{ margin: 0 0 14px; font-size: 16px; font-weight: 800; color: #111111; }}
  .card p {{ margin: 0; font-size: 14px; line-height: 22px; color: #556274; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>StaleListings</h1>
    <p>{message}</p>
  </div>
</div>
</body></html>""")


@public_router.api_route("/prospects/unsubscribe", methods=["GET", "POST"], response_class=HTMLResponse)
async def unsubscribe_stale_prospect(
    prospect_id: str,
    token: str,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Public, no-login link clicked from an abandonment-drip email. Verifies
    an HMAC token (see stale_prospect_service.unsubscribe_token) rather than
    requiring auth, so it works straight from an inbox."""

    _page = _stale_listing_confirmation_page

    try:
        prospect_uuid = uuid.UUID(prospect_id)
    except ValueError:
        return _page("This unsubscribe link is invalid.")

    if not verify_unsubscribe_token(prospect_id, token):
        return _page("This unsubscribe link is invalid or has expired.")

    prospect = await db.get(StaleListingProspect, prospect_uuid)
    if prospect and prospect.unsubscribed_at is None:
        prospect.unsubscribed_at = datetime.utcnow()
        await db.commit()

    return _page("You've been unsubscribed from these reminder emails. You won't receive any more.")


@public_router.get("/prospects/unsubscribe-sms", response_class=HTMLResponse)
async def unsubscribe_stale_prospect_sms(
    prospect_id: str,
    token: str,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Public, no-login link clicked from an abandonment-SMS text. Sets
    sms_unsubscribed_at — deliberately separate from unsubscribed_at (the
    email drip's own opt-out): stopping the texts must not silently stop
    the emails too, or vice versa. Same HMAC-token verification as the
    email unsubscribe endpoint above."""

    _page = _stale_listing_confirmation_page

    try:
        prospect_uuid = uuid.UUID(prospect_id)
    except ValueError:
        return _page("This unsubscribe link is invalid.")

    if not verify_unsubscribe_token(prospect_id, token):
        return _page("This unsubscribe link is invalid or has expired.")

    prospect = await db.get(StaleListingProspect, prospect_uuid)
    if prospect and prospect.sms_unsubscribed_at is None:
        prospect.sms_unsubscribed_at = datetime.utcnow()
        await db.commit()

    return _page("You've been unsubscribed from these text message reminders. You won't receive any more.")


@short_router.get("/u/{property_code}", response_class=HTMLResponse)
async def unsubscribe_stale_prospect_sms_short(
    property_code: str,
    t: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """heyhavlo.com/u/<code>, the opt-out link in every abandonment text
    (a 5-digit code is an estate agency's, from the agency follow-ups).
    Same outcome as unsubscribe_stale_prospect_sms above (sets
    sms_unsubscribed_at, not the email drip's opt-out). Keyed by the 4-digit
    property code alone, so it fits in a text: all it can do is stop
    marketing texts. Older texts carried ?t=<token>; a token that's there
    must still be right."""

    _page = _stale_listing_confirmation_page

    digits = "".join(ch for ch in property_code if ch.isdigit())
    if len(digits) == 5:  # an estate agency's code (agency follow-up texts)
        return await _unsubscribe_agency_sms(digits, t, db)

    code = normalize_property_code(property_code)
    if len(code) != 4 or (t is not None and not verify_sms_unsubscribe_short_token(code, t)):
        return _page("This unsubscribe link is invalid or has expired.")

    result = await db.execute(select(StaleListingProspect).where(StaleListingProspect.property_code == code))
    prospect = result.scalar_one_or_none()
    if prospect and prospect.sms_unsubscribed_at is None:
        prospect.sms_unsubscribed_at = datetime.utcnow()
        await db.commit()

    return _page("You've been unsubscribed from these text message reminders. You won't receive any more.")


@short_router.get("/a/{property_code}")
async def open_assessment_short(property_code: str, db: AsyncSession = Depends(get_db)) -> RedirectResponse:
    """heyhavlo.com/a/<code>, the assessment link in every abandonment text:
    sends the prospect to their own assessment in the funnel they came from.
    A 5-digit code is an estate agency's (agency follow-up texts) and opens
    its portfolio.
    step=assessment shows the free findings again rather than resuming at
    Payment, which is where the wizard would otherwise reopen."""
    base = (get_settings().FRONTEND_URL or "https://www.heyhavlo.com").rstrip("/")
    if "localhost" in base or "127.0.0.1" in base:
        base = "https://www.heyhavlo.com"
    digits = "".join(ch for ch in property_code if ch.isdigit())
    if len(digits) == 5:
        # An estate agency's code, from the agency follow-up texts: open its
        # portfolio, as typing the code on /check/agent does.
        account = await agent_campaign.find_account(db, code=digits)
        if account is None:
            return RedirectResponse(f"{base}/check/agent", status_code=302)
        token = agent_campaign.issue_account_token(account)
        await db.commit()
        return RedirectResponse(f"{base}/check/agent?token={token}", status_code=302)
    code = normalize_property_code(property_code)
    prospect = None
    if len(code) == 4:
        result = await db.execute(select(StaleListingProspect).where(StaleListingProspect.property_code == code))
        prospect = result.scalar_one_or_none()
    if prospect is None:
        return RedirectResponse(f"{base}/stale-listings", status_code=302)
    return RedirectResponse(f"{base}{analyst_review.funnel_path(prospect)}?code={code}&step=assessment", status_code=302)


@short_router.get("/r/{property_code}")
async def open_year_end_checkout(property_code: str, db: AsyncSession = Depends(get_db)) -> RedirectResponse:
    """heyhavlo.com/r/<code>, the link in the £29 year-end texts
    (year_end_flow): the prospect's own checkout, tagged so those sales count
    apart from the ads. Like /a/<code>, it shows nothing the code alone
    doesn't already open, and it doesn't give anyone the £29 price."""
    from app.services import year_end_flow

    base = ads_nurture._public_base()
    code = normalize_property_code(property_code)
    prospect = None
    if len(code) == 4:
        result = await db.execute(select(StaleListingProspect).where(StaleListingProspect.property_code == code))
        prospect = result.scalar_one_or_none()
    if prospect is None:
        return RedirectResponse(f"{base}/stale-listings", status_code=302)
    return RedirectResponse(year_end_flow.text_checkout_redirect(prospect, base), status_code=302)


# ── 90-day monitoring dashboard (app/services/listing_monitor.py) ─────────


async def _monitor_for(db: AsyncSession, token: str, *, writable: bool = False):
    found = await listing_monitor.find_by_token(db, token)
    if found is None:
        raise HTTPException(status_code=404, detail="We couldn't find that dashboard. Check the link in your text.")
    monitor, read_only = found
    if writable and read_only:
        raise HTTPException(status_code=403, detail="This is a view-only link.")
    return monitor, read_only


@public_router.get("/monitor")
async def get_monitor_dashboard(token: str, db: AsyncSession = Depends(get_db)) -> dict:
    monitor, read_only = await _monitor_for(db, token)
    payload = await listing_monitor.dashboard(db, monitor, read_only=read_only)
    if not read_only:
        monitor.last_viewed_at = datetime.now(timezone.utc)
        await db.commit()
    return payload


@public_router.post("/monitor/checklist")
async def update_monitor_checklist(payload: MonitorChecklistRequest, db: AsyncSession = Depends(get_db)) -> dict:
    monitor, _ = await _monitor_for(db, payload.token, writable=True)
    current = await listing_monitor.dashboard(db, monitor, read_only=False)
    item = next((c for c in current["checklist"] if c["key"] == payload.key), None)
    if item is None:
        raise HTTPException(status_code=404, detail="That checklist item doesn't exist.")
    await listing_monitor.set_checklist_item(db, monitor, payload.key, payload.done, item["title"])
    await db.commit()
    return await listing_monitor.dashboard(db, monitor, read_only=False)


@public_router.post("/monitor/share")
async def share_monitor_dashboard(payload: MonitorTokenRequest, db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """A view-only link to pass on to an agent (or, for agents, a vendor)."""
    monitor, _ = await _monitor_for(db, payload.token, writable=True)
    prospect = await db.get(StaleListingProspect, monitor.prospect_id)
    token = listing_monitor.issue_token(monitor, share=True)
    await db.commit()
    return {"url": listing_monitor.dashboard_url(token, prospect.lead_source if prospect else None)}


@public_router.post("/monitor/report-link")
async def monitor_report_link(payload: MonitorTokenRequest, db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """A fresh link to the full report, from the dashboard."""
    monitor, _ = await _monitor_for(db, payload.token, writable=True)
    prospect = await db.get(StaleListingProspect, monitor.prospect_id)
    token = create_access_token()
    record_qr_token(prospect, token)
    await db.commit()
    return {"url": f"{funnel_paths.report_path(prospect.lead_source)}?token={token}"}


@public_router.post("/prospects/monitor-link")
async def prospect_monitor_link(payload: ProspectMonitorLinkRequest, db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """From the report page: open the property's dashboard (creating it if
    the background job hasn't yet)."""
    prospect = await _get_prospect_by_access(db, token=payload.token, property_code=payload.property_code)
    if prospect.unlocked_at is None:
        raise HTTPException(status_code=403, detail="The dashboard comes with the full report.")
    if analyst_review.report_on_hold(prospect):
        raise HTTPException(status_code=423, detail="Your dashboard opens with your report, once your analyst has reviewed it.")
    if not listing_monitor.rightmove_listing_id(prospect.rightmove_url):
        raise HTTPException(status_code=404, detail="The dashboard is only available for Rightmove listings.")
    monitor = await listing_monitor.get_or_create_monitor(db, prospect)
    token = listing_monitor.issue_token(monitor)
    await db.commit()
    return {"url": funnel_paths.dashboard_path(prospect.lead_source, token)}


# ── Optional next steps (the add-ons basket) ─────────────────────────────
async def _addon_prospect(db: AsyncSession, token: str | None, property_code: str | None):
    """The paid prospect whose report these add-ons follow from."""
    prospect = await _get_prospect_by_access(db, token=token, property_code=property_code)
    if prospect.payment_status != "completed":
        raise HTTPException(status_code=402, detail="The next steps open once your report is unlocked.")
    return prospect


@public_router.get("/prospects/next-steps")
async def get_prospect_next_steps(
    token: str | None = Query(default=None),
    code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The optional services for a paid prospect, with what's already ordered."""
    from app.services import stale_prospect_addons as addons

    prospect = await _addon_prospect(db, token, code)
    orders = await addons.completed_orders(db, prospect)
    return {
        "property_code": prospect.property_code,
        "property_address": prospect.property_address,
        # Who the report is for (owner or agent) on /rm/next-steps.
        "audience": prospect.audience or "owner",
        "currency": addons.CURRENCY,
        "services": addons.catalog(orders),
        "orders": [addons.serialize_order(o, prospect) for o in orders],
        # Still with the expert (the /offer and /review/ pages): the page offers
        # a Skip back to "Your analyst is on it".
        "report_on_hold": analyst_review.report_on_hold(prospect),
    }


@public_router.post("/prospects/next-steps/checkout")
async def create_prospect_next_steps_checkout(
    payload: ProspectNextStepsCheckoutRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create one SumUp checkout for the chosen add-ons."""
    from app.services import stale_prospect_addons as addons

    prospect = await _addon_prospect(db, payload.token, payload.property_code)
    frontend = _frontend_base_url()
    access_key = f"token={payload.token.strip()}" if payload.token else f"code={prospect.property_code}"
    redirect_url = (payload.redirect_url or f"{frontend}{funnel_paths.next_steps_path(prospect.lead_source)}").rstrip("/")
    sep = "&" if "?" in redirect_url else "?"
    redirect_url = f"{redirect_url}{sep}{access_key}"
    try:
        result = await addons.create_order(db, prospect, payload.items, redirect_url=redirect_url,
                                           utm=payload.attribution)
    except addons.AddonError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SumUpError as exc:
        logger.error("SumUp add-on checkout failed for %s: %s", prospect.property_code, exc)
        raise HTTPException(status_code=502, detail="Unable to create a secure payment session right now. Please try again.") from exc
    await db.commit()
    return result


@public_router.get("/prospects/next-steps/status")
async def get_prospect_next_steps_status(
    order_id: str,
    background_tasks: BackgroundTasks,
    token: str | None = Query(default=None),
    code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Poll a pending add-on order; on payment, mark it paid and email the team."""
    from app.services import stale_prospect_addons as addons
    from app.models.models import StaleProspectAddonOrder

    prospect = await _addon_prospect(db, token, code)
    try:
        oid = uuid.UUID(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Order not found.") from exc
    order = await db.get(StaleProspectAddonOrder, oid)
    if order is None or order.prospect_id != prospect.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    was_completed = order.status == "completed"
    await addons.confirm_order(db, order)
    if order.status == "completed" and not was_completed:
        # Email the team once, now that it's genuinely paid.
        await addons.email_team(order, prospect)
    await db.commit()
    if order.status == "completed" and order.meta_sent_at is None:
        from app.services import meta_capi

        background_tasks.add_task(meta_capi.send_addon_purchase, str(order.id))
    return {"order": addons.serialize_order(order, prospect)}


@public_router.api_route("/agents/unsubscribe", methods=["GET", "POST"], response_class=HTMLResponse)
async def unsubscribe_agency_emails(
    account_id: str,
    token: str,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """One-click opt-out from the agency follow-up emails
    (agent_followups). Texts are opted out separately, via /ua/<code>."""
    from app.services.agent_followups import email_unsubscribe_key

    _page = _stale_listing_confirmation_page
    try:
        account_uuid = uuid.UUID(account_id)
    except ValueError:
        return _page("This unsubscribe link is invalid.")
    if not verify_unsubscribe_token(email_unsubscribe_key(account_uuid), token):
        return _page("This unsubscribe link is invalid or has expired.")
    account = await db.get(StaleAgentAccount, account_uuid)
    if account and account.unsubscribed_at is None:
        account.unsubscribed_at = datetime.now(timezone.utc)
        await db.commit()
    return _page("You've been unsubscribed from these emails. You won't receive any more.")


@short_router.get("/ua/{agent_code}", response_class=HTMLResponse)
async def unsubscribe_agency_sms_short(
    agent_code: str,
    t: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """The agency follow-ups' older opt-out link (newer texts use
    /u/<agency code>)."""
    return await _unsubscribe_agency_sms("".join(ch for ch in agent_code if ch.isdigit()), t, db)


async def _unsubscribe_agency_sms(code: str, t: str | None, db: AsyncSession) -> HTMLResponse:
    """Stop an agency's follow-up texts by its 5-digit code. Older links
    carried ?t=<token>; a token that's there must still be right."""
    from app.services.agent_followups import sms_unsubscribe_key

    _page = _stale_listing_confirmation_page
    if len(code) != 5 or (t is not None and not verify_sms_unsubscribe_short_token(sms_unsubscribe_key(code), t)):
        return _page("This unsubscribe link is invalid or has expired.")
    account = (await db.execute(
        select(StaleAgentAccount).where(StaleAgentAccount.agent_code == code)
    )).scalar_one_or_none()
    if account and account.sms_unsubscribed_at is None:
        account.sms_unsubscribed_at = datetime.now(timezone.utc)
        await db.commit()
    return _page("You've been unsubscribed from these text messages. You won't receive any more.")


@admin_router.get("/admin", response_model=list[StaleListingAdminItem])
async def list_stale_listings_admin(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[StaleListingAdminItem]:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    result = await db.execute(
        select(StaleListingAssessment).order_by(StaleListingAssessment.created_at.desc())
    )
    assessments = result.scalars().all()
    return [
        StaleListingAdminItem(
            assessment_id=str(a.id),
            reference=a.reference,
            email=a.email,
            first_name=a.first_name,
            last_name=a.last_name,
            package=a.package,
            property_address=a.property_address,
            listing_url=a.listing_url,
            listing_image_url=a.listing_image_url,
            questions_data=a.questions_data,
            report_status=a.report_status,
            payment_status=a.payment_status,
            created_at=a.created_at.isoformat() if a.created_at else "",
            ai_report_json=a.ai_report_json,
            agent_edited_report_json=a.agent_edited_report_json,
            agent_notes=a.agent_notes,
        )
        for a in assessments
    ]


@admin_router.put("/admin/{assessment_id}/finalize")
async def finalize_stale_listing_report(
    assessment_id: str,
    payload: StaleListingAdminFinalizeRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")

    result = await db.execute(
        select(StaleListingAssessment).where(
            StaleListingAssessment.id == uuid.UUID(assessment_id)
        )
    )
    assessment = result.scalar_one_or_none()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")

    if payload.agent_notes is not None:
        assessment.agent_notes = payload.agent_notes
    if payload.agent_edited_report_json is not None:
        assessment.agent_edited_report_json = payload.agent_edited_report_json

    prev_status = assessment.report_status
    assessment.report_status = payload.report_status
    await db.commit()

    if payload.report_status == "completed" and prev_status != "completed":
        from app.services.email_service import send_stale_listing_report_ready_sync
        background_tasks.add_task(
            send_stale_listing_report_ready_sync,
            to_email=assessment.email,
            first_name=assessment.first_name,
            reference=assessment.reference,
        )

    return {"ok": True, "report_status": assessment.report_status}


@admin_router.post("/admin/{assessment_id}/mark-paid")
async def mark_stale_listing_paid(
    assessment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Manually mark an assessment payment as completed (for testing / manual payments)."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    result = await db.execute(
        select(StaleListingAssessment).where(
            StaleListingAssessment.id == uuid.UUID(assessment_id)
        )
    )
    assessment = result.scalar_one_or_none()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    assessment.payment_status = "completed"
    await db.commit()
    return {"ok": True, "payment_status": "completed", "reference": assessment.reference}


@admin_router.post("/admin/prospects/{prospect_id}/mark-bank-transfer-paid")
async def mark_stale_prospect_bank_transfer_paid(
    prospect_id: str,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Manual reconciliation for the "Bank Transfer" payment option: once you
    see the funds land under the reference shown to the homeowner, mark it
    here to unlock their report — same unlock path as SumUp/promo."""
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    prospect = await db.get(StaleListingProspect, uuid.UUID(prospect_id))
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found.")
    if prospect.payment_status != "completed":
        analyst_review.mark_paid(prospect)
        await db.commit()
        background_tasks.add_task(expand_report_in_background, str(prospect.id))
    return {
        "ok": True,
        "payment_status": "completed",
        "property_code": prospect.property_code,
        "bank_transfer_reference": prospect.bank_transfer_reference,
    }


@public_router.post("/agency-pricing-request")
async def agency_pricing_request(
    payload: AgencyPricingRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    """Receive an agency custom pricing enquiry and email ADMIN_NOTIFY_EMAIL."""
    fields = {
        "Agency Name": payload.agency_name,
        "Website": payload.website or "—",
        "Contact Person": payload.contact_person,
        "Phone": payload.phone,
        "Email": payload.email,
        "Preferred Callback Time": payload.preferred_callback_time,
    }
    background_tasks.add_task(
        email_service.send_admin_notification_sync,
        "Agency Pricing Requests",
        f"New agency pricing enquiry from {payload.agency_name} ({payload.email})",
        fields,
    )
    return {"ok": True}


@admin_router.delete("/admin/{assessment_id}")
async def delete_stale_listing(
    assessment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    result = await db.execute(
        select(StaleListingAssessment).where(
            StaleListingAssessment.id == uuid.UUID(assessment_id)
        )
    )
    assessment = result.scalar_one_or_none()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    await db.delete(assessment)
    await db.commit()
    return {"ok": True}


# ── Agent campaign (/check/agent) ────────────────────────────────────────────
# One letter per estate agency company about its stale listings; see
# app/services/agent_campaign.py. The console endpoints follow the rest of
# /prospects-console (see StaleProspectsConsole.tsx).

def _agent_property_image(prospect: StaleListingProspect) -> str | None:
    try:
        snapshot = json.loads(prospect.listing_snapshot_json or "{}")
    except ValueError:
        return None
    if not isinstance(snapshot, dict):
        return None
    return snapshot.get("image") or next(iter(snapshot.get("images") or []), None)


async def _agent_portfolio_response(
    db: AsyncSession, account: StaleAgentAccount, token: str
) -> AgentPortfolioResponse:
    prospects = await agent_campaign.portfolio(db, account)
    copies = await agent_campaign.agent_copies(db, account)
    return AgentPortfolioResponse(
        agent_code=account.agent_code,
        company_name=agent_campaign.display_company_name(account.company_name),
        brand=account.brand,
        logo_url=account.logo_url,
        token=token,
        properties=[
            AgentPortfolioProperty(
                prospect_id=str(p.id),
                property_address=address_with_full_postcode(p.property_address, p.postcode),
                asking_price=p.asking_price,
                days_on_market=agent_campaign.days_on_market(p),
                reduced_date=agent_campaign.reduced_date(p),
                bedrooms=p.bedrooms,
                property_type=p.property_type,
                image_url=_agent_property_image(p),
                branch_name=p.agent_branch_name,
                status=agent_campaign.property_status(copies.get(p.id)),
            )
            for p in prospects
        ],
    )


def _mark_agent_visit(account: StaleAgentAccount) -> None:
    now = datetime.now(timezone.utc)
    account.last_viewed_at = now
    if account.code_looked_up_at is None:
        account.code_looked_up_at = now


@public_router.post("/agents/lookup", response_model=AgentPortfolioResponse)
async def agent_lookup(payload: AgentLookupRequest, db: AsyncSession = Depends(get_db)) -> AgentPortfolioResponse:
    """An agency's stale listings, from the code on its letter."""
    account = await agent_campaign.find_account(db, code=payload.agent_code)
    if account is None:
        raise HTTPException(status_code=404, detail="We could not find that agency code.")
    _mark_agent_visit(account)
    token = agent_campaign.issue_account_token(account)
    await db.commit()
    return await _agent_portfolio_response(db, account, token)


@public_router.get("/agents/portfolio", response_model=AgentPortfolioResponse)
async def agent_portfolio(token: str = Query(..., max_length=200), db: AsyncSession = Depends(get_db)) -> AgentPortfolioResponse:
    """The same, from the letter's QR code or a token the page kept."""
    account = await agent_campaign.find_account(db, token=token)
    if account is None:
        raise HTTPException(status_code=404, detail="We could not find that agency.")
    _mark_agent_visit(account)
    await db.commit()
    return await _agent_portfolio_response(db, account, token)


@public_router.post("/agents/open", response_model=AgentOpenPropertyResponse)
async def agent_open_property(payload: AgentOpenPropertyRequest, db: AsyncSession = Depends(get_db)) -> AgentOpenPropertyResponse:
    """Open one of the agency's properties: its own copy of the prospect
    (made the first time) and a token for the normal /check funnel."""
    account = await agent_campaign.find_account(db, token=payload.token, code=payload.agent_code)
    if account is None:
        raise HTTPException(status_code=404, detail="We could not find that agency.")
    try:
        owner = await db.get(StaleListingProspect, uuid.UUID(payload.prospect_id))
    except ValueError:
        owner = None
    names = json.loads(account.company_names_json or "[]") or [account.company_name]
    if owner is None or owner.audience != "owner" or owner.agent_company_name not in names:
        raise HTTPException(status_code=404, detail="That property isn't in this agency's listings.")
    copy, token = await agent_campaign.open_agent_copy(db, account, owner)
    if not agent_report.is_fresh(copy):
        agent_report.start_refresh(copy.id)  # ready by the time they reach it
    return AgentOpenPropertyResponse(token=token)


@public_router.get("/prospects/agent-intel")
async def prospect_agent_intel(
    token: str | None = Query(default=None, max_length=200),
    code: str | None = Query(default=None, max_length=12),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The agent report for an agency's copy of a listing
    (app/services/agent_report.py): the headline figures before purchase,
    everything after. Built in the background on first request and rebuilt
    weekly; "preparing" until there's something to show."""
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    if prospect.audience != "agent":
        raise HTTPException(status_code=404, detail="The agent report is only for agencies' listings.")
    unlocked = (
        prospect.unlocked_at is not None or prospect.payment_status == "completed"
    ) and not analyst_review.report_on_hold(prospect)
    if not agent_report.is_fresh(prospect):
        agent_report.start_refresh(prospect.id)
    intel = agent_report.stored_intel(prospect)
    # A report built by an earlier version lacks figures the page shows:
    # wait for the rebuild, unless that rebuild has just failed.
    if not intel or (not agent_report.is_current(intel) and not agent_report.recently_failed(prospect.id)):
        return {"status": "preparing", "locked": not unlocked}
    return {
        "status": "ready",
        "refreshing": agent_report.is_refreshing(prospect.id),
        "locked": not unlocked,
        "intel": intel if unlocked else agent_report.teaser(intel),
    }


@public_router.get("/prospects/agent-report.pdf")
async def download_agent_report_pdf(
    token: str | None = Query(default=None, max_length=200),
    code: str | None = Query(default=None, max_length=12),
    fee: float | None = Query(default=None, gt=0, lt=10),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """The full agent report as a PDF (agent_report_pdf.py), for an agency
    that has bought it. `fee` is the agent's own fee (percent, before VAT)
    for the commission figures; 1.2% when not given."""
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    if prospect.audience != "agent":
        raise HTTPException(status_code=404, detail="The agent report is only for agencies' listings.")
    if not (prospect.unlocked_at is not None or prospect.payment_status == "completed"):
        raise HTTPException(status_code=402, detail="The full agent report unlocks once it's purchased.")
    if analyst_review.report_on_hold(prospect):
        raise HTTPException(status_code=423, detail="Your report is with your analyst and will be ready soon.")
    intel = agent_report.stored_intel(prospect)
    if not agent_report.is_current(intel):
        try:
            intel = await asyncio.wait_for(agent_report.build_intel(prospect), timeout=150.0)
            prospect.agent_intel_json = json.dumps(intel)
            prospect.agent_intel_at = datetime.now(timezone.utc)
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Agent report PDF: building the report failed for %s: %s", prospect.id, exc)
            if not intel:
                raise HTTPException(status_code=503, detail="The report is still being prepared. Please try again in a minute.") from exc
    try:
        path = await asyncio.wait_for(
            asyncio.to_thread(agent_report_pdf.generate_agent_report_pdf, prospect, intel, fee), timeout=45.0,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Agent report PDF generation failed for %s: %s", prospect.id, exc)
        raise HTTPException(status_code=500, detail="Could not create the PDF just now. Please try again.") from exc
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"Havlo-agent-report-{prospect.property_code}.pdf",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@public_router.get("/prospects/report.pdf")
async def download_report_pdf(
    token: str | None = Query(default=None, max_length=200),
    code: str | None = Query(default=None, max_length=12),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """The paid report as a generated A4 PDF (report_v2_pdf.py for the
    20-factor report; the older report's own layout otherwise), rather than the
    browser printing the page."""
    prospect = await _get_prospect_by_access(db, token=token, property_code=code)
    if prospect.payment_status != "completed":
        raise HTTPException(status_code=402, detail="This full report is locked until payment is complete.")
    if analyst_review.report_on_hold(prospect):
        raise HTTPException(status_code=423, detail="Your report is with your analyst and will be ready soon.")
    if not is_report_expanded(prospect):
        raise HTTPException(status_code=409, detail="Your full report is still being written. Please try again in a minute.")
    from app.services import report_writer

    v2 = report_writer.report_is_v2(json.loads(current_report_json(prospect) or "{}"))
    build = report_v2_pdf.generate_v2_report_pdf if v2 else generate_full_report_pdf
    try:
        path = await asyncio.wait_for(asyncio.to_thread(build, prospect), timeout=60.0)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Report PDF generation failed for %s: %s", prospect.id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Could not create the PDF just now. Please try again.") from exc
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"Havlo-property-assessment-{prospect.property_code}.pdf",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@public_router.post("/agents/share-link", response_model=AgentTokenResponse)
async def agent_share_link(payload: AgentTokenRequest, db: AsyncSession = Depends(get_db)) -> AgentTokenResponse:
    """A link to the agency's listings for the agent to pass on (to a
    colleague, a vendor...): its own token, not the agent's."""
    account = await agent_campaign.find_account(db, token=payload.token)
    if account is None:
        raise HTTPException(status_code=404, detail="We could not find that agency.")
    token = agent_campaign.issue_account_token(account)
    await db.commit()
    return AgentTokenResponse(token=token)


@public_router.post("/agents/portfolio-link", response_model=AgentTokenResponse)
async def agent_portfolio_link(payload: AgentTokenRequest, db: AsyncSession = Depends(get_db)) -> AgentTokenResponse:
    """From one of an agency's property pages, a way back to all its
    listings (for when the browser doesn't still have one)."""
    prospect = await _get_prospect_by_access(db, token=payload.token)
    if prospect.audience != "agent" or not prospect.agent_account_id:
        raise HTTPException(status_code=404, detail="This property isn't part of an agency's listings.")
    account = await db.get(StaleAgentAccount, prospect.agent_account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="We could not find that agency.")
    token = agent_campaign.issue_account_token(account)
    await db.commit()
    return AgentTokenResponse(token=token)


@public_router.get("/prospects-console/agents", response_model=AgentConsoleListResponse)
async def list_console_agents(
    db: AsyncSession = Depends(get_db),
    q: str | None = Query(default=None, description="Search company, brand or agency code"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AgentConsoleListResponse:
    filters = [StaleAgentAccount.listing_count >= agent_campaign.MIN_LISTINGS]
    if q and q.strip():
        like = f"%{q.strip()}%"
        filters.append(or_(
            StaleAgentAccount.company_name.ilike(like),
            StaleAgentAccount.brand.ilike(like),
            StaleAgentAccount.agent_code.ilike(like),
        ))
    total = int((await db.execute(select(func.count()).select_from(StaleAgentAccount).where(*filters))).scalar() or 0)
    accounts = (await db.execute(
        select(StaleAgentAccount).where(*filters)
        .order_by(StaleAgentAccount.listing_count.desc(), StaleAgentAccount.company_name)
        .limit(limit).offset(offset)
    )).scalars().all()
    progress = {
        row.agent_account_id: (int(row.opened), int(row.unlocked))
        for row in (await db.execute(
            select(
                StaleListingProspect.agent_account_id,
                func.count().label("opened"),
                func.count(StaleListingProspect.unlocked_at).label("unlocked"),
            )
            .where(StaleListingProspect.agent_account_id.in_([a.id for a in accounts]))
            .group_by(StaleListingProspect.agent_account_id)
        )).all()
    } if accounts else {}
    return AgentConsoleListResponse(
        total=total,
        items=[
            AgentConsoleItem(
                account_id=str(a.id),
                agent_code=a.agent_code,
                company_name=agent_campaign.display_company_name(a.company_name),
                brand=a.brand,
                letter_branch_name=a.letter_branch_name,
                letter_address=a.letter_address,
                listing_count=a.listing_count,
                letter_first_downloaded_at=a.letter_first_downloaded_at,
                code_looked_up_at=a.code_looked_up_at,
                properties_opened=progress.get(a.id, (0, 0))[0],
                properties_unlocked=progress.get(a.id, (0, 0))[1],
                letter_version=a.letter_version,
                contact_name=a.contact_name,
                contact_email=a.contact_email,
                contact_phone=a.contact_phone,
                unsubscribed=a.unsubscribed_at is not None,
            )
            for a in accounts
        ],
    )


@public_router.post("/prospects-console/agents/letter-versions")
async def assign_agent_letter_versions(payload: AgentLetterVersionsRequest, db: AsyncSession = Depends(get_db)) -> dict:
    """Record which test version of the letter (1-5) each agency is sent;
    its letter is then built in that version."""
    wanted: dict[uuid.UUID, int] = {}
    for a in payload.assignments:
        try:
            wanted[uuid.UUID(a.account_id)] = a.version
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid account id: {a.account_id}")
    accounts = (await db.execute(
        select(StaleAgentAccount).where(StaleAgentAccount.id.in_(list(wanted)))
    )).scalars().all()
    for account in accounts:
        account.letter_version = wanted[account.id]
    await db.commit()
    counts: dict[int, int] = {}
    for account in accounts:
        counts[account.letter_version] = counts.get(account.letter_version, 0) + 1
    return {"updated": len(accounts), "not_found": len(wanted) - len(accounts),
            "by_version": {str(v): n for v, n in sorted(counts.items())}}


@public_router.post("/prospects-console/agents/refresh")
async def refresh_console_agents(db: AsyncSession = Depends(get_db)) -> dict[str, int]:
    """Rebuild the agency list from prospects' agent details."""
    return await agent_campaign.refresh_agent_accounts(db)


async def _agent_letter_path(db: AsyncSession, account: StaleAgentAccount) -> str:
    """Generate the agency's letter with a fresh QR token (earlier tokens
    keep working), stamping the first download."""
    prospects = await agent_campaign.portfolio(db, account)
    token = agent_campaign.issue_account_token(account)
    if account.letter_first_downloaded_at is None:
        account.letter_first_downloaded_at = datetime.now(timezone.utc)
    await db.commit()
    return await asyncio.to_thread(
        agent_campaign.generate_agent_letter_pdf, account, prospects, token, _frontend_base_url()
    )


@public_router.get("/prospects-console/agents/letters.pdf")
async def download_agent_letters_merged(
    db: AsyncSession = Depends(get_db),
    only_new: bool = Query(default=True, description="Only agencies whose letter hasn't been downloaded yet"),
) -> Response:
    """Every agency letter in one PDF, for printing in one go."""
    from pypdf import PdfWriter

    filters = [StaleAgentAccount.listing_count >= agent_campaign.MIN_LISTINGS]
    if only_new:
        filters.append(StaleAgentAccount.letter_first_downloaded_at.is_(None))
    accounts = (await db.execute(
        select(StaleAgentAccount).where(*filters).order_by(StaleAgentAccount.listing_count.desc())
    )).scalars().all()
    if not accounts:
        raise HTTPException(status_code=404, detail="No agency letters to download.")
    writer = PdfWriter()
    for account in accounts:
        writer.append(await _agent_letter_path(db, account))
    buf = io.BytesIO()
    writer.write(buf)
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="Havlo-agent-letters-{len(accounts)}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@public_router.get("/prospects-console/agents/{account_id}/letter.pdf")
async def download_agent_letter(account_id: str, db: AsyncSession = Depends(get_db)) -> FileResponse:
    try:
        account = await db.get(StaleAgentAccount, uuid.UUID(account_id))
    except ValueError:
        account = None
    if account is None:
        raise HTTPException(status_code=404, detail="Agency not found.")
    path = await _agent_letter_path(db, account)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"Havlo-agent-letter-{account.agent_code}.pdf",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )
