"""SQLAlchemy ORM models for Havlo backend."""
import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


# ── Enums ──────────────────────────────────────────────────────────────────────

import enum as python_enum


class UserRole(str, python_enum.Enum):
    buyer = "buyer"
    seller = "seller"
    agent = "agent"


class MessageSenderType(str, python_enum.Enum):
    user = "user"
    team = "team"


class PaymentStatus(str, python_enum.Enum):
    pending = "pending"
    completed = "completed"
    failed = "failed"


# ── Models ─────────────────────────────────────────────────────────────────────


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    supabase_uid: Mapped[str] = mapped_column(String(255), unique=True, nullable=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_country_code: Mapped[str] = mapped_column(String(10), nullable=False, default="+44")
    phone_number: Mapped[str] = mapped_column(String(30), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), nullable=False
    )
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onboarding_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    onboarding: Mapped[Optional["OnboardingData"]] = relationship(
        "OnboardingData", back_populates="user", uselist=False
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation", back_populates="user"
    )
    bookings: Mapped[list["SessionBooking"]] = relationship(
        "SessionBooking", back_populates="user"
    )
    payments: Mapped[list["Payment"]] = relationship("Payment", back_populates="user")
    property_requests: Mapped[list["PropertyMatchingRequest"]] = relationship(
        "PropertyMatchingRequest", back_populates="user"
    )
    elite_applications: Mapped[list["ElitePropertyApplication"]] = relationship(
        "ElitePropertyApplication", back_populates="user"
    )
    sell_faster_applications: Mapped[list["SellFasterApplication"]] = relationship(
        "SellFasterApplication", back_populates="user"
    )
    sale_audit_requests: Mapped[list["SaleAuditRequest"]] = relationship(
        "SaleAuditRequest", back_populates="user"
    )
    buyer_network_applications: Mapped[list["BuyerNetworkApplication"]] = relationship(
        "BuyerNetworkApplication", back_populates="user"
    )

    @property
    def full_phone(self) -> str:
        return f"{self.phone_country_code}{self.phone_number}"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class PasswordResetOtp(Base):
    __tablename__ = "password_reset_otps"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index("ix_password_reset_otps_email_created", "email", "created_at"),
    )


class OnboardingData(Base):
    __tablename__ = "onboarding_data"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), unique=True, nullable=False
    )
    services: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    countries: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    property_type: Mapped[str] = mapped_column(String(100), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(100), nullable=False)
    budget_amount: Mapped[Optional[str]] = mapped_column(String(50))
    budget_currency: Mapped[str] = mapped_column(String(10), default="GBP")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship("User", back_populates="onboarding")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    team_member_name: Mapped[str] = mapped_column(String(255), nullable=False)
    team_member_initials: Mapped[str] = mapped_column(String(10), nullable=False)
    team_member_color: Mapped[str] = mapped_column(String(20), default="#0052B4")
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    is_admin_conversation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    unread_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    user: Mapped["User"] = relationship("User", back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        "Message", back_populates="conversation", order_by="Message.created_at"
    )

    __table_args__ = (
        Index("ix_conversations_user_lastmsg", "user_id", "last_message_at"),
        Index(
            "uq_one_admin_convo_per_user",
            "user_id",
            unique=True,
            postgresql_where=(is_admin_conversation.is_(True)),
        ),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sender_type: Mapped[MessageSenderType] = mapped_column(
        Enum(MessageSenderType, name="message_sender_type"), nullable=False
    )
    sender_name: Mapped[str] = mapped_column(String(255), nullable=False)
    sender_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sms_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    sms_notification_sent: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Additive: edit/delete/attachment/read-receipt fields for the realtime layer.
    is_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    edited_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attachment_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    attachment_filename: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    attachment_mime: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    attachment_size: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    conversation: Mapped["Conversation"] = relationship(
        "Conversation", back_populates="messages"
    )

    __table_args__ = (
        Index("ix_messages_convo_created", "conversation_id", "created_at"),
        Index("ix_messages_isread_sender", "is_read", "sender_type"),
        Index("ix_messages_conversation_id_created", "conversation_id", "created_at"),
        Index("ix_messages_unread", "conversation_id", "is_read", "sender_type"),
    )


class SessionBooking(Base):
    __tablename__ = "session_bookings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_country_code: Mapped[str] = mapped_column(String(10), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(30), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    preferred_date: Mapped[str] = mapped_column(String(50), nullable=False)
    preferred_time: Mapped[str] = mapped_column(String(50), nullable=False)
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255))
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    # Buy Abroad deposits are paid through Flutterwave ("flutterwave", with
    # its tx_ref); the advisory session popup still uses SumUp (NULL here).
    payment_provider: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    provider_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status"), default=PaymentStatus.pending
    )
    calendly_url: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped[Optional["User"]] = relationship("User", back_populates="bookings")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    checkout_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status_payments"), default=PaymentStatus.pending
    )
    reference_type: Mapped[str] = mapped_column(String(50))  # e.g. "session_booking", "sell_faster"
    reference_id: Mapped[Optional[str]] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped[Optional["User"]] = relationship("User", back_populates="payments")


