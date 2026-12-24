"""Offline unit tests for DrawOracle's integrated value-engine calculations."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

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

    def test_league_mapping_does_not_confuse_competition_tiers(self):
        competitions = [
            {"key": "soccer_greek_super_league_2", "title": "Greek Super League 2"},
            {"key": "soccer_germany_bundesliga2", "title": "German 2. Bundesliga"},
        ]
        leagues = [
            {"idLeague": "4336", "strLeague": "Greek Super League 1", "strSport": "Soccer"},
            {"idLeague": "4331", "strLeague": "German Bundesliga", "strSport": "Soccer"},
        ]

        mapped, unmapped = engine.map_propline_competitions(competitions, leagues)

        self.assertEqual(mapped, [])
        self.assertEqual(
            unmapped,
            ["soccer_greek_super_league_2", "soccer_germany_bundesliga2"],
        )

    def test_league_catalogue_adds_existing_verified_ids(self):
        with patch.object(engine, "api_request", return_value={
            "leagues": [
                {"idLeague": "4328", "strLeague": "English Premier League", "strSport": "Soccer"},
                {"idLeague": "9999", "strLeague": "Live New League", "strSport": "Soccer"},
            ]
        }):
            leagues = engine.get_thesportsdb_soccer_leagues()

        ids = {item["idLeague"] for item in leagues}
        self.assertIn("4328", ids)
        self.assertIn("4668", ids)  # Existing verified Saudi Pro League ID.
        self.assertIn("4330", ids)  # Scottish Premier League.
        self.assertIn("4344", ids)  # Portuguese Primeira Liga.
        self.assertIn("4358", ids)  # Norwegian Eliteserien.
        self.assertIn("9999", ids)
        self.assertEqual(
            sum(item["strLeague"] == "English Premier League" for item in leagues),
            1,
        )

    def test_stats_are_fresh_when_entire_sample_is_within_window(self):
        today = datetime.now(timezone.utc).date()
        stats = {
            "latest_match_date": (today - timedelta(days=3)).isoformat(),
            "oldest_match_date": (today - timedelta(days=45)).isoformat(),
            "matches_used": 8,
        }
        self.assertTrue(engine.stats_are_fresh(stats))

    def test_stats_are_stale_when_oldest_sample_match_exceeds_window(self):
        today = datetime.now(timezone.utc).date()
        stats = {
            "latest_match_date": (today - timedelta(days=3)).isoformat(),
            "oldest_match_date": (
                today - timedelta(days=engine.MAX_STAT_AGE_DAYS + 1)
            ).isoformat(),
            "matches_used": 8,
        }
        self.assertFalse(engine.stats_are_fresh(stats))

    def test_stats_are_stale_when_latest_match_exceeds_window(self):
        today = datetime.now(timezone.utc).date()
        stats = {
            "latest_match_date": (
                today - timedelta(days=engine.MAX_STAT_AGE_DAYS + 1)
            ).isoformat(),
            "oldest_match_date": (
                today - timedelta(days=engine.MAX_STAT_AGE_DAYS + 5)
            ).isoformat(),
            "matches_used": 8,
        }
        self.assertFalse(engine.stats_are_fresh(stats))

    def test_stats_are_stale_when_oldest_date_is_missing(self):
        today = datetime.now(timezone.utc).date()
        stats = {
            "latest_match_date": (today - timedelta(days=3)).isoformat(),
            "matches_used": 8,
        }
        self.assertFalse(engine.stats_are_fresh(stats))

    def test_verified_league_catalogue_maps_additional_domestic_leagues(self):
        expected = [
            ("soccer_mls", "American Major League Soccer"),
            ("soccer_liga_mx", "Mexican Primera League"),
            ("soccer_primeira_liga", "Portuguese Primeira Liga"),
            ("soccer_brasileirao", "Brazilian Serie A"),
            ("soccer_argentina_primera", "Argentinian Primera Division"),
            ("soccer_scottish_premiership", "Scottish Premier League"),
            ("soccer_eliteserien", "Norwegian Eliteserien"),
            ("soccer_japan_j_league", "Japanese J1 League"),
            ("soccer_turkey_super_lig", "Turkish Super Lig"),
            ("soccer_sweden_allsvenskan", "Swedish Allsvenskan"),
            ("soccer_greek_super_league", "Greek Superleague Greece"),
            ("soccer_swiss_super_league", "Swiss Super League"),
            ("soccer_a_league", "Australian A-League"),
            ("soccer_germany_bundesliga2", "German 2. Bundesliga"),
            ("soccer_spain_segunda_division", "Spanish La Liga 2"),
            ("soccer_italy_serie_b", "Italian Serie B"),
            ("soccer_england_league2", "English League 2"),
            ("soccer_japan_j2_league", "Japanese J2 League"),
            ("soccer_netherlands_eerste_divisie", "Dutch Eerste Divisie"),
            ("soccer_greek_super_league_2", "Greek Super League 2"),
        ]
        competitions = [
            {"key": key, "title": key.replace("soccer_", "").replace("_", " ")}
            for key, _ in expected
        ]
        leagues = [
            {"idLeague": str(5000 + index), "strLeague": name, "strSport": "Soccer"}
            for index, (_, name) in enumerate(expected)
        ]

        mapped, unmapped = engine.map_propline_competitions(
            competitions, leagues
        )

        self.assertEqual(len(mapped), len(expected))
        self.assertEqual(unmapped, [])
        self.assertEqual(
            [league["strLeague"] for _, league in mapped],
            [name for _, name in expected],
        )

    def test_greek_super_league_one_alias_does_not_match_tier_two(self):
        competition = {
            "key": "soccer_greek_super_league",
            "title": "Greek Super League",
        }
        leagues = [
            {
                "idLeague": "4336",
                "strLeague": "Greek Super League 1",
                "strSport": "Soccer",
            },
            {
                "idLeague": "4640",
                "strLeague": "Greek Super League 2",
                "strSport": "Soccer",
            },
        ]

        resolved = engine.resolve_thesportsdb_league(
            competition, leagues
        )

        self.assertEqual(resolved["idLeague"], "4336")

    def test_league_mapping_accepts_exact_alternate_name(self):
        competitions = [{
            "key": "soccer_scottish_premiership",
            "title": "Scottish Premiership",
        }]
        leagues = [{
            "idLeague": "4330",
            "strLeague": "Scottish Premier League",
            "strLeagueAlternate": "Scottish Premiership, SPFL",
            "strSport": "Soccer",
        }]

        mapped, unmapped = engine.map_propline_competitions(
            competitions, leagues
        )

        self.assertEqual(len(mapped), 1)
        self.assertEqual(mapped[0][1]["idLeague"], "4330")
        self.assertEqual(unmapped, [])

    def test_recent_sample_excludes_matches_older_than_freshness_window(self):
        today = engine._utc_now().date()
        ages = [2, 10, 20, 35, 55, 65, 70, 80]
        matches = [
            {"date": (today - timedelta(days=age)).isoformat()}
            for age in ages
        ]

        selected = engine.select_recent_fresh_matches(
            matches, reference_date=today
        )

        self.assertEqual(len(selected), 5)
        self.assertTrue(all(
            0 <= (today - engine.parse_match_date(item["date"])).days
            <= engine.MAX_STAT_AGE_DAYS
            for item in selected
        ))
        self.assertEqual(
            selected[0]["date"],
            (today - timedelta(days=2)).isoformat(),
        )

    def test_recent_sample_can_be_insufficient_even_with_old_history(self):
        today = engine._utc_now().date()
        ages = [5, 20, 65, 75, 90]
        matches = [
            {"date": (today - timedelta(days=age)).isoformat()}
            for age in ages
        ]

        selected = engine.select_recent_fresh_matches(
            matches, reference_date=today
        )

        self.assertEqual(len(selected), 2)
        self.assertFalse(engine.stats_are_fresh({
            "latest_match_date": selected[0]["date"],
            "oldest_match_date": selected[-1]["date"],
            "matches_used": len(selected),
        }))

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


    def test_thesportsdb_request_is_skipped_without_api_key(self):
        original_key = engine.API_KEY
        original_url = engine.BASE_URL
        original_notice = engine.thesportsdb_disabled_notice_printed
        try:
            engine.API_KEY = ""
            engine.BASE_URL = None
            engine.thesportsdb_disabled_notice_printed = False
            with patch.object(engine.session, "get") as request:
                self.assertEqual(
                    engine.api_request("searchteams.php", {"t": "Unknown Club"}),
                    {},
                )
                request.assert_not_called()
        finally:
            engine.API_KEY = original_key
            engine.BASE_URL = original_url
            engine.thesportsdb_disabled_notice_printed = original_notice

    def test_verified_football_charts_team_aliases(self):
        today = engine._utc_now().date()
        matches = [
            {"home_team": "Leeds", "away_team": "Arsenal"},
            {"home_team": "Tottenham", "away_team": "Chelsea"},
            {"home_team": "Hull", "away_team": "Coventry"},
        ]
        expected = {
            "Leeds United": "Leeds",
            "Tottenham Hotspur": "Tottenham",
            "Hull City": "Hull",
            "Coventry City": "Coventry",
        }
        for requested, matched in expected.items():
            result = engine.find_football_charts_team_name(requested, matches)
            self.assertIsNotNone(result)
            self.assertEqual(result[0], matched)

    def test_missing_statistics_provider_is_cached_without_team_lookup(self):
        key = ("4328", engine.normalise_name("Unknown Club"))
        engine.team_stats_miss_cache.discard(key)
        old_key, old_url = engine.API_KEY, engine.BASE_URL
        try:
            engine.API_KEY, engine.BASE_URL = "", None
            with patch.object(engine, "get_football_charts_team_stats", return_value=None), \
                 patch.object(engine, "get_team_id") as lookup:
                self.assertIsNone(engine.get_stats("Unknown Club", None, "4328", "English Premier League"))
                self.assertIsNone(engine.get_stats("Unknown Club", None, "4328", "English Premier League"))
                lookup.assert_not_called()
        finally:
            engine.API_KEY, engine.BASE_URL = old_key, old_url
            engine.team_stats_miss_cache.discard(key)

    def test_team_id_lookup_without_api_key_fails_fast(self):
        original_key = engine.API_KEY
        original_url = engine.BASE_URL
        try:
            engine.API_KEY = ""
            engine.BASE_URL = None
            engine.team_id_cache.clear()
            with patch.object(engine.session, "get") as request:
                self.assertIsNone(engine.get_team_id("Unknown Club", "4328"))
                request.assert_not_called()
        finally:
            engine.API_KEY = original_key
            engine.BASE_URL = original_url
            engine.team_id_cache.clear()

    def test_team_id_negative_result_is_cached(self):
        engine.team_id_cache.clear()
        with patch.object(engine, "api_request", return_value={"teams": []}) as request:
            self.assertIsNone(engine.get_team_id("Unknown Club", "4328"))
            self.assertIsNone(engine.get_team_id("Unknown Club", "4328"))
        request.assert_called_once()

    def test_team_id_transient_empty_payload_is_not_cached(self):
        engine.team_id_cache.clear()
        with patch.object(engine, "api_request", side_effect=[{}, {"teams": []}]) as request:
            self.assertIsNone(engine.get_team_id("Unknown Club", "4328"))
            self.assertIsNone(engine.get_team_id("Unknown Club", "4328"))
        self.assertEqual(request.call_count, 2)

    def test_football_charts_no_match_is_cached(self):
        engine.football_charts_team_cache.clear()
        engine.football_charts_data["premier"] = {"valid_matches": []}
        try:
            with patch.object(engine, "find_football_charts_team_name", return_value=None) as finder:
                self.assertIsNone(engine.get_football_charts_team_stats("Unknown Club", "English Premier League"))
                self.assertIsNone(engine.get_football_charts_team_stats("Unknown Club", "English Premier League"))
            finder.assert_called_once()
        finally:
            engine.football_charts_data.pop("premier", None)
            engine.football_charts_team_cache.clear()

    def test_thesportsdb_event_index_is_cached_per_league(self):
        engine.thesportsdb_event_index_cache.clear()
        payload = {"events": [{
            "strHomeTeam": "Home FC",
            "strAwayTeam": "Away FC",
            "dateEvent": "2026-12-24",
            "idEvent": "event-1",
        }]}
        with patch.object(engine, "api_request", return_value=payload) as request:
            first = engine.build_thesportsdb_event_index("4328")
            second = engine.build_thesportsdb_event_index("4328")
        self.assertEqual(first, second)
        self.assertEqual(first[("home", "away", "2026-12-24")], "event-1")
        request.assert_called_once()
        engine.thesportsdb_event_index_cache.clear()


if __name__ == "__main__":
    unittest.main()
