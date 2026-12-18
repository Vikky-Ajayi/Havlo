"""Agency promo codes, made in the console.

Revision ID: 20261218_0043
Revises: 20261202_0042
Create Date: 2026-12-18

agency_promo_codes, and stale_listing_prospects.promo_code (the agency code a
report was unlocked with). See app/services/agency_promo.py.
"""
from alembic import op

revision = "20261218_0043"
down_revision = "20261202_0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS agency_promo_codes (
            id UUID PRIMARY KEY,
            code VARCHAR(30) NOT NULL UNIQUE,
            agency_name VARCHAR(255) NOT NULL,
            max_uses INTEGER NOT NULL,
            used_count INTEGER NOT NULL DEFAULT 0,
            active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            last_used_at TIMESTAMPTZ
        )
    """)
    op.execute("ALTER TABLE IF EXISTS stale_listing_prospects ADD COLUMN IF NOT EXISTS promo_code VARCHAR(30)")


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS stale_listing_prospects DROP COLUMN IF EXISTS promo_code")
    op.execute("DROP TABLE IF EXISTS agency_promo_codes")