class PropertyMatchingRequest(Base):
    __tablename__ = "property_matching_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    property_type: Mapped[str] = mapped_column(String(100), nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    budget_amount: Mapped[Optional[str]] = mapped_column(String(50))
    budget_currency: Mapped[str] = mapped_column(String(10), default="GBP")
    bedrooms: Mapped[Optional[str]] = mapped_column(String(20))
    bathrooms: Mapped[Optional[str]] = mapped_column(String(20))
    additional_requirements: Mapped[Optional[str]] = mapped_column(Text)
    contact_preference: Mapped[str] = mapped_column(String(50), default="email")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship("User", back_populates="property_requests")


class ElitePropertyApplication(Base):
    __tablename__ = "elite_property_applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    property_address: Mapped[str] = mapped_column(Text, nullable=False)
    property_type: Mapped[str] = mapped_column(String(100), nullable=False)
    asking_price: Mapped[Optional[str]] = mapped_column(String(50))
    asking_price_currency: Mapped[str] = mapped_column(String(10), default="GBP")
    description: Mapped[Optional[str]] = mapped_column(Text)
    target_buyer_profile: Mapped[Optional[str]] = mapped_column(Text)
    additional_info: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship("User", back_populates="elite_applications")


class SellFasterApplication(Base):
    __tablename__ = "sell_faster_applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    plan_id: Mapped[str] = mapped_column(String(50), nullable=False)
    plan_name: Mapped[str] = mapped_column(String(100), nullable=False)
    property_address: Mapped[str] = mapped_column(Text, nullable=False)
    property_type: Mapped[str] = mapped_column(String(100), nullable=False)
    asking_price: Mapped[Optional[str]] = mapped_column(String(50))
    target_countries: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    contact_preference: Mapped[str] = mapped_column(String(50), default="you")
    agent_name: Mapped[Optional[str]] = mapped_column(String(255))
    agent_email: Mapped[Optional[str]] = mapped_column(String(255))
    agent_phone: Mapped[Optional[str]] = mapped_column(String(50))
    additional_info: Mapped[Optional[str]] = mapped_column(Text)
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255))
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status_sell_faster"), default=PaymentStatus.pending
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship("User", back_populates="sell_faster_applications")


class SaleAuditRequest(Base):
    __tablename__ = "sale_audit_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    listing_url: Mapped[Optional[str]] = mapped_column(Text)
    time_on_market: Mapped[Optional[str]] = mapped_column(String(100))
    number_of_viewings: Mapped[Optional[str]] = mapped_column(String(50))
    number_of_offers: Mapped[Optional[str]] = mapped_column(String(50))
    original_asking_price: Mapped[Optional[str]] = mapped_column(String(50))
    current_asking_price: Mapped[Optional[str]] = mapped_column(String(50))
    price_currency: Mapped[str] = mapped_column(String(10), default="GBP")
    estate_agent_name: Mapped[Optional[str]] = mapped_column(String(255))
    property_description: Mapped[Optional[str]] = mapped_column(Text)
    main_challenges: Mapped[Optional[str]] = mapped_column(Text)
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255))
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status_sale_audit"), default=PaymentStatus.pending
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship("User", back_populates="sale_audit_requests")


class BuyerNetworkApplication(Base):
    __tablename__ = "buyer_network_applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    package_id: Mapped[str] = mapped_column(String(50), nullable=False)
    package_name: Mapped[str] = mapped_column(String(100), nullable=False)
    company_name: Mapped[Optional[str]] = mapped_column(String(255))
    number_of_properties: Mapped[Optional[str]] = mapped_column(String(50))
    property_types: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    target_markets: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    contact_preference: Mapped[str] = mapped_column(String(50), default="email")
    additional_info: Mapped[Optional[str]] = mapped_column(Text)
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255))
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status"), default=PaymentStatus.pending
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped["User"] = relationship("User", back_populates="buyer_network_applications")


