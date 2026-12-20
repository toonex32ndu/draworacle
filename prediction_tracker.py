"""DrawOracle historical prediction recording, settlement and validation.

Records Draw, Non-Draw and BTTS predictions independently in a CSV file.
Settles predictions using TheSportsDB event IDs when final results are available.
Scores are experimental ranking scores, not calibrated probabilities.
"""

import csv
import os
import tempfile
import time
import unicodedata
import re
from collections import defaultdict
from datetime import datetime, timezone

import requests

BASE_URL = "https://www.thesportsdb.com/api/v1/json"
API_KEY = os.getenv("THESPORTSDB_API_KEY", "123").strip() or "123"
HISTORY_FILE = os.getenv("DRAWORACLE_HISTORY_FILE", "prediction_history.csv")
REQUEST_TIMEOUT = 20
REQUEST_DELAY = 1.0
MAX_SETTLEMENT_LOOKUPS = 15

CATEGORIES = ("draw", "non_draw", "btts")
CATEGORY_MAP = {"draws": "draw", "non_draws": "non_draw", "btts": "btts"}

FIELDS = [
    "prediction_id", "event_id", "category", "league", "match",
    "home", "away", "match_date", "predicted_at_utc", "score",
    "home_latest_match", "away_latest_match", "home_source", "away_source",
    "status", "actual_home_goals", "actual_away_goals", "outcome",
    "hit", "settled_at_utc", "settlement_source", "settlement_note",
]

FINAL_STATUSES = {
    "ft", "full time", "match finished", "finished", "after extra time",
    "aet", "penalties", "after penalties", "ended", "complete", "completed",
}

