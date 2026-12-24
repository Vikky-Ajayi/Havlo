"""Test leads, marked in the console.

Revision ID: 20261224_0044
Revises: 20261218_0043
Create Date: 2026-12-24

stale_listing_prospects.test_lead_at: when a lead was marked as a test, so it
is left out of the Follow Up figures and never counted as a sale. The ads
agency's own test runs (named "... (Ads Clinic test)") are marked here.
"""
from alembic import op

revision = "20261224_0044"
down_revision = "20261218_0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS stale_listing_prospects ADD COLUMN IF NOT EXISTS test_lead_at TIMESTAMPTZ")
    op.execute("""
        UPDATE stale_listing_prospects SET test_lead_at = NOW()
        WHERE test_lead_at IS NULL AND contact_name ILIKE '%(Ads Clinic test)%'
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS stale_listing_prospects DROP COLUMN IF EXISTS test_lead_at")
