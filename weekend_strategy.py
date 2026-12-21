
"""
DrawOracle Weekend Value Hunter
--------------------------------
Independent value-betting screening and ticket-generation module.

Mandatory requirements:
1. Home To Score probability >= 85% AND positive EV.
2. GG Yes probability >= 68% AND positive EV.
3. Over 2.5 probability >= 68% AND positive EV.

Input:
    weekend_market_data.json

The input must contain verified pre-match bookmaker odds and
independently estimated model probabilities.

This module does not invent odds or probabilities.
It does not modify draw_engine.py or prediction_tracker.py.
"""

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from itertools import product
from zoneinfo import ZoneInfo


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

INPUT_FILE = os.path.join(BASE_DIR, "weekend_market_data.json")
OUTPUT_FILE = os.path.join(BASE_DIR, "weekend_value_report.json")
HISTORY_FILE = os.path.join(BASE_DIR, "weekend_strategy_history.csv")

LOCAL_TIMEZONE = ZoneInfo("Africa/Lagos")

MAX_TICKETS = 10
TICKETS_PER_BOOSTER = 5

MIN_PROBABILITY = {
    "HOME_TO_SCORE": 0.85,
    "GG_YES": 0.68,
    "OVER_2_5": 0.68,
}

MARKET_GROUPS = {
    "GG_YES": "HOME_TO_SCORE_GG",
    "OVER_2_5": "HOME_TO_SCORE_OVER",
}

HISTORY_FIELDS = [
    "ticket_id",
    "ticket_type",
    "fixture_id",
    "match",
    "market",
    "selection",
    "odds",
    "model_probability",
    "implied_probability",
    "expected_value",
    "probability_source",
    "odds_source",
    "kickoff",
    "recorded_at_utc",
]


def parse_datetime(value):
    """Parse a date/time value and return an aware datetime."""
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            return None

        return parsed

    except (TypeError, ValueError):
        return None


def is_weekend_fixture(kickoff):
    """Only accept future Saturday or Sunday fixtures in Nigeria."""
    parsed = parse_datetime(kickoff)

    if not parsed:
        return False

    local_time = parsed.astimezone(LOCAL_TIMEZONE)

    return (
        local_time.weekday() in (5, 6)
        and parsed > datetime.now(timezone.utc)
    )


def validate_record(record):
    """Reject incomplete, invalid or unverifiable market records."""
    required = [
        "fixture_id",
        "match",
        "league",
        "kickoff",
        "market",
        "selection",
        "odds",
        "model_probability",
        "probability_source",
        "odds_source",
    ]

    for field in required:
        if record.get(field) in (None, ""):
            return False, f"Missing field: {field}"

    market = str(record["market"]).upper()

    if market not in MIN_PROBABILITY:
        return False, "Unsupported market"

    try:
        odds = float(record["odds"])
        probability = float(record["model_probability"])
    except (TypeError, ValueError):
        return False, "Invalid odds or probability"

    if odds <= 1.0:
        return False, "Decimal odds must be greater than 1"

    if not 0 < probability < 1:
        return False, "Probability must be between 0 and 1"

    if not is_weekend_fixture(record["kickoff"]):
        return False, "Not a future Saturday/Sunday fixture"

    if record.get("is_live") is True:
        return False, "Live fixture rejected"

    # Reject records without a clearly identified data source.
    if not str(record["probability_source"]).strip():
        return False, "Missing probability source"

    if not str(record["odds_source"]).strip():
        return False, "Missing bookmaker source"

    return True, "Valid"


def calculate_value(odds, model_probability):
    """Calculate implied probability and expected value."""
    implied_probability = 1.0 / odds

    expected_value = (
        model_probability * odds
    ) - 1.0

    return {
        "implied_probability": implied_probability,
        "expected_value": expected_value,
        "value_difference": (
            model_probability - implied_probability
        ),
    }


