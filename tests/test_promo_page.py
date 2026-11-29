"""/assess/promo: /assess/seller's journey for promo-code customers, kept out
of the ad data and the reminder emails (Nov 2026)."""
import unittest
from types import SimpleNamespace

from app.services import ads_funnel, ads_nurture, stale_prospect_service


class PromoPageTest(unittest.TestCase):
    def test_leads_are_tagged_promo_seller_at_the_ad_page_price(self):
        self.assertEqual(ads_funnel.seller_source("promo"), "promo_seller")
        self.assertEqual(ads_funnel.channel_of("promo_seller"), "promo")
        self.assertEqual(ads_funnel.channel_price("promo", "owner"), ads_funnel.SELLER_PRICES["meta"])
        lead = SimpleNamespace(unlock_price=None, asking_price=500_000, audience="owner", lead_source="promo_seller")
        self.assertEqual(stale_prospect_service.unlock_price_for(lead), 79.0)

    def test_no_follow_up_emails_or_texts(self):
        self.assertIn("promo_seller", ads_funnel.NO_FOLLOW_UP_SOURCES)
        self.assertNotIn("meta_seller", ads_funnel.NO_FOLLOW_UP_SOURCES)

    def test_links_back_go_to_the_promo_page(self):
        self.assertEqual(ads_nurture.landing_path("promo", "owner"), "/assess/promo")
        self.assertEqual(ads_funnel.CHANNEL_LABELS["promo"], "Promo page")


if __name__ == "__main__":
    unittest.main()
