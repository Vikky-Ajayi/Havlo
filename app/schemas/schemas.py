"""Pydantic request/response schemas for all API endpoints."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator


# ── Shared ─────────────────────────────────────────────────────────────────────

class MessageResponse(BaseModel):
    message: str


# ── Auth ───────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    phone_country_code: str = Field(..., min_length=1, max_length=10)
    phone_number: str = Field(..., min_length=4, max_length=30)
    role: str = Field(..., pattern="^(buyer|seller|agent)$")
    password: str = Field(..., min_length=8)

    @field_validator("phone_country_code")
    @classmethod
    def code_must_start_with_plus(cls, v: str) -> str:
        if not v.startswith("+"):
            v = "+" + v
        return v


class RegisterResponse(BaseModel):
    message: str
    user_id: str
    role: str
    access_token: str
    token_type: str = "bearer"
    onboarding_complete: bool = False
    is_admin: bool = False
    profile: "LoginUserProfile | None" = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginUserProfile(BaseModel):
    id: str
    email: str
    first_name: str
    last_name: str
    phone_country_code: str
    phone_number: str
    role: str
    onboarding_complete: bool
    is_admin: bool = False


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    onboarding_complete: bool
    is_admin: bool = False
    profile: LoginUserProfile


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class VerifyResetOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)


class VerifyResetOtpResponse(BaseModel):
    message: str
    reset_token: str


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(..., min_length=16)
    new_password: str = Field(..., min_length=8)


# ── User / Profile ─────────────────────────────────────────────────────────────

class UserProfile(BaseModel):
    id: str
    supabase_uid: str
    email: str
    first_name: str
    last_name: str
    phone_country_code: str
    phone_number: str
    full_phone: str
    role: str
    onboarding_complete: bool
    is_admin: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Admin Messaging ────────────────────────────────────────────────────────────

class AdminUserOut(BaseModel):
    id: str
    first_name: str
    last_name: str
    full_name: str
    email: str
    role: str
    phone: str
    created_at: datetime
    conversation_count: int
    last_message_at: Optional[datetime] = None
    has_unread: bool = False
    unread_count: int = 0


class AdminStartConversationRequest(BaseModel):
    user_id: str
    subject: str = Field(..., min_length=1, max_length=500)
    initial_message: Optional[str] = Field(None, max_length=5000)
    sender_name: str = Field(default="Havlo Advisory", max_length=255)
    team_member_initials: str = Field(default="HA", max_length=10)
    team_member_color: str = Field(default="#0052B4", max_length=20)


class AdminSendRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)
    sender_name: str = Field(default="Havlo Advisory", max_length=255)


class UpdateProfileRequest(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone_country_code: Optional[str] = Field(None, min_length=1, max_length=10)
    phone_number: Optional[str] = Field(None, min_length=4, max_length=30)

    @field_validator("phone_country_code")
    @classmethod
    def code_must_start_with_plus(cls, v: Optional[str]) -> Optional[str]:
        if v and not v.startswith("+"):
            v = "+" + v
        return v


class UpdatePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)


# Buy Abroad favourites: listing ids are the listings' rightmove_id.
FavouriteListingId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class FavouriteListingsRequest(BaseModel):
    listing_ids: list[FavouriteListingId] = Field(..., min_length=1, max_length=200)


class FavouriteListingsResponse(BaseModel):
    listing_ids: list[str]


# ── Onboarding ─────────────────────────────────────────────────────────────────

class OnboardingRequest(BaseModel):
    services: list[str] = Field(..., min_length=1)
    countries: list[str] = Field(..., min_length=1)
    property_type: str = Field(..., min_length=1)
    timeframe: str = Field(..., min_length=1)
    budget_amount: Optional[str] = None
    budget_currency: str = "GBP"


class OnboardingResponse(BaseModel):
    message: str
    onboarding_id: str


# ── Messaging ──────────────────────────────────────────────────────────────────

class ConversationOut(BaseModel):
    id: str
    team_member_name: str
    team_member_initials: str
    team_member_color: str
    subject: str
    last_message_at: Optional[datetime] = None
    last_message_snippet: Optional[str] = None
    unread_count: int = 0

    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    id: str
    content: str
    sender_type: str
    sender_name: str
    created_at: datetime
    is_me: bool  # True when sender_type == "user"
    is_edited: bool = False
    edited_at: Optional[datetime] = None
    is_deleted: bool = False
    attachment_url: Optional[str] = None
    attachment_filename: Optional[str] = None
    attachment_mime: Optional[str] = None
    attachment_size: Optional[int] = None
    read_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class EditMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)


class ConversationDetailOut(BaseModel):
    id: str
    team_member_name: str
    team_member_initials: str
    team_member_color: str
    subject: str
    messages: list[MessageOut]

    model_config = {"from_attributes": True}


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)


class SendMessageResponse(BaseModel):
    message: MessageOut


# ── Session Booking ────────────────────────────────────────────────────────────

class BuyAbroadCheckoutRequest(BaseModel):
    """The Buy Abroad basket's consultation deposit, paid through Flutterwave."""
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field("", max_length=100)
    email: EmailStr
    phone_country_code: str = Field("+44", max_length=10)
    phone_number: str = Field("", max_length=30)
    # The method picked in the basket's "How would you like to pay?" step.
    payment_method: Optional[Literal["card", "bank", "crypto"]] = None