class StaleListingAssessment(Base):
    __tablename__ = "stale_listing_assessments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_country_code: Mapped[str] = mapped_column(String(10), default="+44")
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    package: Mapped[str] = mapped_column(String(50), nullable=False)
    property_address: Mapped[Optional[str]] = mapped_column(String(500))
    listing_url: Mapped[Optional[str]] = mapped_column(Text)
    questions_data: Mapped[Optional[str]] = mapped_column(Text)
    ai_report_json: Mapped[Optional[str]] = mapped_column(Text)
    ai_report_generated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    agent_notes: Mapped[Optional[str]] = mapped_column(Text)
    agent_edited_report_json: Mapped[Optional[str]] = mapped_column(Text)
    report_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="pending"
    )
    payment_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="pending"
    )
    listing_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    listing_snapshot_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255))
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    reference: Mapped[str] = mapped_column(
        String(20), nullable=False, unique=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class StaleListingProspect(Base):
    """Automatically discovered stale listing for the letter-to-unlock workflow."""

    __tablename__ = "stale_listing_prospects"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    property_code: Mapped[str] = mapped_column(String(4), nullable=False, index=True)
    qr_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    # Every token ever issued for this prospect, current one included. Each
    # is printed on a letter that may already be in the post, and letters
    # get regenerated long after that (admin-email loop, re-downloads after
    # a deploy wipes the files), so none may ever stop working.
    qr_token_hashes: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, default=list, server_default="{}"
    )
    # Recent recorded sales near the property from HM Land Registry (see
    # app/services/land_registry.py), as a JSON list of {address,
    # property_type, price, date}. NULL = not looked up yet; "[]" = looked up,
    # none found. Refreshed when older than SOLD_COMPARABLES_MAX_AGE_DAYS.
    sold_comparables_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sold_comparables_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    property_address: Mapped[str] = mapped_column(String(500), nullable=False)
    # Rightmove's displayAddress never includes the full postcode (only the
    # outcode, if that) — this is combined from the address object's
    # separate outcode/incode fields at scrape time (see _combine_postcode
    # in listing_scraper.py). Nullable: every prospect discovered before
    # this column existed has none, and a small number of listings withhold
    # incode entirely so even a fresh scrape may only yield an outcode.
    postcode: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    # Market this prospect belongs to: "UK" (Rightmove) or "US" (Zillow). The
    # rightmove_url / rightmove_id columns keep their legacy names but hold the
    # source listing's URL / ID for either market (Zillow: the zpid).
    country: Mapped[str] = mapped_column(String(2), nullable=False, default="UK", server_default="UK")
    rightmove_url: Mapped[str] = mapped_column(Text, nullable=False)
    rightmove_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    asking_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    listing_duration_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    listed_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    property_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    bedrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bathrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    listing_snapshot_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    report_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    preview_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    letter_pdf_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    discovery_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    source_status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    skipped_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    discovered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    letter_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(50), nullable=False, default="identified")
    payment_status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    unlocked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Captured on the "Your Details" step of the QR-code landing-page wizard
    # (see StaleListingProspect.tsx). Optional/nullable because every prospect
    # created before this flow shipped has none of this.
    contact_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    contact_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    # First time this prospect's code/token was actually looked up by a
    # customer (see _get_prospect_by_access in stale_listings.py) — set once,
    # idempotently, same pattern as property_confirmed_at. This is the
    # earliest real signal of customer intent, ahead of confirming the
    # property or submitting contact details; without it there was no way
    # to tell "someone entered this code and just looked" apart from a
    # prospect nobody has ever touched.
    code_looked_up_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    property_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_method: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    # The agency promo code it was unlocked with (app/services/agency_promo.py).
    promo_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    bank_transfer_reference: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    # Anchor timestamp for the pre-purchase / cart-abandonment email drip:
    # set once, the first time the "Your Details" step is submitted. Never
    # reset by later edits — it marks the moment they became abandon-able.
    contact_details_submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when the prospect clicks "unsubscribe" on a drip email. Checked
    # before every send; permanently stops the sequence once set.
    unsubscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when the prospect clicks "unsubscribe" on an abandonment SMS —
    # deliberately its OWN flag, separate from unsubscribed_at (email):
    # opting out of one channel must not silently opt someone out of the
    # other. Checked before every SMS send; each stage's send is recorded
    # in stale_prospect_abandonment_sms (own table, same (prospect_id,
    # stage) idempotency pattern as stale_prospect_abandonment_emails).
    sms_unsubscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when we stop texting a number ourselves because it can't receive
    # texts (invalid, landline, made up, or Twilio reports permanent
    # failures) - kept apart from sms_unsubscribed_at, which is the
    # person's own choice. See stale_prospect_abandonment's SMS cycle.
    sms_stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sms_stopped_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    # City this prospect's location filter belongs to (matches candidate.city
    # from discovery, or the ops console's manual-create form). Populated
    # going forward; existing rows are backfilled from listing_snapshot_json
    # in the migration that added this column. Denormalised out of the JSON
    # snapshot purely so the ops console can filter/index on it directly.
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    # Presence (not a bool) so "when" is free: ops console lets an admin mark
    # a prospect as dealt with. Purely a status flag for now — doesn't affect
    # discovery, duplicate-detection, or Sheets export.
    treated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Same override pattern as StaleListingAssessment.agent_edited_report_json
    # — an admin's edit in the ops console takes precedence over report_json
    # (the AI-generated version) without destroying the original, and the
    # letter PDF is regenerated from whichever of the two is current.
    agent_edited_report_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # True for a prospect created by an admin typing in a Rightmove URL +
    # address by hand (the ops console's manual-create flow — for listings
    # that meet every automated criterion except having a scrapeable
    # postal-quality address) rather than found by automated discovery.
    is_manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Anchor timestamp for the printed date on the letter PDF itself — set
    # once, the first time an admin actually downloads the letter from the
    # prospects console (download_console_letter_pdf), and never reset
    # after. Deliberately not "whenever the PDF is (re)generated": the file
    # is regenerated on demand (Railway's filesystem is ephemeral — see
    # that endpoint's docstring), and a fresh QR token is minted whenever
    # that happens, so re-stamping "today" on every re-download would
    # silently invalidate a QR code already printed and mailed out.
    letter_first_downloaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Which test version of the letter (1-5, see
    # stale_prospect_service.LETTER_VERSIONS) this property is sent; NULL =
    # the standard letter. Results are compared by version through the code.
    letter_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # An agency's copy only: the agent report's figures
    # (app/services/agent_report.py), rebuilt when older than a week.
    agent_intel_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent_intel_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # The estate agent marketing the listing, from the Rightmove listing
    # page ("customer" block): branch, the company behind it (the legal
    # name agent letters are grouped and addressed by) and the brand shown
    # on Rightmove. agent_checked_at is set once the listing page has been
    # read for this, found or not, so the backfill doesn't retry forever.
    agent_branch_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    agent_company_name: Mapped[Optional[str]] = mapped_column(String(300), nullable=True, index=True)
    agent_brand: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    agent_branch_name: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    agent_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent_phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    agent_logo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent_profile_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # "owner" for a prospect found by discovery (the homeowner's letter and
    # funnel). "agent" for an agency's own copy of an owner prospect, made
    # when the agency opens that property from its /check/agent portfolio:
    # same listing and report, but its own details, checkout and unlock, so
    # an agent's purchase never unlocks the owner's report or vice versa.
    # Agent copies have a non-numeric property_code ("A" + 3 characters)
    # that the 4-digit code lookup never matches; they're opened by token.
    audience: Mapped[str] = mapped_column(String(10), nullable=False, default="owner", server_default="owner")
    agent_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    parent_prospect_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    # Set when the prospect came in through an ads landing page
    # (app/services/ads_funnel.py): "meta_seller" / "google_seller" for a
    # homeowner's own prospect, "meta_agent" / "google_agent" for an agency's
    # copy, "meta_agent_listing" / "google_agent_listing" for a listing first
    # (and "review_..." the same way for the analyst-review pages, /review/...)
    # added by an agent. Those leads get the ads
    # email flows (app/services/ads_nurture.py) instead of the letter
    # funnel's abandonment emails.
    lead_source: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    # The full-report price locked in for this lead (GBP). The price rose
    # from £49 to £99 in Nov 2026 and every lead already in the funnel keeps
    # £49 (migration 20261104_0038 wrote it here). NULL = today's price,
    # stale_prospect_service.UNLOCK_PRICE. Read it via unlock_price_for().
    unlock_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # When they were first sent the £29 year-end offer (year_end_offer.py).
    year_end_offer_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Where they came from (app/services/attribution.py): the UTM tags of the
    # visit that submitted the property (lead) and of the visit that started
    # the checkout (purchase), each {"first": {...}, "last": {...}} touch.
    lead_utm_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    purchase_utm_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # First time the Payment step was shown; anchors the ads flows'
    # checkout-recovery emails.
    checkout_visited_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # The analyst-review funnel (/review/...) sells an analyst-reviewed report: on
    # payment the report is held until analyst_review_due_at (48 hours on),
    # or earlier when released from the console. report_released_at is set
    # when it goes out, with the "your report is ready" email. Both stay
    # NULL for every other funnel, whose reports unlock on payment.
    # See app/services/analyst_review.py.
    analyst_review_due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    report_released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # When that email was delivered; the release loop retries until it is.
    report_ready_emailed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # When their Trustpilot review invitation was requested (promo-code
    # customers only, app/services/trustpilot_invites.py).
    trustpilot_invited_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Marked as a test in the console (e.g. the ads agency's own test runs):
    # left out of the Follow Up figures and treated as a test order everywhere
    # (attribution.is_test_order).
    test_lead_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Meta tracking (app/services/meta_capi.py): the visitor's cookie consent
    # and click IDs (fbp, fbc, IP, user agent), kept for the Purchase the
    # server sends once SumUp confirms; and when that Purchase went.
    meta_tracking_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    meta_purchase_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # The analyst-review funnel's details form asks "Send me occasional tips on
    # selling faster". False: no marketing emails or texts (the ads nurture,
    # abandonment SMS, post-purchase drip after its first email). NULL where
    # the form didn't ask, which keeps those funnels' existing behaviour.
    marketing_opt_in: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # "Property sold, STC or withdrawn", from the link in the ads emails.
    # A homeowner's emails stop; an agency stops hearing about this property.
    property_closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # How many similar homes are for sale around the property (Rightmove's
    # search), for the ads Confirm Property summary: {"status": "ready",
    # "count", "basis", "area"}, {"status": "unavailable"}, or {"status":
    # "pending"} while the search runs. See ads_funnel.refresh_competition.
    competition_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # When an ads lead's listing was added to the "Ads Funnel Listings" sheet
    # tab (for follow-up letters), so it's only added once.
    ads_sheet_logged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    competition_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_stale_listing_prospects_rightmove_url", "rightmove_url"),
    )


class StaleProspectAbandonmentEmail(Base):
    """Records one sent step of the pre-purchase / cart-abandonment email
    drip (see app/services/stale_prospect_abandonment.py) for a
    StaleListingProspect. One row per (prospect, stage) — the unique
    constraint is what makes the send loop idempotent even when several
    uvicorn workers poll for due sends at once."""

    __tablename__ = "stale_prospect_abandonment_emails"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 1-12, matching the twelve stages (30 min through 60 days).
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ux_stale_prospect_abandonment_emails_prospect_stage",
            "prospect_id",
            "stage",
            unique=True,
        ),
    )


