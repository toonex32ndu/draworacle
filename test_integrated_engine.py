"""Offline unit tests for DrawOracle's integrated value-engine calculations."""

import unittest

import draworacle_engine as engine


class IntegratedEngineTests(unittest.TestCase):
    def test_history_keeps_first_prediction_snapshot(self):
        original = {
            "prediction_id": "event1|bet9ja|over_2_5",
            "status": "pending",
            "decimal_odds": "1.90",
            "model_probability": "0.70",
            "expected_value": "0.33",
            "created_at_utc": "2026-12-22T06:00:00+00:00",
            "thesportsdb_event_id": "",
            "settlement_note": "No matching TheSportsDB event ID; automatic settlement unavailable.",
        }
        later_scan = {
            **original,
            "decimal_odds": "2.10",
            "model_probability": "0.72",
            "expected_value": "0.512",
            "created_at_utc": "2026-12-22T07:00:00+00:00",
            "thesportsdb_event_id": "98765",
        }
        rows = [original.copy()]
        added, updated = engine._upsert_value_history(rows, [later_scan])
        self.assertEqual(added, 0)
        self.assertEqual(updated, 1)
        self.assertEqual(rows[0]["decimal_odds"], "1.90")
        self.assertEqual(rows[0]["model_probability"], "0.70")
        self.assertEqual(rows[0]["expected_value"], "0.33")
        self.assertEqual(rows[0]["created_at_utc"], "2026-12-22T06:00:00+00:00")
        self.assertEqual(rows[0]["thesportsdb_event_id"], "98765")
        self.assertEqual(rows[0]["settlement_note"], "Awaiting final result.")

    def test_competition_mapping_keeps_distinct_feeds_for_same_league(self):
        competitions = [
            {"key": "soccer_alias_one", "title": "English Premier League"},
            {"key": "soccer_alias_two", "title": "English Premier League"},
            {"key": "soccer_unknown", "title": "Unknown Competition"},
        ]
        leagues = [
            {"idLeague": "4328", "strLeague": "English Premier League", "strSport": "Soccer"}
        ]
        mapped, unmapped = engine.map_propline_competitions(competitions, leagues)
        self.assertEqual([item[0]["key"] for item in mapped], [
            "soccer_alias_one", "soccer_alias_two"
        ])
        self.assertEqual(len({item[1]["idLeague"] for item in mapped}), 1)
        self.assertEqual(unmapped, ["soccer_unknown"])

    def test_american_odds_conversion(self):
        self.assertAlmostEqual(engine.american_to_decimal(150), 2.5)
        self.assertAlmostEqual(engine.american_to_decimal(-200), 1.5)
        self.assertIsNone(engine.american_to_decimal(0))
        self.assertIsNone(engine.american_to_decimal("invalid"))

    def test_probability_outputs_are_bounded(self):
        home = {"avg": 1.6, "avg_conceded": 1.0}
        away = {"avg": 1.1, "avg_conceded": 1.4}
        result = engine.calculate_market_probabilities(home, away)
        for market in ("home_or_draw_1x", "btts_yes", "over_2_5"):
            self.assertGreaterEqual(result[market], 0.0)
            self.assertLessEqual(result[market], 1.0)
        self.assertEqual(result["probability_status"], "PROVISIONAL_UNCALIBRATED")

    def test_double_chance_matches_home_and_draw(self):
        bookmaker = {
            "markets": [{
                "key": "double_chance",
                "outcomes": [
                    {"name": "Aston Villa/Draw", "price": -286},
                    {"name": "Aston Villa/Leeds Utd", "price": -312},
                    {"name": "Leeds United/Draw", "price": -156},
                ],
            }]
        }
        prices = engine.extract_bookmaker_market_prices(
            bookmaker, "Aston Villa", "Leeds United"
        )
        self.assertEqual(prices.get("home_or_draw_1x"), -286)

    def test_over_25_requires_match_total(self):
        bookmaker = {
            "markets": [{
                "key": "totals",
                "team": None,
                "outcomes": [
                    {"name": "Over", "point": 2.5, "price": -110},
                    {"name": "Under", "point": 2.5, "price": -105},
                ],
            }]
        }
        self.assertEqual(
            engine.extract_bookmaker_market_prices(
                bookmaker, "Home FC", "Away FC"
            ).get("over_2_5"),
            -110,
        )

    def test_team_specific_totals_are_ignored(self):
        bookmaker = {
            "markets": [{
                "key": "totals",
                "team": "Home FC",
                "outcomes": [
                    {"name": "Over", "point": 2.5, "price": -110},
                ],
            }]
        }
        self.assertNotIn(
            "over_2_5",
            engine.extract_bookmaker_market_prices(
                bookmaker, "Home FC", "Away FC"
            ),
        )


if __name__ == "__main__":
    unittest.main()
