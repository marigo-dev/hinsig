import unittest

from recommender import MarketData, recommend


class RecommenderGuardrailTests(unittest.TestCase):
    def test_low_last_minute_occupancy_does_not_raise_price(self):
        result = recommend(
            MarketData(
                own_price=3181,
                market_avg=4180,
                market_min=3089,
                market_max=5150,
                occupancy_pct=46.67,
                days_to_stay=0,
                day_of_week=6,
                comp_count=6,
                base_price=3000,
            )
        )

        self.assertLessEqual(result["recommended_price"], 3200)

    def test_future_low_occupancy_can_follow_market_position(self):
        result = recommend(
            MarketData(
                own_price=3181,
                market_avg=4180,
                market_min=3089,
                market_max=5150,
                occupancy_pct=46.67,
                days_to_stay=14,
                day_of_week=2,
                comp_count=6,
                base_price=3000,
            )
        )

        self.assertGreater(result["recommended_price"], 3200)

    def test_single_price_change_is_capped_at_twenty_percent(self):
        result = recommend(
            MarketData(
                own_price=4500,
                market_avg=4500,
                market_min=3900,
                market_max=5400,
                occupancy_pct=95,
                days_to_stay=15,
                day_of_week=2,
                sold_out_count=4,
                comp_count=6,
                base_price=3000,
            )
        )

        self.assertEqual(result["recommended_price"], 5400)

    def test_user_calibrated_scenarios(self):
        scenarios = [
            ("today_20", 20, 3500, 4000, 0, 0, 0, 3000),
            ("today_50", 50, 3500, 4000, 0, 2, 0, 3500),
            ("today_80", 80, 3500, 4000, 0, 6, 2, 4200),
            ("three_days_30", 30, 3500, 4000, 3, 1, 0, 3300),
            ("seven_days_50", 50, 3500, 4000, 7, 12, 0, 3600),
            ("seven_days_75", 75, 3500, 4167, 7, 8, 0, 4100),
            ("fourteen_days_30", 30, 3500, 4000, 14, 4, 0, 3500),
            ("thirty_days_20", 20, 3500, 4000, 30, 2, 0, 3400),
            ("event_proxy", 60, 3500, 4500, 9, 15, 1, 4500),
            ("ten_days_50", 50, 3800, 4200, 10, 5, 0, 4000),
            ("today_floor", 20, 4500, 4000, 0, 0, 0, 3000),
            ("two_days_90", 90, 3000, 4000, 2, 8, 4, 4000),
            ("three_days_17_overpriced", 17, 5251, 4187, 3, 0, 0, 3750),
        ]

        for name, occupancy, current, market, days, pickup_7d, sold_out, expected in scenarios:
            with self.subTest(name=name):
                result = recommend(
                    MarketData(
                        own_price=current,
                        market_avg=market,
                        market_min=3000,
                        market_max=6000,
                        occupancy_pct=occupancy,
                        days_to_stay=days,
                        day_of_week=2,
                        sold_out_count=sold_out,
                        comp_count=6,
                        base_price=3000,
                        pickup_7d=pickup_7d,
                    )
                )
                self.assertEqual(result["recommended_price"], expected)


if __name__ == "__main__":
    unittest.main()