class StaleProspectAbandonmentSms(Base):
    """Records one sent step of the pre-purchase / cart-abandonment SMS
    ladder (see app/services/stale_prospect_abandonment.py) for a
    StaleListingProspect. Same one-row-per-(prospect, stage) idempotency
    shape as StaleProspectAbandonmentEmail, kept as its own table since the
    two drips have independent, non-overlapping stage numbers (this one
    uses the day number itself as the stage -- 0, 4, 8, ... 120 -- rather
    than a sequential 1-12 counter, since the cadence is simpler and the
    day number is self-documenting)."""

    __tablename__ = "stale_prospect_abandonment_sms"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The day number itself (0, 4, 8, ... 120; twilio_service.next_abandonment_sms).
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ux_stale_prospect_abandonment_sms_prospect_stage",
            "prospect_id",
            "stage",
            unique=True,
        ),
    )


class StaleProspectPostPurchaseEmail(Base):
    """Records one sent step of the post-purchase nurture/upsell drip (see
    app/services/stale_prospect_post_purchase.py) for a StaleListingProspect
    — the "phase two" sequence, counted from unlocked_at rather than
    contact_details_submitted_at. Same one-row-per-(prospect, stage)
    idempotency shape as StaleProspectAbandonmentEmail; kept as a separate
    table (rather than a shared one with a sequence-name column) because the
    two drips have independent, non-overlapping stage numbers and it keeps
    each query simple."""

    __tablename__ = "stale_prospect_post_purchase_emails"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 1-12, matching the twelve stages (immediately after purchase through
    # day 56).
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ux_stale_prospect_post_purchase_emails_prospect_stage",
            "prospect_id",
            "stage",
            unique=True,
        ),
    )