def screen_markets(records):
    """Apply both mandatory tests to every market record."""
    qualified = []
    rejected = []

    for record in records:
        valid, reason = validate_record(record)

        if not valid:
            rejected.append({
                "match": record.get("match", "Unknown"),
                "reason": reason,
            })
            continue

        market = str(record["market"]).upper()

        odds = float(record["odds"])
        probability = float(record["model_probability"])

        minimum = MIN_PROBABILITY[market]

        value = calculate_value(odds, probability)

        probability_pass = probability >= minimum
        value_pass = value["expected_value"] > 0

        if not probability_pass:
            rejected.append({
                "match": record["match"],
                "market": market,
                "reason": "Minimum probability not met",
            })
            continue

        if not value_pass:
            rejected.append({
                "match": record["match"],
                "market": market,
                "reason": "Positive expected value not demonstrated",
            })
            continue

        item = dict(record)
        item["market"] = market
        item["odds"] = odds
        item["model_probability"] = probability
        item.update(value)

        qualified.append(item)

    qualified.sort(
        key=lambda item: (
            item["expected_value"],
            item["model_probability"],
        ),
        reverse=True,
    )

    return qualified, rejected


def build_ticket_candidates(home_selections, booster_selections):
    """Pair selections from different fixtures only."""
    candidates = []

    for anchor, booster in product(
        home_selections,
        booster_selections,
    ):
        if anchor["fixture_id"] == booster["fixture_id"]:
            continue

        combined_odds = anchor["odds"] * booster["odds"]

        # Independence approximation for different fixtures.
        # Must be validated against historical ticket results.
        combined_probability = (
            anchor["model_probability"]
            * booster["model_probability"]
        )

        combined_ev = (
            combined_probability * combined_odds
        ) - 1.0

        if combined_ev <= 0:
            continue

        candidates.append({
            "ticket_type": (
                "HOME_TO_SCORE + "
                + booster["market"]
            ),
            "anchor": anchor,
            "booster": booster,
            "combined_odds": combined_odds,
            "combined_probability": combined_probability,
            "expected_value": combined_ev,
        })

    candidates.sort(
        key=lambda item: (
            item["expected_value"],
            item["combined_probability"],
        ),
        reverse=True,
    )

    return candidates


def generate_tickets(qualified):
    """Generate up to ten tickets without reusing any fixture."""
    home_selections = [
        item for item in qualified
        if item["market"] == "HOME_TO_SCORE"
    ]

    gg_selections = [
        item for item in qualified
        if item["market"] == "GG_YES"
    ]

    over_selections = [
        item for item in qualified
        if item["market"] == "OVER_2_5"
    ]

    gg_candidates = build_ticket_candidates(
        home_selections,
        gg_selections,
    )

    over_candidates = build_ticket_candidates(
        home_selections,
        over_selections,
    )

    selected_tickets = []
    used_fixtures = set()

    groups = [
        ("HOME_TO_SCORE_GG", gg_candidates),
        ("HOME_TO_SCORE_OVER", over_candidates),
    ]

    for group_name, candidates in groups:
        group_count = 0

        for candidate in candidates:
            if group_count >= TICKETS_PER_BOOSTER:
                break

            anchor_id = candidate["anchor"]["fixture_id"]
            booster_id = candidate["booster"]["fixture_id"]

            if anchor_id in used_fixtures:
                continue

            if booster_id in used_fixtures:
                continue

            ticket = dict(candidate)
            ticket["ticket_id"] = (
                f"T{len(selected_tickets) + 1:02d}"
            )

            selected_tickets.append(ticket)

            used_fixtures.add(anchor_id)
            used_fixtures.add(booster_id)

            group_count += 1

            if len(selected_tickets) >= MAX_TICKETS:
                return selected_tickets

    return selected_tickets