class BuyAbroadCheckoutResponse(BaseModel):
    booking_id: str
    checkout_url: str
    tx_ref: str
    amount: float
    currency: str


class BuyAbroadVerifyRequest(BaseModel):
    tx_ref: str = Field(..., min_length=6, max_length=100)


class BuyAbroadVerifyResponse(BaseModel):
    paid: bool
    status: str
    calendly_url: Optional[str] = None


class BookSessionRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    phone_country_code: str = Field(..., min_length=1, max_length=10)
    phone_number: str = Field(..., min_length=4, max_length=30)
    email: EmailStr
    preferred_date: str
    preferred_time: str

    @field_validator("phone_country_code")
    @classmethod
    def code_must_start_with_plus(cls, v: str) -> str:
        if not v.startswith("+"):
            v = "+" + v
        return v


class BookSessionResponse(BaseModel):
    booking_id: str
    checkout_url: str
    checkout_id: str
    amount: float
    currency: str
    message: str


class PaymentStatusResponse(BaseModel):
    checkout_id: str
    status: str
    paid: bool
    redirect_url: Optional[str] = None  # Calendly link after successful payment


# ── Property Matching ──────────────────────────────────────────────────────────

class PropertyMatchingRequest(BaseModel):
    property_type: str = Field(..., min_length=1)
    location: str = Field(..., min_length=1)
    budget_amount: Optional[str] = None
    budget_currency: str = "GBP"
    bedrooms: Optional[str] = None
    bathrooms: Optional[str] = None
    additional_requirements: Optional[str] = None
    contact_preference: str = "email"


class PropertyMatchingResponse(BaseModel):
    request_id: str
    message: str


# ── Elite Property ─────────────────────────────────────────────────────────────

class ElitePropertyRequest(BaseModel):
    property_address: str = Field(..., min_length=1)
    property_type: str = Field(..., min_length=1)
    asking_price: Optional[str] = None
    asking_price_currency: str = "GBP"
    description: Optional[str] = None
    target_buyer_profile: Optional[str] = None
    additional_info: Optional[str] = None


class ElitePropertyResponse(BaseModel):
    application_id: str
    message: str


# ── Sell Faster ────────────────────────────────────────────────────────────────

class SellFasterRequest(BaseModel):
    plan_id: str = Field(..., pattern="^(launch|global|global-plus|worldwide|private-client)$")
    plan_name: str
    property_address: str = Field(..., min_length=1)
    property_type: str = Field(..., min_length=1)
    asking_price: Optional[str] = None
    target_countries: list[str] = Field(..., min_length=1)
    contact_preference: str = "you"
    agent_name: Optional[str] = None
    agent_email: Optional[str] = None
    agent_phone: Optional[str] = None
    additional_info: Optional[str] = None


class SellFasterResponse(BaseModel):
    application_id: str
    checkout_url: str
    checkout_id: str
    total_amount: float
    currency: str
    message: str


# ── Sale Audit ─────────────────────────────────────────────────────────────────

class SaleAuditRequest(BaseModel):
    listing_url: Optional[str] = None
    time_on_market: Optional[str] = None
    number_of_viewings: Optional[str] = None
    number_of_offers: Optional[str] = None
    original_asking_price: Optional[str] = None
    current_asking_price: Optional[str] = None
    price_currency: str = "GBP"
    estate_agent_name: Optional[str] = None
    property_description: Optional[str] = None
    main_challenges: Optional[str] = None


class SaleAuditResponse(BaseModel):
    request_id: str
    checkout_url: str
    checkout_id: str
    amount: float
    currency: str
    message: str


# ── Buyer Network ──────────────────────────────────────────────────────────────

class BuyerNetworkRequest(BaseModel):
    package_id: str = Field(..., pattern="^(partner|growth|private)$")
    package_name: str
    company_name: Optional[str] = None
    number_of_properties: Optional[str] = None
    property_types: list[str] = Field(..., min_length=1)
    target_markets: list[str] = Field(..., min_length=1)
    contact_preference: str = "email"
    additional_info: Optional[str] = None
    discount_code: Optional[str] = None


class PropertyDemandCheckRequest(BaseModel):
    property_address: str = Field(..., min_length=1, max_length=500)
    city: str = Field(..., min_length=1, max_length=200)
    postcode: str = Field(..., min_length=1, max_length=50)
    listing_url: Optional[str] = Field(None, max_length=1000)


class PropertyDemandCheckResponse(BaseModel):
    ok: bool = True
    city: str
    markets: list[str]


class BuyerNetworkResponse(BaseModel):
    application_id: str
    checkout_url: str
    checkout_id: str
    total_amount: float
    currency: str
    message: str