class AdsUrlReminderLead(Base):
    """Someone on an ads landing page without their listing link to hand
    who asked to be reminded (app/services/ads_funnel.py). The reminder
    emails link back with a token whose hash is kept here; they stop once
    a link is submitted (url_submitted_at) or they unsubscribe."""
    __tablename__ = "ads_url_reminder_leads"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    audience: Mapped[str] = mapped_column(String(10), nullable=False)  # "owner" or "agent"
    # Which ads they came from ("meta" or "google"): the reminder emails link
    # back to that channel's landing page.
    channel: Mapped[str] = mapped_column(String(10), nullable=False, default="meta", server_default="meta")
    first_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    prospect_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="SET NULL"), nullable=True
    )
    url_submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    unsubscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdsUrlReminderEmail(Base):
    """One sent reminder email; (lead_id, stage) is unique so the send loop
    never sends a stage twice."""
    __tablename__ = "ads_url_reminder_emails"
    __table_args__ = (UniqueConstraint("lead_id", "stage", name="uq_ads_url_reminder_emails_lead_stage"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ads_url_reminder_leads.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdsNurtureEmail(Base):
    """One sent email of an ads lead's pre-purchase flows
    (app/services/ads_nurture.py). flow is "main", "checkout" or "closed";
    (prospect_id, flow, stage) is unique so nothing is sent twice."""
    __tablename__ = "ads_nurture_emails"
    __table_args__ = (
        UniqueConstraint("prospect_id", "flow", "stage", name="uq_ads_nurture_emails_prospect_flow_stage"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    flow: Mapped[str] = mapped_column(String(20), nullable=False)
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class YearEndSend(Base):
    """One email or text of the £29 year-end flow (app/services/
    year_end_flow.py). contact_hash is the sha256 of the email address or
    phone number, so a person with two properties gets each message once."""
    __tablename__ = "year_end_sends"
    __table_args__ = (
        UniqueConstraint("channel", "stage", "contact_hash", name="uq_year_end_sends_channel_stage_contact"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    contact_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgencyPromoCode(Base):
    """A promo code made for an estate agency in the console (Dec 2026): it
    unlocks full reports free, up to max_uses of them (app/services/
    agency_promo.py). The code is stored upper case."""
    __tablename__ = "agency_promo_codes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    agency_name: Mapped[str] = mapped_column(String(255), nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class StaleListingDiscoveryRun(Base):
    """Admin-triggered Rightmove discovery run for stale listing prospects."""

    __tablename__ = "stale_listing_discovery_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued", index=True)
    country: Mapped[str] = mapped_column(String(2), nullable=False, default="UK", server_default="UK")
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    location_names: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    min_price: Mapped[int] = mapped_column(Integer, nullable=False, default=300001)
    min_days_on_market: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    max_candidates: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    max_pages_per_location: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    candidates_seen: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    eligible_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_prospects_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Bulk letter-PDF ZIP for this run: either the CSV bulk-upload's own
    # created prospects (auto-built once the upload finishes) or an ad-hoc
    # admin-picked selection from the console's "Generate Folder" letters tab
    # (which creates a run row purely to reuse this same tracking/storage,
    # same convention as location_names=["csv_upload"] for bulk uploads).
    # Stored as bytea rather than a file on disk -- Railway's filesystem is
    # ephemeral and per-worker, so a temp file wouldn't reliably be there for
    # whichever of the 4 uvicorn workers handles the download request.
    letters_zip_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    letters_zip_data: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    letters_zip_filename: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    letters_zip_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    letters_zip_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    letters_zip_done: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    letters_zip_generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Same set of letters, merged into one continuous PDF instead of zipped
    # separately -- built alongside the zip in the same pass, so a print
    # shop can run one file through a duplex printer rather than 400
    # separate ones. Reuses letters_zip_status/_total/_done/_generated_at/
    # _error as the shared progress/terminal-state fields for both
    # artifacts -- they're always built together, so a second parallel set
    # of status columns would just be two copies of the same state.
    # letters_pdf_data is UNUSED -- confirmed live that a merged PDF for a
    # few hundred photo-carrying letters is large enough (tens of MB) to
    # hit Supabase's own server-side statement_timeout on the UPDATE that
    # would write it here, independent of any client-side setting. The
    # file is written to disk instead (merged_letters_pdf_path(run_id) in
    # stale_listing_discovery.py); this column is kept rather than
    # migrated away since dropping a column is its own risk for zero
    # benefit over just never writing to it.
    letters_pdf_data: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    letters_pdf_filename: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CustomOfferSubmission(Base):
    __tablename__ = "custom_offer_submissions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    reference: Mapped[str] = mapped_column(
        String(20), nullable=False, unique=True, index=True
    )
    listing_url: Mapped[str] = mapped_column(Text, nullable=False)
    listing_platform: Mapped[str] = mapped_column(String(50), nullable=False, default="generic")
    property_snapshot_json: Mapped[Optional[str]] = mapped_column(Text)
    property_override_json: Mapped[Optional[str]] = mapped_column(Text)
    form_answers_json: Mapped[Optional[str]] = mapped_column(Text)
    plan_id: Mapped[str] = mapped_column(String(50), nullable=False)
    plan_name: Mapped[str] = mapped_column(String(100), nullable=False)
    buyer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    buyer_email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    buyer_phone: Mapped[str] = mapped_column(String(50), nullable=False)
    payment_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="pending"
    )
    proposal_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="submitted"
    )
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255))
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    admin_notes: Mapped[Optional[str]] = mapped_column(Text)
    sheets_recorded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    buyer_confirmation_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    admin_notification_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class UKContactFormSubmission(Base):
    """Persists every public contact form submission for the buyabroad/uk pages.

    source values:
      'buyabroad-uk'          → /buyabroad/uk      → "Eligibility Check" tab
      'buyabroad-uk-agents'   → /buyabroad/uk/agents → "Agent / Partner Application" tab
      'buyabroad-uk-listings' → /buyabroad/listings → "Free Consultation" tab
    """
    __tablename__ = "uk_contact_form_submissions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    first_name: Mapped[str] = mapped_column(String(120), nullable=False)
    last_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phone_country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="")
    phone_number: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    country_of_residence: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sheets_recorded_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index("ix_uk_contact_source_created", "source", "created_at"),
    )