def save_history(tickets):
    """Record selections without overwriting previous history."""
    file_exists = os.path.exists(HISTORY_FILE)

    with open(
        HISTORY_FILE,
        "a",
        newline="",
        encoding="utf-8",
    ) as handle:

        writer = csv.DictWriter(
            handle,
            fieldnames=HISTORY_FIELDS,
        )

        if not file_exists or os.path.getsize(HISTORY_FILE) == 0:
            writer.writeheader()

        recorded_at = datetime.now(
            timezone.utc
        ).isoformat()

        for ticket in tickets:
            for selection in (
                ticket["anchor"],
                ticket["booster"],
            ):
                writer.writerow({
                    "ticket_id": ticket["ticket_id"],
                    "ticket_type": ticket["ticket_type"],
                    "fixture_id": selection["fixture_id"],
                    "match": selection["match"],
                    "market": selection["market"],
                    "selection": selection["selection"],
                    "odds": selection["odds"],
                    "model_probability": selection[
                        "model_probability"
                    ],
                    "implied_probability": selection[
                        "implied_probability"
                    ],
                    "expected_value": selection[
                        "expected_value"
                    ],
                    "probability_source": selection[
                        "probability_source"
                    ],
                    "odds_source": selection["odds_source"],
                    "kickoff": selection["kickoff"],
                    "recorded_at_utc": recorded_at,
                })


def load_input():
    """Load normalized market data supplied by a provider adapter."""
    if not os.path.exists(INPUT_FILE):
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    with open(
        INPUT_FILE,
        "r",
        encoding="utf-8",
    ) as handle:
        payload = json.load(handle)

    if not isinstance(payload, dict):
        raise ValueError("Input must be a JSON object")

    records = payload.get("markets", [])

    if not isinstance(records, list):
        raise ValueError("'markets' must be a list")

    return records


def run_strategy():
    print("=" * 65)
    print("DRAWORACLE - WEEKEND VALUE HUNTER")
    print("=" * 65)

    records = load_input()

    print(f"Market records received: {len(records)}")

    qualified, rejected = screen_markets(records)

    print(f"Qualified value selections: {len(qualified)}")
    print(f"Rejected records: {len(rejected)}")

    tickets = generate_tickets(qualified)

    print(f"Tickets generated: {len(tickets)}")

    report = {
        "generated_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "fixtures_and_markets_examined": len(records),
        "qualified_selections": len(qualified),
        "rejected_selections": len(rejected),
        "tickets_generated": len(tickets),
        "mandatory_rules": {
            market: {
                "minimum_probability": threshold,
                "positive_expected_value_required": True,
            }
            for market, threshold in MIN_PROBABILITY.items()
        },
        "qualified_markets": qualified,
        "rejected_markets": rejected,
        "tickets": tickets,
        "warning": (
            "Model probabilities require independent calibration. "
            "Combined ticket probabilities use an independence "
            "approximation and are not guaranteed."
        ),
    }

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8",
    ) as handle:
        json.dump(report, handle, indent=4)

    if tickets:
        save_history(tickets)

    for ticket in tickets:
        print()
        print(ticket["ticket_id"], ticket["ticket_type"])
        print(
            "  1.",
            ticket["anchor"]["match"],
            "|",
            ticket["anchor"]["market"],
            "| Odds:",
            ticket["anchor"]["odds"],
        )
        print(
            "  2.",
            ticket["booster"]["match"],
            "|",
            ticket["booster"]["market"],
            "| Odds:",
            ticket["booster"]["odds"],
        )
        print(
            f"  Combined odds: {ticket['combined_odds']:.2f}"
        )
        print(
            "  Estimated combined probability:",
            f"{ticket['combined_probability'] * 100:.2f}%",
        )
        print(
            "  Estimated ticket EV:",
            f"{ticket['expected_value'] * 100:.2f}%",
        )

    print()
    print(f"Report saved: {OUTPUT_FILE}")
    print(f"History saved: {HISTORY_FILE}")

    if not tickets:
        print(
            "No tickets qualified. The mandatory rules "
            "were not relaxed."
        )

    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="DrawOracle Weekend Value Hunter"
    )

    parser.parse_args()
    run_strategy()
