"""Application configuration loaded from environment variables."""
import re
from functools import lru_cache
from urllib.parse import quote_plus
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_SUPABASE_URL_RE = re.compile(
    r"^postgres(?:ql)?(?:\+\w+)?://"
    r"(?P<user>[^:@/]+)"
    r":"
    r"(?P<password>.+)"
    r"@"
    r"(?P<host>[^:/@]+\.supabase\.(?:co|com))"
    r"(?::(?P<port>\d+))?"
    r"/(?P<db>[^?]+)"
    r"(?:\?.*)?$"
)


def _extract_supabase_password_from_url(url: str) -> str | None:
    """Extract the password from a possibly malformed Supabase DATABASE_URL.

    Standard URL parsers split on the first '@' or '#', which breaks when the
    password contains those characters (very common with Supabase passwords).
    We use a greedy regex anchored on the supabase host suffix so the
    password match captures everything between the user and the real host.
    """
    if not url:
        return None
    m = _SUPABASE_URL_RE.match(url.strip())
    if not m:
        return None
    return m.group("password")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── App ──────────────────────────────────────────────────────────────
    APP_ENV: str = "development"
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    ALLOWED_ORIGINS: str = "http://localhost:5173"

    # ── Supabase ─────────────────────────────────────────────────────────
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    # ── PostgreSQL ───────────────────────────────────────────────────────
    SUPABASE_DB_HOST: str = "aws-0-eu-west-1.pooler.supabase.com"
    SUPABASE_DB_PORT: int = 5432
    SUPABASE_DB_USER: str = "postgres.noeghrlsmecadfuukjma"
    SUPABASE_DB_PASSWORD: str = ""
    SUPABASE_DB_NAME: str = "postgres"

    SUPABASE_DATABASE_URL: str = ""
    DATABASE_URL: str = ""

    _resolved_db_url: str = ""

    # ── Google Sheets ────────────────────────────────────────────────────
    GOOGLE_SERVICE_ACCOUNT_JSON: str = ""
    GOOGLE_SPREADSHEET_ID: str = ""

    # ── Twilio ───────────────────────────────────────────────────────────
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_PHONE_NUMBER: str = ""

    # Resend (transactional email)
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = ""
    EMAIL_FROM_NAME: str = "Havlo"
    EMAIL_REPLY_TO: str = ""
    SUPPORT_EMAIL: str = "hello@heyhavlo.com"
    EMAIL_SOCIAL_FACEBOOK_URL: str = "https://www.facebook.com/profile.php?id=61586495581183"
    EMAIL_SOCIAL_INSTAGRAM_URL: str = "https://www.instagram.com/heyhavlo/"
    EMAIL_SOCIAL_X_URL: str = "https://x.com/heyhavlo?s=21"
    EMAIL_SUPPORT_PHONE_DISPLAY: str = "+44 292 1819 1819"
    EMAIL_SUPPORT_PHONE_LINK: str = "+4429218191819"
    EMAIL_HERO_IMAGE_URL: str = ""
    # Where to send "new sheet entry" notifications.
    ADMIN_NOTIFY_EMAIL: str = "myhavloservices@gmail.com"

    # ── SumUp ────────────────────────────────────────────────────────────
    SUMUP_API_KEY: str = ""
    SUMUP_MERCHANT_CODE: str = ""

    # ── Flutterwave (Buy Abroad consultation deposit) ────────────────────
    # The secret key (FLWSECK-...) from the Flutterwave dashboard, and the
    # webhook "secret hash" set there (Settings > Webhooks).
    FLUTTERWAVE_SECRET_KEY: str = ""
    FLUTTERWAVE_WEBHOOK_HASH: str = ""

    # ── Bank transfer (manual reconciliation) ───────────────────────────
    # Same account already shown to Buy Abroad UK applicants as a bank
    # transfer option (see BuyAbroadUkApply.tsx) — reused here as the
    # stale-listing prospect flow's manual bank transfer payment method.
    BANK_TRANSFER_ACCOUNT_NAME: str = "OHENTPAY - HAVLO LTD"
    BANK_TRANSFER_ACCOUNT_NUMBER: str = "4568961712"
    BANK_TRANSFER_BANK_NAME: str = "Fidelity Bank"

    # ── Promo codes ──────────────────────────────────────────────────────
    LISTING_RECOVERY_PROMO_CODE: str = ""
    # Free-unlock code for the automated stale-prospect report (the QR-code /
    # property-code flow). Defaults to AUDIT001 so it works without extra
    # env setup; override or blank it out in Railway to rotate or disable it.
    STALE_PROSPECT_PROMO_CODE: str = "AUDIT001"
    # Orders from these addresses are tests, never sales: comma-separated
    # emails, or "@domain" for a whole domain (app/services/attribution.py).
    # The site never tells Meta or Tag Manager about a test order.
    TEST_ORDER_EMAILS: str = "@heyhavlo.com"
    # Trustpilot's Automatic Feedback Service address (Trustpilot Business >
    # Get reviews > Invitation methods > Automatic Feedback Service), e.g.
    # heyhavlo.com+abc123@invite.trustpilot.com. Everyone who checks out with
    # the promo code gets a review invitation from Trustpilot
    # (app/services/trustpilot_invites.py). Blank: no invitations.
    TRUSTPILOT_AFS_EMAIL: str = ""
    # Meta Conversions API (app/services/meta_capi.py): the /assess/seller
    # funnel's events sent from the server too. The pixel is the one in
    # havlo_frontend/index.html. The access token comes from Events Manager >
    # Settings > Conversions API; blank sends nothing. While
    # META_TEST_EVENT_CODE is set, every event goes to Test events instead of
    # the live data (for testing; clear it afterwards).
    META_PIXEL_ID: str = "2204792573402043"
    META_CAPI_ACCESS_TOKEN: str = ""
    META_TEST_EVENT_CODE: str = ""
    META_GRAPH_VERSION: str = "v23.0"
    # Code asked for before a prospect can be deleted from the prospects
    # console (e.g. clearing test lookups out of the Follow Up list).
    STALE_PROSPECT_DELETE_CODE: str = "8989"

    # PropertyData API (propertydata.co.uk, licensed listings data from
    # Rightmove, Zoopla and OnTheMarket): the homes for sale around a property
    # when the live Rightmove search comes back empty (app/services/property_data.py).
    # Blank: not used.
    PROPERTYDATA_API_KEY: str = ""

    # ── Groq LLM ─────────────────────────────────────────────────────────
    GROQ_API_KEY: str = ""

    # ── Calendly ─────────────────────────────────────────────────────────
    CALENDLY_LINK: str = ""

    # ── Admin (used for X-Admin-Secret on messaging admin endpoints) ─────
    ADMIN_SECRET: str = ""

    # ── Session fee ──────────────────────────────────────────────────────
    # Both live in app/routers/bookings.py, not the environment: the
    # advisory session fee (SESSION_FEE_*, GBP, SumUp only takes the
    # merchant account's currency) and the Buy Abroad consultation deposit
    # (BUY_ABROAD_FEE_*, US$99.99 through Flutterwave).

    # ── Frontend ─────────────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:5173"

    @model_validator(mode="after")
    def resolve_database_url(self) -> "Settings":
        """Build the asyncpg URL, properly encoding credentials.

        Priority:
        - In development (APP_ENV != production): prefer the existing
          DATABASE_URL (e.g. Replit local DB) if it points to a local host.
        - A DATABASE_URL that isn't a Supabase URL is used as-is.
        - Otherwise: build the Supabase URL.
        """
        import os
        is_local_db = (
            self.DATABASE_URL
            and ("helium" in self.DATABASE_URL or "localhost" in self.DATABASE_URL)
            and os.environ.get("PGHOST") in ("helium", "localhost", "127.0.0.1")
        )

        if is_local_db and self.APP_ENV != "production":
            return self

        # An explicit non-Supabase DATABASE_URL (e.g. Railway Postgres) always
        # wins. Without this, a leftover SUPABASE_DB_PASSWORD would silently
        # keep the app on Supabase while alembic/env.py, which reads
        # DATABASE_URL directly, migrates the other database.
        if self.DATABASE_URL and "supabase" not in self.DATABASE_URL:
            return self

        password = self.SUPABASE_DB_PASSWORD

        if not password:
            for candidate in (self.DATABASE_URL, self.SUPABASE_DATABASE_URL):
                extracted = _extract_supabase_password_from_url(candidate)
                if extracted:
                    password = extracted
                    break

        if password:
            host = self.SUPABASE_DB_HOST
            user = self.SUPABASE_DB_USER
            project_ref = "noeghrlsmecadfuukjma"

            if not host or host.startswith("db."):
                host = "aws-0-eu-west-1.pooler.supabase.com"
            if not user or user == "postgres":
                user = f"postgres.{project_ref}"

            password_enc = quote_plus(password)
            user_enc = quote_plus(user)
            port = self.SUPABASE_DB_PORT
            db = self.SUPABASE_DB_NAME or "postgres"
            self.DATABASE_URL = (
                f"postgresql+asyncpg://{user_enc}:{password_enc}@{host}:{port}/{db}?ssl=require"
            )
            self.SUPABASE_DB_PASSWORD = password
        elif self.SUPABASE_DATABASE_URL:
            url = self.SUPABASE_DATABASE_URL
            if url.startswith("postgres://"):
                url = url.replace("postgres://", "postgresql+asyncpg://", 1)
            elif url.startswith("postgresql://") and "+asyncpg" not in url:
                url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
            self.DATABASE_URL = url

        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