_session = requests.Session()
_last_request_at = 0.0


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise_name(value):
    value = unicodedata.normalize("NFKD", str(value or "").casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    tokens = value.split()
    suffixes = {"fc", "cf", "afc", "sc", "fk", "sk", "ac", "as", "cd", "ud", "rc"}
    while tokens and tokens[0] in suffixes:
        tokens.pop(0)
    while tokens and tokens[-1] in suffixes:
        tokens.pop()
    return " ".join(tokens)


def _prediction_id(event_id, category, league, home, away, match_date):
    if event_id:
        identity = f"event:{event_id}"
    else:
        identity = "|".join((
            str(league or "").casefold(), str(match_date or ""),
            _normalise_name(home), _normalise_name(away),
        ))
    return f"{category}:{identity}"


def _read_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            return [row for row in reader if row.get("prediction_id")]
    except (OSError, csv.Error) as error:
        print(f"Prediction history could not be read: {error}")
        return []


def _write_history(rows):
    directory = os.path.dirname(os.path.abspath(HISTORY_FILE))
    os.makedirs(directory, exist_ok=True)
    fd, temporary_path = tempfile.mkstemp(prefix="draworacle_", suffix=".csv", dir=directory)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") for field in FIELDS})
        os.replace(temporary_path, HISTORY_FILE)
    except Exception:
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        raise


def _category_predictions(report):
    for report_key, category in CATEGORY_MAP.items():
        values = report.get(report_key, []) or []
        if not isinstance(values, list):
            continue
        for item in values:
            if isinstance(item, dict):
                yield category, item


def _record_predictions(rows, report):
    by_id = {row.get("prediction_id"): row for row in rows}
    added = 0
    updated = 0
    predicted_at = _now()

    for category, item in _category_predictions(report):
        match = str(item.get("match") or "").strip()
        home = str(item.get("home") or "").strip()
        away = str(item.get("away") or "").strip()
        # Older engine reports may only provide "Home vs Away".
        if (not home or not away) and " vs " in match:
            home, away = [part.strip() for part in match.split(" vs ", 1)]
        match_date = str(item.get("date") or "").strip()
        league = str(item.get("league") or "").strip()
        if not home or not away or not match_date:
            print(f"Tracker: skipping incomplete {category} prediction: {match or 'unknown match'}")
            continue

        event_id = str(item.get("event_id") or "").strip()
        prediction_id = _prediction_id(event_id, category, league, home, away, match_date)
        existing = by_id.get(prediction_id)
        if existing and str(existing.get("status", "pending")).casefold() == "settled":
            continue  # Never rewrite a settled historical prediction.

        row = existing or {field: "" for field in FIELDS}
        row.update({
            "prediction_id": prediction_id,
            "event_id": event_id,
            "category": category,
            "league": league,
            "match": match or f"{home} vs {away}",
            "home": home,
            "away": away,
            "match_date": match_date,
            "predicted_at_utc": (existing or {}).get("predicted_at_utc") or predicted_at,
            "score": item.get("score", ""),
            "home_latest_match": item.get("home_latest_match", ""),
            "away_latest_match": item.get("away_latest_match", ""),
            "home_source": item.get("home_source", ""),
            "away_source": item.get("away_source", ""),
            "status": "pending",
            "settlement_note": "Waiting for a final result and a usable event ID." if not event_id else "Waiting for final result.",
        })
        if existing:
            updated += 1
        else:
            added += 1
            rows.append(row)
            by_id[prediction_id] = row

    return added, updated


def _fetch_event(event_id):
    global _last_request_at
    elapsed = time.time() - _last_request_at
    if elapsed < REQUEST_DELAY:
        time.sleep(REQUEST_DELAY - elapsed)
    url = f"{BASE_URL}/{API_KEY}/lookupevent.php"
    try:
        response = _session.get(url, params={"id": event_id}, timeout=REQUEST_TIMEOUT)
        _last_request_at = time.time()
        response.raise_for_status()
        payload = response.json()
        events = payload.get("events") or []
        return events[0] if isinstance(events, list) and events and isinstance(events[0], dict) else None
    except (requests.RequestException, ValueError) as error:
        print(f"Tracker: result lookup failed for event {event_id}: {error}")
        return None


def _settle_row(row, event):
    status = str(event.get("strStatus") or "").strip().casefold()
    if status not in FINAL_STATUSES:
        row["settlement_note"] = f"Event status is not final yet ({event.get('strStatus') or 'unknown'})."
        return False

    try:
        home_goals = int(event.get("intHomeScore"))
        away_goals = int(event.get("intAwayScore"))
    except (TypeError, ValueError):
        row["settlement_note"] = "The event is marked final, but its scores are unavailable."
        return False

    if home_goals < 0 or away_goals < 0:
        row["settlement_note"] = "Invalid negative score returned by provider."
        return False

    category = row.get("category")
    if category == "draw":
        outcome = "draw" if home_goals == away_goals else "not_draw"
        hit = home_goals == away_goals
    elif category == "non_draw":
        outcome = "non_draw" if home_goals != away_goals else "draw"
        hit = home_goals != away_goals
    elif category == "btts":
        outcome = "btts_yes" if home_goals > 0 and away_goals > 0 else "btts_no"
        hit = home_goals > 0 and away_goals > 0
    else:
        row["settlement_note"] = "Unknown prediction category; not settled."
        return False

    row.update({
        "status": "settled",
        "actual_home_goals": home_goals,
        "actual_away_goals": away_goals,
        "outcome": outcome,
        "hit": "1" if hit else "0",
        "settled_at_utc": _now(),
        "settlement_source": "TheSportsDB",
        "settlement_note": "Settled using the final event result.",
    })
    return True


def _settle_pending(rows):
    pending = [row for row in rows if row.get("status", "pending") != "settled"]
    lookup_count = 0
    settled_count = 0
    for row in pending:
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            row["settlement_note"] = "Cannot settle automatically: prediction has no TheSportsDB event ID."
            continue
        if lookup_count >= MAX_SETTLEMENT_LOOKUPS:
            break
        event = _fetch_event(event_id)
        lookup_count += 1
        if event and _settle_row(row, event):
            settled_count += 1
    return lookup_count, settled_count


def _wilson_interval(hits, total, z=1.96):
    if total <= 0:
        return None, None
    p = hits / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _summarise(rows):
    categories = {}
    leagues = defaultdict(lambda: {"predictions": 0, "settled": 0, "hits": 0, "misses": 0})

    for category in CATEGORIES:
        selected = [row for row in rows if row.get("category") == category]
        settled = [row for row in selected if row.get("status") == "settled" and row.get("hit") in ("0", "1")]
        hits = sum(row.get("hit") == "1" for row in settled)
        misses = len(settled) - hits
        low, high = _wilson_interval(hits, len(settled))
        categories[category] = {
            "predictions": len(selected),
            "settled": len(settled),
            "pending": len(selected) - len(settled),
            "hits": hits,
            "misses": misses,
            "hit_rate": (hits / len(settled) * 100) if settled else None,
            "wilson_95_low": low * 100 if low is not None else None,
            "wilson_95_high": high * 100 if high is not None else None,
        }
        for row in selected:
            league = row.get("league") or "Unknown league"
            item = leagues[league]
            item["predictions"] += 1
            if row.get("status") == "settled" and row.get("hit") in ("0", "1"):
                item["settled"] += 1
                if row.get("hit") == "1":
                    item["hits"] += 1
                else:
                    item["misses"] += 1

    league_report = {}
    for league, values in sorted(leagues.items()):
        settled = values["settled"]
        values["hit_rate"] = values["hits"] / settled * 100 if settled else None
        league_report[league] = values

    return {
        "history_file": HISTORY_FILE,
        "total_predictions": len(rows),
        "categories": categories,
        "leagues": league_report,
        "note": "Hit rates describe settled historical predictions only. Screening scores are not calibrated probabilities; no Brier score is calculated.",
    }


def update_and_report(report):
    """Record current predictions, settle pending event IDs, and return metrics."""
    if not isinstance(report, dict):
        raise TypeError("update_and_report expects the prediction report dictionary.")
    rows = _read_history()
    added, updated = _record_predictions(rows, report)
    lookups, settled = _settle_pending(rows)
    _write_history(rows)
    summary = _summarise(rows)
    summary.update({
        "new_predictions_recorded": added,
        "pending_predictions_updated": updated,
        "settlement_lookups": lookups,
        "newly_settled": settled,
    })
    print(f"Prediction tracker: {added} new prediction(s), {updated} pending record(s) refreshed.")
    print(f"Prediction tracker: {settled} newly settled from {lookups} result lookup(s).")
    return summary


def format_validation_report(validation_report):
    """Format validation metrics as plain text suitable for an email body."""
    if not isinstance(validation_report, dict):
        return "HISTORICAL VALIDATION\nNo validation report is available."

    lines = [
        "HISTORICAL PREDICTION VALIDATION",
        "=" * 38,
        f"Total recorded predictions: {validation_report.get('total_predictions', 0)}",
        f"History file: {validation_report.get('history_file', HISTORY_FILE)}",
        "",
    ]
    labels = {"draw": "DRAWS", "non_draw": "NON-DRAWS", "btts": "GG / BTTS YES"}
    categories = validation_report.get("categories", {})
    for category in CATEGORIES:
        item = categories.get(category, {})
        lines.append(labels[category])
        lines.append(f"  Recorded: {item.get('predictions', 0)} | Settled: {item.get('settled', 0)} | Pending: {item.get('pending', 0)}")
        lines.append(f"  Hits: {item.get('hits', 0)} | Misses: {item.get('misses', 0)}")
        rate = item.get("hit_rate")
        if rate is None:
            lines.append("  Hit rate: Not available (no settled predictions yet)")
        else:
            lines.append(f"  Hit rate: {rate:.1f}%")
            low, high = item.get("wilson_95_low"), item.get("wilson_95_high")
            if low is not None and high is not None:
                lines.append(f"  95% Wilson interval: {low:.1f}%–{high:.1f}%")
        lines.append("")

    lines.append("LEAGUE PERFORMANCE")
    league_items = validation_report.get("leagues", {})
    if not league_items:
        lines.append("  No league history recorded yet.")
    else:
        for league, item in sorted(league_items.items()):
            rate = item.get("hit_rate")
            rate_text = f"{rate:.1f}%" if rate is not None else "Not available"
            lines.append(f"  {league}: {item.get('hits', 0)}/{item.get('settled', 0)} hits ({rate_text}); {item.get('predictions', 0)} recorded")

    lines.extend(["", validation_report.get("note", "")])
    lines.append("Reminder: historical hit rates are not guarantees of future performance.")
    return "\n".join(lines)


if __name__ == "__main__":
    print("DrawOracle prediction tracker")
    print(f"History file: {os.path.abspath(HISTORY_FILE)}")
    summary = _summarise(_read_history())
    print(format_validation_report(summary))
