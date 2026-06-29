import unittest

import analytics


class QualityPricingTests(unittest.TestCase):
    def test_quality_score_falls_back_to_star_rating(self):
        self.assertEqual(analytics.quality_score(None, 4), 8.0)

    def test_stronger_competitor_rate_is_discounted(self):
        comparable = analytics.quality_adjusted_price(
            price=6000,
            own_score=7,
            competitor_score=9,
        )
        self.assertAlmostEqual(comparable, 4666.67, places=2)

    def test_weaker_competitor_rate_is_adjusted_up(self):
        comparable = analytics.quality_adjusted_price(
            price=4000,
            own_score=8,
            competitor_score=6,
        )
        self.assertAlmostEqual(comparable, 5333.33, places=2)

    def test_benchmark_resists_a_premium_outlier(self):
        benchmark = analytics.quality_adjusted_benchmark([5600, 6100, 8100, 23000])
        self.assertEqual(benchmark, 7100)


if __name__ == "__main__":
    unittest.main()