class PublicAssessRequest(BaseModel):
    property_url: Optional[str] = Field(None, max_length=2000)
    property_address: Optional[str] = Field(None, max_length=500)
    email: str = Field(..., min_length=1, max_length=320)
    phone: str = Field(..., min_length=1, max_length=30)
    phone_country_code: str = Field("+44", max_length=10)
    property_title: Optional[str] = Field(None, max_length=500)
    property_price: Optional[str] = Field(None, max_length=100)
    property_bedrooms: Optional[str] = Field(None, max_length=50)
    property_description: Optional[str] = Field(None, max_length=5000)
    property_listing_link: Optional[str] = Field(None, max_length=2000)
    property_image_url: Optional[str] = Field(None, max_length=2000)


class PublicAssessProperty(BaseModel):
    title: str
    address: str
    price: str
    image: str
    bedrooms: str
    bathrooms: str
    property_type: str


class PublicAssessPricing(BaseModel):
    plan_id: str
    plan_name: str
    setup_fee: str
    monthly_from: str
    is_custom: bool = False


class PublicAssessResponse(BaseModel):
    session_id: str
    report: str
    property: PublicAssessProperty
    pricing: PublicAssessPricing


# ── Stale Listings ──────────────────────────────────────────────────────────────

class StaleListingSubmitRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    phone_country_code: str = Field("+44", max_length=10)
    phone: str = Field(..., min_length=4, max_length=30)
    package: str = Field(..., pattern="^(quick_insight|professional_review|premium_strategy|listing_recovery_assessment|free_trial_assessment)$")
    property_address: Optional[str] = Field(None, max_length=500)
    listing_url: Optional[str] = Field(None, max_length=2000)
    questions_data: dict = Field(default_factory=dict)
    redirect_url: Optional[str] = Field(None, max_length=2000)
    promo_code: Optional[str] = Field(None, max_length=100)


class StaleListingSubmitResponse(BaseModel):
    assessment_id: str
    reference: str
    checkout_url: str
    checkout_id: str
    amount: float
    message: str


class StaleListingPromoVerifyRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    package: str = Field(..., pattern="^(quick_insight|professional_review|premium_strategy|listing_recovery_assessment|free_trial_assessment)$")


class StaleListingPromoVerifyResponse(BaseModel):
    valid: bool
    message: str


class AgencyPricingRequest(BaseModel):
    agency_name: str = Field(..., min_length=1, max_length=200)
    website: Optional[str] = Field(None, max_length=500)
    contact_person: str = Field(..., min_length=1, max_length=200)
    phone: str = Field(..., min_length=4, max_length=50)
    email: EmailStr
    preferred_callback_time: str = Field(..., min_length=1, max_length=200)


class StaleListingScores(BaseModel):
    photos: int = 50
    pricing: int = 50
    description: int = 50
    positioning: int = 50


class StaleListingKeyFinding(BaseModel):
    title: str
    description: str
    type: str
    icon: Optional[str] = None


class StaleListingComparableSale(BaseModel):
    address: str
    beds: int = 0
    property_type: str = ""
    sold_asking: str = ""
    is_subject: bool = False


class StaleListingActionItem(BaseModel):
    priority: str
    title: str
    description: str
    bullets: list[str] = Field(default_factory=list)


class StaleListingListingSnapshot(BaseModel):
    title: str = ""
    address: str = ""
    price: str = ""
    image: str = ""
    bedrooms: str = ""
    bathrooms: str = ""
    property_type: str = ""
    platform: str = ""


class StaleListingReportData(BaseModel):
    overall_score: int = 50
    scores: StaleListingScores = Field(default_factory=StaleListingScores)
    key_findings: list[StaleListingKeyFinding] = Field(default_factory=list)
    action_plan: list[StaleListingActionItem] = Field(default_factory=list)
    comparable_sales: list[StaleListingComparableSale] = Field(default_factory=list)
    pricing_recommendation: str = ""
    pricing_recommendation_detail: str = ""
    executive_summary: str = ""
    days_on_market: Optional[int] = None


class StaleListingReportResponse(BaseModel):
    assessment_id: str
    reference: str
    email: str
    package: str
    property_address: Optional[str]
    listing_url: Optional[str]
    listing_image_url: Optional[str] = None
    listing_snapshot: Optional[StaleListingListingSnapshot] = None
    report_status: str
    payment_status: str
    report_data: Optional[StaleListingReportData]
    preview_mode: bool = False
    agent_notes: Optional[str] = None
    created_at: str


class StaleProspectLookupRequest(BaseModel):
    property_code: str = Field(..., min_length=4, max_length=12)
    # The visitor's UTM tags, first and latest tagged visit (app/services/attribution.py).
    attribution: Optional[dict] = None


