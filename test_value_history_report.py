"""Offline tests for the DrawOracle historical performance evaluator."""
import unittest

from value_history_report import evaluate_history


def record(**overrides):
    row = {
        "status": "settled",
        "model_probability": "0.80",
        "hit": "1",
        "profit_units": "0.50",
        "qualifies": "1",
        "bookmaker": "bet9ja",
        "market": "home_or_draw_1x",
    }
    row.update(overrides)
    return row


class ValueHistoryReportTests(unittest.TestCase):
    def test_strategy_metrics_use_only_qualifying_settled_rows(self):
        rows = [
            record(),
            record(hit="0", profit_units="-1", bookmaker="sportybet_ng"),
            record(qualifies="0", hit="1", profit_units="0.5"),
            record(status="pending"),
        ]
        report = evaluate_history(rows)
        self.assertEqual(report["settled_priced"], 3)
        self.assertEqual(report["settled_qualified"], 2)
        self.assertAlmostEqual(report["qualified_strategy"]["profit_units"], -0.5)
        self.assertAlmostEqual(report["qualified_strategy"]["roi"], -0.25)

    def test_per_bookmaker_and_market_results_are_separated(self):
        rows = [
            record(bookmaker="bet9ja", market="home_or_draw_1x"),
            record(bookmaker="sportybet_ng", market="btts_yes", hit="0", profit_units="-1"),
        ]
        report = evaluate_history(rows)
        self.assertEqual(set(report["qualified_by_bookmaker"]), {"bet9ja", "sportybet_ng"})
        self.assertEqual(set(report["qualified_by_market"]), {"home_or_draw_1x", "btts_yes"})

    def test_brier_score_is_calculated_from_forecast_and_outcome(self):
        rows = [
            record(model_probability="0.8", hit="1"),
            record(model_probability="0.4", hit="0", qualifies="0"),
        ]
        report = evaluate_history(rows)
        self.assertAlmostEqual(report["all_priced"]["brier"], (0.2 ** 2 + 0.4 ** 2) / 2)

    def test_pending_and_invalid_records_are_excluded(self):
        rows = [
            record(status="pending"),
            record(model_probability="1.2"),
            record(hit="2"),
            record(profit_units="nan"),
        ]
        report = evaluate_history(rows)
        self.assertEqual(report["settled_priced"], 0)
        self.assertIsNone(report["all_priced"]["hit_rate"])
        self.assertEqual(report["calibration_bins"], [])

    def test_calibration_deduplicates_same_fixture_market_across_books(self):
        rows = [
            record(provider_event_id="fixture-1", bookmaker="bet9ja", model_probability="0.8", hit="1"),
            record(provider_event_id="fixture-1", bookmaker="sportybet_ng", model_probability="0.8", hit="1"),
            record(provider_event_id="fixture-2", bookmaker="bet9ja", model_probability="0.6", hit="0"),
        ]
        report = evaluate_history(rows)
        self.assertEqual(report["settled_priced"], 3)
        self.assertEqual(report["unique_forecast_count"], 2)
        self.assertAlmostEqual(report["unique_forecasts"]["brier"], (0.2 ** 2 + 0.6 ** 2) / 2)

    def test_no_rows_returns_empty_metrics(self):
        report = evaluate_history([])
        self.assertEqual(report["settled_qualified"], 0)
        self.assertEqual(report["qualified_strategy"]["bets"], 0)

    def test_calibration_bins_include_probability_one(self):
        report = evaluate_history([record(model_probability="1.0")])
        self.assertEqual(report["calibration_bins"][0]["range"], "90%-100%")


if __name__ == "__main__":
    unittest.main()