class UKClientApplication(Base):
    """Persists every /buyabroad/uk/apply submission.

    Maps to the "UK Property Purchase Application" Google Sheet tab.
    """
    __tablename__ = "uk_client_applications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    date_of_birth: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    mobile: Mapped[str] = mapped_column(String(40), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    occupation: Mapped[str] = mapped_column(String(160), nullable=False)
    uk_area: Mapped[str] = mapped_column(String(200), nullable=False)
    property_type: Mapped[str] = mapped_column(String(60), nullable=False)
    bedrooms: Mapped[str] = mapped_column(String(40), nullable=False)
    budget: Mapped[str] = mapped_column(String(80), nullable=False)
    sheets_recorded_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RightmoveListing(Base):
    __tablename__ = "rightmove_listings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rightmove_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    price_gbp: Mapped[int] = mapped_column(Integer, nullable=False)
    price_native: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    price_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="GBP")
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    country: Mapped[str] = mapped_column(String(20), nullable=False, default="uk", index=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="rightmove")
    bedrooms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bathrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    property_type: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    images_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class BuyAbroadFavourite(Base):
    """A home a signed-in visitor saved on the Buy Abroad marketplace, so
    their favourites follow the account to any browser or device.
    listing_id is the listing's rightmove_id (the id the marketplace uses for
    every source). There's no foreign key to rightmove_listings: a saved home
    that drops off the portals stays on the favourites page as unavailable
    rather than silently disappearing."""
    __tablename__ = "buy_abroad_favourites"
    __table_args__ = (
        UniqueConstraint("user_id", "listing_id", name="uq_buy_abroad_favourites_user_listing"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    listing_id: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProductAccessToken(Base):
    __tablename__ = "product_access_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    product_scope: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index("ix_product_access_scope_email_created", "product_scope", "email", "created_at"),
    )


class LandRegistrySale(Base):
    """A standard residential sale from HM Land Registry's Price Paid Data
    (England and Wales), loaded from their yearly bulk files by
    app/services/price_paid_data.py. Only what the comparable-sales lookup
    needs, and only the last few years (see LOOKBACK_MONTHS there).

    Contains HM Land Registry data (c) Crown copyright and database right,
    licensed under the Open Government Licence v3.0."""
    __tablename__ = "land_registry_sales"
    __table_args__ = (Index("ix_land_registry_sales_postcode_date", "postcode", "sale_date"),)

    transaction_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    postcode: Mapped[str] = mapped_column(String(8), nullable=False)
    # D detached, S semi-detached, T terraced, F flat/maisonette, O other
    property_type: Mapped[str] = mapped_column(String(1), nullable=False)
    paon: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    saon: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    street: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class StaleAgentAccount(Base):
    """An estate agency company in the agent campaign: one letter per company
    listing its stale properties, a code for /check/agent, and the branch
    the letter is posted to (the one holding most of those listings, since
    Rightmove only gives branch addresses). Built from owner prospects'
    agent_company_name by app/services/agent_campaign.py."""
    __tablename__ = "stale_agent_accounts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Normalised legal name ("GRANT J BATES PROPERTY LTD"); company_names
    # holds every spelling seen on prospects (JSON list), for matching them.
    company_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    company_name: Mapped[str] = mapped_column(String(300), nullable=False)
    company_names_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    brand: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    agent_code: Mapped[str] = mapped_column(String(8), nullable=False, unique=True)
    qr_token_hashes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False, default=list)
    letter_branch_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    letter_branch_name: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    letter_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    letter_phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    logo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    listing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    letter_first_downloaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    code_looked_up_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_viewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Test version of the agency letter (1-5, see
    # agent_campaign.AGENT_LETTER_VERSIONS); NULL = the standard letter.
    letter_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Collected once, the first time anyone at the agency submits the details
    # form on one of its properties; every later property the agency opens is
    # pre-filled from here, and the agency follow-ups (agent_followups.py)
    # go to these, once per agency rather than per property.
    contact_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    contact_details_submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    unsubscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sms_unsubscribed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # The per-property price this agency was offered: £49 for agencies
    # already written to before the rise to £99 (Nov 2026), NULL = today's
    # price. Its follow-ups quote it and the copies it opens inherit it
    # (agent_campaign.open_agent_copy).
    unlock_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class StaleAgentFollowup(Base):
    """One agency follow-up sent (or deliberately skipped), so each
    (agency, channel, stage) goes out at most once."""
    __tablename__ = "stale_agent_followups"
    __table_args__ = (UniqueConstraint("account_id", "channel", "stage", name="uq_stale_agent_followup_stage"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(10), nullable=False)  # "email" | "sms"
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StaleListingMonitor(Base):
    """The 90-day monitoring dashboard that comes with a purchased report
    (app/services/listing_monitor.py): the listing is re-checked daily and
    the homes around it weekly, and each change becomes a
    StaleListingMonitorEvent. One per purchased prospect; after ends_at it's
    frozen (still viewable, no more checks). JSON columns are Text, like the
    prospect's."""
    __tablename__ = "stale_listing_monitors"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    # Links that open the dashboard (the texted one and any later ones), and
    # read-only links the customer shares with their agent or vendor.
    token_hashes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False, default=list, server_default="{}")
    share_token_hashes: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False, default=list, server_default="{}")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # on_market | under_offer | sold_stc | removed
    listing_status: Mapped[str] = mapped_column(String(20), nullable=False, default="on_market", server_default="on_market")
    baseline_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # the listing on day 0
    latest_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # at the last successful check
    nearby_baseline_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nearby_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    seen_sale_ids: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False, default=list, server_default="{}")
    rightmove_location_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    checklist_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # {item key: {"done", "at"}}
    next_listing_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_listing_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_nearby_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sold_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    check_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # The one text with the dashboard link: sent | opted_out | no_phone |
    # not_texted (bought before the dashboard existed). NULL = not yet.
    sms_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    sms_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_viewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StaleListingMonitorEvent(Base):
    """One change on a monitoring dashboard: to the listing itself (scope
    "listing"), around it ("nearby"), or ticked off by the customer
    ("customer"). `data_json` holds the details for display."""
    __tablename__ = "stale_listing_monitor_events"
    __table_args__ = (Index("ix_stale_listing_monitor_events_monitor_at", "monitor_id", "detected_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    monitor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_monitors.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(String(10), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    data_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class StaleProspectAddonOrder(Base):
    """An order for the optional services offered after a 20-factor report
    (Listing Rewrite, Relaunch Strategy; 30-Day Monitoring is included free).
    One SumUp payment covers the whole basket, and the team is emailed per paid
    order — see app/services/stale_prospect_addons.py. A prospect can place
    more than one order over time, so this is not unique per prospect."""
    __tablename__ = "stale_prospect_addon_orders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    items_json: Mapped[str] = mapped_column(Text, nullable=False)  # [{"key","name","price"}]
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="GBP", server_default="GBP")
    # pending | completed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    payment_method: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)  # card | promo
    sumup_checkout_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sumup_checkout_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reference: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    team_emailed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # The UTM tags of the visit that placed the order (app/services/attribution.py).
    utm_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # When its AddOnPurchase went to Meta (app/services/meta_capi.py).
    meta_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AssessmentRecord(Base):
    """The in-house dataset: one anonymous row per assessment, pulled from its
    report, the listing it was written from, what the person did in the
    funnel, and what happened to the listing afterwards (the 30-day watch).
    No names, emails, phone numbers or full address: the area is the postcode
    district. Filled and kept up to date by app/services/assessment_dataset.py
    (a background sync), and read by the console's Dataset tab.

    Typed columns are the ones the stats filter and group on; `flags`,
    `metrics`, `factors` and `changes` (JSON text) hold everything else, so a
    new statistic needs no schema change."""
    __tablename__ = "assessment_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prospect_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stale_listing_prospects.id", ondelete="CASCADE"), nullable=False, unique=True,
        index=True,
    )
    # A stable, non-reversible id for the listing (several assessments can be of
    # one listing: a homeowner's and an agency's copy).
    listing_key: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    is_copy: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    assessed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    report_format: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # v2 | v1 | none
    report_model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    channel: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)  # letter | meta | google ...
    audience: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    postcode_district: Mapped[Optional[str]] = mapped_column(String(8), nullable=True, index=True)
    property_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    bedrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bathrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    asking_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    price_band: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    days_on_market: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reduced: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    agency: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    agency_branch_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    overall_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # The funnel: how far the person got.
    looked_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    gave_details: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    reached_checkout: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    addon_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # What happened to the listing (30-day watch, paid reports only for now).
    outcome: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)  # on_market | under_offer | sold_stc | removed
    outcome_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    flags_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # {flag: true/false}
    metrics_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # {metric: number}
    factors_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # {factor key: {verdict, severity}}
    details_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # missing details, photo review lists
    changes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # {listing change kind: count} after the report
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class MarketListing(Base):
    """Every Rightmove listing the platform sees in a search (the discovery
    and inventory scans, the 30-day watch's nearby checks, the agent report's
    local searches, the Zoopla-to-Rightmove matching), with its estate agent
    and what happened to it: first listed, price cuts, and when it was first
    seen under offer or sold STC. From these, app/services/listing_records.py
    works out each agent branch's track record (how many of its listings
    agree a sale, and how fast) for the agent referral service. No owner
    details: Rightmove search results have none."""
    __tablename__ = "market_listings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rightmove_id: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    branch_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    agency: Mapped[Optional[str]] = mapped_column(String(200), nullable=True, index=True)
    branch_name: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    outcode: Mapped[Optional[str]] = mapped_column(String(8), nullable=True, index=True)  # "DY10"
    area: Mapped[Optional[str]] = mapped_column(String(4), nullable=True, index=True)  # "DY"
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    property_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    bedrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bathrooms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tenure: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    size_sqft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    auction: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    new_home: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Rightmove's own first-listed date (firstVisibleDate).
    first_listed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    first_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    lowest_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    price_qualifier: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    reductions: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    photos: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    floorplans: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    virtual_tours: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    premium: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # on_market | under_offer | sold_stc, as last seen.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="on_market", index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(),
                                                   index=True)
    last_on_market_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Last seen for sale in a search that also shows agreed sales, so would
    # have seen it agreed (the track record judges from these only).
    tracked_on_market_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    under_offer_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sold_stc_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # First seen under offer or sold STC, whichever came first.
    agreed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    # Back on the market after being under offer / sold STC.
    fell_through: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    times_seen: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # The completed sale, matched from HM Land Registry later.
    completed_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completed_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