class StaleProspectCheckoutRequest(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    property_code: Optional[str] = Field(None, min_length=4, max_length=12)
    redirect_url: Optional[str] = Field(None, max_length=2000)
    promo_code: Optional[str] = Field(None, max_length=100)
    payment_method: str = Field("card", pattern="^(card|bank_transfer)$")
    # The seller pages' packages: add-ons paid in this same card payment
    # ("listing_rewrite", "relaunch_strategy"; app/services/stale_prospect_addons.py).
    addons: list[str] = Field(default_factory=list, max_length=5)
    # The visitor's UTM tags, first and latest tagged visit (app/services/attribution.py).
    attribution: Optional[dict] = None
    # Sent only when the visitor has accepted cookies: {"consent": true, "fbp",
    # "fbc"}, kept for the Purchase Meta gets once SumUp confirms
    # (app/services/meta_capi.py).
    meta: Optional[dict] = None


class StaleProspectConfirmRequest(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    property_code: Optional[str] = Field(None, min_length=4, max_length=12)


class StaleProspectDetailsRequest(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    property_code: Optional[str] = Field(None, min_length=4, max_length=12)
    full_name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    # The form no longer asks for it; still checked when a client sends it.
    confirm_email: Optional[EmailStr] = None
    # Optional on the seller pages' one-screen form (Dec 2026): "for a text
    # when your report is ready". Blank or missing means no number.
    mobile_number: Optional[str] = Field(None, max_length=50)
    # The analyst-review funnel's "send me occasional tips" box (None: not asked).
    marketing_opt_in: Optional[bool] = None
    # The visitor's UTM tags, first and latest tagged visit (app/services/attribution.py).
    attribution: Optional[dict] = None


class AdsStartRequest(BaseModel):
    """Ads landing page: the pasted listing link (app/services/ads_funnel.py)."""
    listing_url: str = Field(..., min_length=10, max_length=1000)
    audience: Literal["owner", "agent"] = "owner"
    # Which landing page: "meta" (/assess/...), "google" (/g/...),
    # "review" (/review/..., the analyst-review funnel) or "sell" (/sell).
    channel: Literal["meta", "google", "review", "sell", "rm", "meta2", "promo", "campaign"] = "meta"
    # From a reminder email's link, when the visitor came back through one.
    reminder_token: Optional[str] = Field(None, max_length=100)
    # A Zoopla listing we couldn't read: the address and asking price the
    # visitor typed in instead (ads_funnel.ManualDetailsNeeded).
    manual_address: Optional[str] = Field(None, max_length=300)
    manual_price: Optional[float] = Field(None, gt=0, lt=1_000_000_000)
    # The visitor's UTM tags, first and latest tagged visit (app/services/attribution.py).
    attribution: Optional[dict] = None


class AdsStartResponse(BaseModel):
    token: str
    audience: str
    property_code: str
    prefill: dict[str, str] = {}


class AdsReminderRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    audience: Literal["owner", "agent"] = "owner"
    channel: Literal["meta", "google", "review", "sell", "rm", "meta2", "promo", "campaign"] = "meta"


class AdsReminderLeadResponse(BaseModel):
    first_name: str
    email: str
    audience: str
    url_submitted: bool


class StaleProspectAdminCreateRequest(BaseModel):
    """Manual-create flow (ops console): for a listing that meets every
    automated criterion except having a scrapeable postal-quality address.
    The admin supplies the real address by hand, as one free-text field —
    trusted outright and used verbatim rather than re-validated the way an
    auto-scraped displayAddress would be. Everything else (price, days on
    market, property type) is read from scraping the listing itself, same
    as the automated discovery pipeline — the admin isn't asked to
    duplicate what the listing already states."""
    rightmove_url: str = Field(..., min_length=8, max_length=2000)
    address: str = Field(..., min_length=5, max_length=500)
    country: Literal["UK", "US"] = "UK"


class StaleProspectPreviewResponse(BaseModel):
    prospect_id: str
    property_code: str
    property_address: str
    rightmove_url: str
    asking_price: Optional[float] = None
    listing_duration_days: Optional[int] = None
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    listing_snapshot: dict = Field(default_factory=dict)
    # Set when Rightmove only gave a "Reduced on" date: YYYY-MM-DD, or "" if
    # that date couldn't be read. listing_duration_days then counts from the
    # reduction, so it's shown as "Date Reduced" rather than days on market.
    reduced_date: Optional[str] = None
    preview: dict = Field(default_factory=dict)
    payment_status: str
    is_unlocked: bool
    # Lets the frontend wizard resume at the right step on reload instead of
    # forcing every visit back through Confirm Property / Your Details.
    property_confirmed: bool = False
    has_contact_details: bool = False
    # Details are now collected before the Assessment, so having them no
    # longer means the owner reached Payment - only an actual checkout does.
    checkout_started: bool = False
    # "agent" for an agency's own copy opened from /check/agent (see
    # app/services/agent_campaign.py), so the funnel can word things for agents.
    audience: str = "owner"
    # This lead's full-report price (unlock_price_for): £99, or the £49 kept
    # for leads already in the funnel when the price rose (Nov 2026).
    unlock_price: Optional[float] = None
    # The usual £99, shown crossed out beside a limited-time offer price
    # (the /offer page's £59). None otherwise.
    offer_was_price: Optional[float] = None
    # Analyst-review funnel (/review/...) purchases: paid (is_unlocked) but the analyst
    # review isn't finished, so the report opens at analyst_review_due_at at
    # the latest. See app/services/analyst_review.py.
    report_on_hold: bool = False
    analyst_review_due_at: Optional[str] = None
    # The ads funnel writes the report in the background after the listing
    # link: "pending" until it's in (preview empty), "failed" if writing it
    # failed (POST /prospects/report-retry starts it again), else "ready".
    report_status: str = "ready"
    # Paid by card and not a test order (attribution.count_as_sale): the only
    # purchase the page may report to Meta or Tag Manager.
    count_as_sale: bool = False


class AgentLookupRequest(BaseModel):
    agent_code: str = Field(..., min_length=5, max_length=12)


class MonitorTokenRequest(BaseModel):
    token: str = Field(..., max_length=200)


class MonitorChecklistRequest(BaseModel):
    token: str = Field(..., max_length=200)
    key: str = Field(..., max_length=40)
    done: bool


class ProspectMonitorLinkRequest(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    property_code: Optional[str] = Field(None, max_length=12)


class ProspectNextStepsCheckoutRequest(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    property_code: Optional[str] = Field(None, min_length=4, max_length=12)
    items: list[str] = Field(..., min_length=1, max_length=10)
    redirect_url: Optional[str] = Field(None, max_length=2000)
    # The visitor's UTM tags, first and latest tagged visit (app/services/attribution.py).
    attribution: Optional[dict] = None


class ProspectReportFiguresRequest(BaseModel):
    """The figures only the agent can see (views, enquiries, viewings,
    offers, feedback), typed into the report's Listing Engagement or
    Viewing-to-Offer card: that factor is rewritten from them
    (report_owner_figures.py)."""
    token: Optional[str] = Field(None, max_length=200)
    property_code: Optional[str] = Field(None, min_length=4, max_length=12)
    factor: Literal["engagement", "viewing_conversion"]
    figures: dict[str, Union[int, float, str, None]] = Field(default_factory=dict, max_length=10)


class AgentOpenPropertyRequest(BaseModel):
    token: Optional[str] = Field(None, max_length=200)
    agent_code: Optional[str] = Field(None, max_length=12)
    prospect_id: str = Field(..., max_length=64)


class AgentPortfolioProperty(BaseModel):
    prospect_id: str
    property_address: str
    asking_price: Optional[float] = None
    days_on_market: int
    # Set (YYYY-MM-DD, or "" if unreadable) when the listing qualified through
    # a price reduction: days_on_market then counts from the reduction, so
    # it's shown as "Reduced <date>" instead.
    reduced_date: Optional[str] = None
    bedrooms: Optional[int] = None
    property_type: Optional[str] = None
    image_url: Optional[str] = None
    branch_name: Optional[str] = None
    # new | opened | in_progress | unlocked -- this agency's own progress.
    status: str = "new"


class AgentPortfolioResponse(BaseModel):
    agent_code: str
    company_name: str
    brand: Optional[str] = None
    logo_url: Optional[str] = None
    # A link token for this browser to keep, so it can come back to the
    # portfolio from a property without re-entering the code.
    token: str
    properties: list[AgentPortfolioProperty]


class AgentOpenPropertyResponse(BaseModel):
    token: str


class AgentConsoleItem(BaseModel):
    account_id: str
    agent_code: str
    company_name: str
    brand: Optional[str] = None
    letter_branch_name: Optional[str] = None
    letter_address: Optional[str] = None
    listing_count: int
    letter_first_downloaded_at: Optional[datetime] = None
    code_looked_up_at: Optional[datetime] = None
    properties_opened: int = 0
    properties_unlocked: int = 0
    letter_version: Optional[int] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    unsubscribed: bool = False


class AgentConsoleListResponse(BaseModel):
    items: list[AgentConsoleItem]
    total: int


class StaleProspectCheckoutResponse(BaseModel):
    prospect_id: str
    property_code: str
    checkout_url: str
    checkout_id: str
    amount: float
    currency: str
    unlocked: bool = False
    payment_method: str = "card"
    bank_transfer_reference: Optional[str] = None
    bank_transfer_account_name: Optional[str] = None
    bank_transfer_account_number: Optional[str] = None
    bank_transfer_bank_name: Optional[str] = None


class StaleProspectConfirmResponse(BaseModel):
    prospect_id: str
    property_code: str
    confirmed: bool


class StaleProspectDetailsResponse(BaseModel):
    prospect_id: str
    property_code: str
    contact_name: str


class StaleProspectReportResponse(BaseModel):
    prospect_id: str
    property_code: str
    property_address: str
    rightmove_url: str
    asking_price: Optional[float] = None
    listing_duration_days: Optional[int] = None
    contact_name: Optional[str] = None
    listing_snapshot: dict = Field(default_factory=dict)
    reduced_date: Optional[str] = None  # see StaleProspectPreviewResponse
    report_data: dict = Field(default_factory=dict)
    # Set whenever report_data.comparable_sales holds HM Land Registry sales;
    # must be shown alongside them (Open Government Licence).
    sold_comparables_attribution: Optional[str] = None
    payment_status: str
    audience: str = "owner"  # "agent": an agency's copy, shown the agent report
    # False while the full (paid) write is still running in the background.
    report_expanded: bool = False


class StaleProspectSoldComparable(BaseModel):
    address: str
    property_type: str
    price: int
    date: str  # YYYY-MM-DD


class StaleProspectSoldComparablesResponse(BaseModel):
    """Recent recorded sales near the property (HM Land Registry); empty when
    none are found or the area isn't covered."""
    sales: list[StaleProspectSoldComparable] = Field(default_factory=list)
    attribution: Optional[str] = None


class StaleProspectAdminCreateResponse(BaseModel):
    prospect_id: str
    property_code: str
    qr_url: str
    preview_url: str
    letter_pdf_path: Optional[str] = None
    email_sent: bool = False


class StaleProspectConsoleListItem(BaseModel):
    prospect_id: str
    property_code: str
    property_address: str
    postcode: Optional[str] = None
    city: Optional[str] = None
    rightmove_url: str
    asking_price: Optional[float] = None
    listing_duration_days: Optional[int] = None
    property_type: Optional[str] = None
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    image_url: Optional[str] = None
    processing_status: str
    payment_status: str
    is_manual: bool = False
    # "meta_seller" / "meta_agent_listing" / "google_seller" /
    # "google_agent_listing": came in through an ads landing page.
    lead_source: Optional[str] = None
    treated_at: Optional[str] = None
    created_at: str
    # When the customer first entered this property's code or opened its
    # QR link -- None if they never have.
    code_looked_up_at: Optional[str] = None
    letter_version: Optional[int] = None
    # Where the lead and the sale came from (attribution.summary): {"lead":
    # {label, source, medium, campaign, ...}, "purchase": {...}}; None inside
    # when that visit had no UTM tags.
    came_from: dict = Field(default_factory=dict)
    # Unlocked with the free promo code or placed from an internal address.
    test_order: bool = False
    # When their Trustpilot review invitation was requested (promo code).
    trustpilot_invited_at: Optional[str] = None


class StaleProspectConsoleListResponse(BaseModel):
    items: list[StaleProspectConsoleListItem]
    total: int
    cities: list[str] = Field(default_factory=list)
    property_codes_used: Optional[int] = None
    property_codes_total: int = 10_000


class StaleProspectConsoleDetail(StaleProspectConsoleListItem):
    listing_snapshot: dict = Field(default_factory=dict)
    report_data: dict = Field(default_factory=dict)
    is_edited: bool = False
    letter_pdf_path: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None


class StaleProspectAbandonedItem(BaseModel):
    """One prospect a customer actually interacted with by code/token — the
    Follow Up console worklist, spanning the full funnel from "just looked
    up the code" through to paid. `status` is the furthest stage reached:
    "looked_up" | "details_submitted" | "reached_checkout" | "paid"."""
    prospect_id: str
    property_code: str
    property_address: str
    postcode: Optional[str] = None
    city: Optional[str] = None
    asking_price: Optional[float] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    payment_status: str
    status: str
    code_looked_up_at: Optional[str] = None
    property_confirmed_at: Optional[str] = None
    contact_details_submitted_at: Optional[str] = None
    abandonment_emails_sent: int = 0
    abandonment_sms_sent: int = 0
    unsubscribed_at: Optional[str] = None
    sms_unsubscribed_at: Optional[str] = None
    # We stopped texting this number ourselves (it can't receive texts).
    sms_stopped_at: Optional[str] = None
    sms_stopped_reason: Optional[str] = None
    treated_at: Optional[str] = None
    # "agent" when this is an agency's copy (from /check/agent), with the
    # agency's name and its agency code, so the follow-up list doesn't read
    # it as the owner and shows which agency looked the property up.
    audience: str = "owner"
    agent_company: Optional[str] = None
    agent_code: Optional[str] = None
    # Leads from the Meta / Google / analyst-review landing pages: their
    # lead_source (e.g. "meta_seller", "review_agent") and the Rightmove link they pasted.
    lead_source: Optional[str] = None
    rightmove_url: Optional[str] = None
    # First time they reached the checkout page (Payment / Preview & pay).
    checkout_visited_at: Optional[str] = None
    unlocked_at: Optional[str] = None
    # Analyst-review funnel purchases (app/services/analyst_review.py):
    # when the report is due out, when it went out, and when the "report
    # ready" email was delivered. All None for every other funnel.
    analyst_review_due_at: Optional[str] = None
    report_released_at: Optional[str] = None
    report_ready_emailed_at: Optional[str] = None
    # Paid orders for the optional services after the report (Listing
    # Rewrite, Relaunch Strategy): what, how much, when, and whether the team
    # was emailed to do the work. Empty when they haven't bought one.
    addon_orders: list["StaleProspectAddonOrderSummary"] = Field(default_factory=list)
    # Where the lead and the sale came from (attribution.summary): {"lead":
    # {label, source, medium, campaign, ...}, "purchase": {...}}; None inside
    # when that visit had no UTM tags.
    came_from: dict = Field(default_factory=dict)
    # Unlocked with the free promo code or placed from an internal address.
    test_order: bool = False
    # Marked as a test lead in the console: left out of the figures.
    test_lead: bool = False
    # When their Trustpilot review invitation was requested (promo code).
    trustpilot_invited_at: Optional[str] = None


class StaleProspectAddonOrderSummary(BaseModel):
    items: list[str] = Field(default_factory=list)
    amount: float = 0
    currency: str = "GBP"
    payment_method: Optional[str] = None  # card | promo
    reference: Optional[str] = None
    paid_at: Optional[str] = None
    team_emailed_at: Optional[str] = None
    # Where this order came from (attribution.order_summary).
    came_from: Optional[dict] = None


class StaleProspectAbandonedResponse(BaseModel):
    items: list[StaleProspectAbandonedItem]
    total: int
    stage_counts: dict[str, int] = Field(default_factory=dict)
    # Paid analyst-review reports still held for the analyst, under the
    # same search / funnel filters (for the "Awaiting analyst review" filter).
    awaiting_review: int = 0
    # People who've paid for an add-on, under the same filters.
    addons_paid: int = 0


class StaleProspectReleaseReportResponse(BaseModel):
    prospect_id: str
    released: bool
    report_released_at: Optional[str] = None


class StaleProspectConsoleEditRequest(BaseModel):
    report_data: dict


class StaleProspectConsoleDeleteRequest(BaseModel):
    code: str = Field(..., max_length=32)


class StaleProspectConsoleDeleteResponse(BaseModel):
    deleted: bool
    prospect_id: str


class StaleProspectConsoleAddressEditRequest(BaseModel):
    property_address: str = Field(..., min_length=1, max_length=500)


class StaleProspectConsoleTreatedRequest(BaseModel):
    treated: bool


class StaleProspectDiscoveryRunRequest(BaseModel):
    dry_run: bool = True
    location_names: Optional[list[str]] = None
    max_candidates: int = Field(25, ge=1, le=250)
    max_pages_per_location: int = Field(2, ge=1, le=10)
    min_price: int = Field(500000, ge=500000)
    min_days_on_market: int = Field(180, ge=180)


class StaleProspectUsScanRequest(BaseModel):
    """America console 'Scan Zillow' button: one on-demand discovery run."""
    dry_run: bool = False
    location_names: Optional[list[str]] = None
    max_candidates: int = Field(40, ge=1, le=100)
    max_tail_pages: int = Field(4, ge=1, le=20)
    min_price: int = Field(500000, ge=100000)
    min_days_on_market: int = Field(180, ge=30)


class StaleProspectDiscoveryRunResponse(BaseModel):
    run_id: str
    status: str
    country: str = "UK"
    dry_run: bool
    location_names: list[str] = Field(default_factory=list)
    min_price: int
    min_days_on_market: int
    max_candidates: int
    max_pages_per_location: int
    candidates_seen: int = 0
    eligible_count: int = 0
    created_prospects_count: int = 0
    skipped_count: int = 0
    failed_count: int = 0
    results: dict = Field(default_factory=dict)
    error_message: Optional[str] = None
    letters_zip_status: Optional[str] = None
    letters_zip_filename: Optional[str] = None
    letters_zip_error: Optional[str] = None
    letters_zip_total: int = 0
    letters_zip_done: int = 0
    letters_pdf_filename: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    created_at: Optional[str] = None


class LetterVersionAssignment(BaseModel):
    prospect_id: str = Field(..., max_length=64)
    version: int = Field(..., ge=1, le=5)


class AgentTokenRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)


class AgentTokenResponse(BaseModel):
    token: str


class AgentLetterVersionAssignment(BaseModel):
    account_id: str = Field(..., max_length=64)
    version: int = Field(..., ge=1, le=5)


class AgentLetterVersionsRequest(BaseModel):
    assignments: list[AgentLetterVersionAssignment] = Field(..., min_length=1, max_length=5000)


class LetterVersionsRequest(BaseModel):
    assignments: list[LetterVersionAssignment] = Field(..., min_length=1, max_length=5000)


class StaleProspectLettersZipRequest(BaseModel):
    prospect_ids: list[str] = Field(..., min_length=1, max_length=1000)


class StaleListingAdminItem(BaseModel):
    assessment_id: str
    reference: str
    email: str
    first_name: str
    last_name: str
    package: str
    property_address: Optional[str]
    listing_url: Optional[str]
    listing_image_url: Optional[str] = None
    questions_data: Optional[str] = None
    report_status: str
    payment_status: str
    created_at: str
    ai_report_json: Optional[str]
    agent_edited_report_json: Optional[str] = None
    agent_notes: Optional[str]


class StaleListingAdminFinalizeRequest(BaseModel):
    agent_notes: Optional[str] = None
    agent_edited_report_json: Optional[str] = None
    report_status: str = "completed"


class ProductAccessRequest(BaseModel):
    email: EmailStr


class ProductAccessConsumeRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=512)


class ProductAccessRequestResponse(BaseModel):
    ok: bool = True
    message: str


class ProductAccessConsumeResponse(BaseModel):
    scope: str
    email: EmailStr
    session_token: str
    redirect_path: str
    outcome: str
    records_count: int
    reference: Optional[str] = None


class StaleListingReviewConsumeResponse(BaseModel):
    email: EmailStr
    session_token: str
    redirect_path: str
    assessment_id: str
    reference: str


class StaleListingPortalItem(BaseModel):
    assessment_id: str
    reference: str
    property_address: str = ""
    package: str
    payment_status: str
    report_status: str
    created_at: str


class StaleListingPortalResponse(BaseModel):
    email: EmailStr
    items: list[StaleListingPortalItem] = Field(default_factory=list)


class CustomOfferPortalItem(BaseModel):
    submission_id: str
    reference: str
    property_address: str = ""
    plan_name: str
    payment_status: str
    proposal_status: str
    created_at: str


class CustomOfferPortalResponse(BaseModel):
    email: EmailStr
    items: list[CustomOfferPortalItem] = Field(default_factory=list)


# - Custom Offers -------------------------------------------------------------

class CustomOfferPropertySnapshot(BaseModel):
    title: str = ""
    address: str = ""
    price: str = ""
    description: str = ""
    url: str = ""
    images: list[str] = Field(default_factory=list)
    image: str = ""
    bedrooms: str = ""
    bathrooms: str = ""
    property_type: str = ""
    listed_date: str = ""
    features: list[str] = Field(default_factory=list)
    floor_area: str = ""
    platform: str = ""
    blocked: bool = False


class CustomOfferPropertyOverrides(BaseModel):
    title: Optional[str] = None
    address: Optional[str] = None
    price: Optional[str] = None
    description: Optional[str] = None
    image: Optional[str] = None
    bedrooms: Optional[str] = None
    bathrooms: Optional[str] = None
    property_type: Optional[str] = None


class CustomOfferStepAnswers(BaseModel):
    property_interest: str = ""
    proposal_type: str = ""
    proposed_offer: str = ""
    seller_consideration: str = ""
    flexible_terms: list[str] = Field(default_factory=list)
    buyer_status: str = ""
    proceed_timing: str = ""
    viewed_state: str = ""
    presentation_primary: str = ""
    presentation_risk: str = ""
    presentation_style: str = ""
    full_name: str = ""
    email: EmailStr
    phone: str = Field(..., min_length=4, max_length=50)
    confirm_responses_not_guaranteed: bool = False
    confirm_non_refundable: bool = False
    confirm_information_accurate: bool = False


class CustomOfferScrapeRequest(BaseModel):
    listing_url: str = Field(..., min_length=8, max_length=2000)


class CustomOfferScrapeResponse(BaseModel):
    status: str
    platform: str
    message: str
    property: CustomOfferPropertySnapshot
    missing_fields: list[str] = Field(default_factory=list)


class CustomOfferSubmitRequest(BaseModel):
    listing_url: Optional[str] = Field(None, max_length=2000)
    property_address: Optional[str] = Field(None, max_length=500)
    property_snapshot: CustomOfferPropertySnapshot
    property_overrides: CustomOfferPropertyOverrides = Field(default_factory=CustomOfferPropertyOverrides)
    proposal_data: CustomOfferStepAnswers
    plan_id: str = Field(..., pattern="^(connect|standout|advantage)$")
    redirect_url: Optional[str] = Field(None, max_length=2000)


class CustomOfferSubmitResponse(BaseModel):
    submission_id: str
    reference: str
    checkout_url: str = ""
    checkout_id: str = ""
    amount: float
    currency: str
    message: str


class CustomOfferStatusResponse(BaseModel):
    submission_id: str
    reference: str
    created_at: str
    listing_url: str
    listing_platform: str
    plan_id: str
    plan_name: str
    payment_status: str
    proposal_status: str
    property: CustomOfferPropertySnapshot
    property_overrides: CustomOfferPropertyOverrides
    answers: CustomOfferStepAnswers
    buyer_name: str


class CustomOfferAdminItem(CustomOfferStatusResponse):
    updated_at: str
    buyer_email: str
    buyer_phone: str
    admin_notes: Optional[str] = None


class CustomOfferPaymentVerifyResponse(BaseModel):
    payment_status: str
    proposal_status: str
    reference: str
    portal_session_token: Optional[str] = None
    portal_session_email: Optional[EmailStr] = None
    portal_redirect_path: Optional[str] = None


class CustomOfferAdminUpdateRequest(BaseModel):
    proposal_status: Optional[str] = Field(
        None,
        pattern="^(submitted|awaiting_seller_review|seller_interested|seller_not_interested|closed)$",
    )
    admin_notes: Optional[str] = None
