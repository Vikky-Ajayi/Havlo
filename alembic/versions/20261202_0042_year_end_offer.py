"""The £29 year-end offer and its emails and texts.

Revision ID: 20261202_0042
Revises: 20261124_0041
Create Date: 2026-12-02

stale_listing_prospects.year_end_offer_at and year_end_sends. See
app/services/year_end_offer.py and year_end_flow.py.
"""
from alembic import op

revision = "20261202_0042"
down_revision = "20261124_0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS stale_listing_prospects ADD COLUMN IF NOT EXISTS year_end_offer_at TIMESTAMPTZ")
    op.execute("""
        CREATE TABLE IF NOT EXISTS year_end_sends (
            id UUID PRIMARY KEY,
            prospect_id UUID NOT NULL REFERENCES stale_listing_prospects(id) ON DELETE CASCADE,
            channel VARCHAR(10) NOT NULL,
            stage INTEGER NOT NULL,
            contact_hash VARCHAR(64) NOT NULL,
            sent_at TIMESTAMPTZ DEFAULT NOW(),
            CONSTRAINT uq_year_end_sends_channel_stage_contact UNIQUE (channel, stage, contact_hash)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_year_end_sends_prospect_id ON year_end_sends (prospect_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS year_end_sends")
    op.execute("ALTER TABLE IF EXISTS stale_listing_prospects DROP COLUMN IF EXISTS year_end_offer_at")
