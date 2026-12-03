"""Pause switches for the emails and texts to people who gave their details
but haven't paid (Dec 2026: stopped while a new reduced-price flow is prepared).

Covers the letter funnel's drip (stale_prospect_abandonment), the ads leads'
nurture and checkout emails (ads_nurture) and the agencies' emails
(agent_followups), and the texts to homeowners and agencies in the first and
last of those. Not covered: the link reminders people ask for, and everything
sent to customers who have paid (their dashboard text included).

Setting either to False resumes the old flows for everyone still unpaid who is
within them (days late, not only new leads), so check what is due first.
"""
from __future__ import annotations

UNPAID_EMAILS_PAUSED = True
UNPAID_TEXTS_PAUSED = True
