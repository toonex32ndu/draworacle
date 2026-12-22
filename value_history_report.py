"""Offline historical evaluator for DrawOracle value predictions.

Reports qualifying selections separately from all priced-market forecasts.
Bookmaker quotes are evaluated independently; the same fixture quoted by two
books is therefore two price opportunities, not two independent matches.
"""
import argparse
import csv
import math
from collections import defaultdict


def _float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _settled_records(rows):
    records = []
    for row in rows:
        if str(row.get("status", "")).strip().casefold() != "settled":
            continue
        probability = _float(row.get("model_probability"))
        hit = _float(row.get("hit"))
        profit = _float(row.get("profit_units"))
        if probability is None or not 0 <= probability <= 1:
            continue
        if hit not in (0, 1) or profit is None:
            continue
        records.append((row, probability, int(hit), profit))
    return records


def _metrics(records):
    count = len(records)
    if not count:
        return {
            "bets": 0, "wins": 0, "hit_rate": None, "profit_units": 0.0,
            "roi": None, "brier": None, "mean_probability": None,
            "observed_rate": None,
        }
    wins = sum(hit for _, _, hit, _ in records)
    profit = sum(units for _, _, _, units in records)
    return {
        "bets": count,
        "wins": wins,
        "hit_rate": wins / count,
        "profit_units": profit,
        "roi": profit / count,
        "brier": sum((probability - hit) ** 2 for _, probability, hit, _ in records) / count,
        "mean_probability": sum(probability for _, probability, _, _ in records) / count,
        "observed_rate": wins / count,
    }


def evaluate_history(rows):
    """Return strategy ROI and forecast diagnostics, split by bookmaker/market."""
    settled = _settled_records(rows)
    qualified = [item for item in settled if str(item[0].get("qualifies", "")).strip() == "1"]

    def group(records, key):
        buckets = defaultdict(list)
        for item in records:
            buckets[str(item[0].get(key) or "unknown")].append(item)
        return {name: _metrics(items) for name, items in sorted(buckets.items())}

    return {
        "settled_priced": len(settled),
        "settled_qualified": len(qualified),
        "all_priced": _metrics(settled),
        "qualified_strategy": _metrics(qualified),
        "qualified_by_bookmaker": group(qualified, "bookmaker"),
        "qualified_by_market": group(qualified, "market"),
        "qualified_by_bookmaker_market": group(
            qualified, "_bookmaker_market"
        ),
        "forecast_by_bookmaker": group(settled, "bookmaker"),
        "forecast_by_market": group(settled, "market"),
        "calibration_bins": calibration_bins(settled),
    }


def calibration_bins(records, width=0.10):
    """Reliability bins for all settled priced forecasts, not only qualifiers."""
    bins = []
    for lower_index in range(round(1 / width)):
        lower = lower_index * width
        upper = min(1.0, lower + width)
        selected = [
            item for item in records
            if lower <= item[1] < upper or (upper == 1.0 and item[1] == 1.0)
        ]
        if not selected:
            continue
        metrics = _metrics(selected)
        bins.append({
            "range": f"{lower:.0%}-{upper:.0%}",
            "count": metrics["bets"],
            "mean_probability": metrics["mean_probability"],
            "observed_rate": metrics["observed_rate"],
        })
    return bins


def load_history(path):
    with open(path, "r", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _show_metrics(title, metrics):
    print(f"\n{title}")
    print("-" * len(title))
    print(f"Settled records: {metrics['bets']} | Wins: {metrics['wins']}")
    if metrics["hit_rate"] is None:
        print("No valid settled records.")
        return
    print(f"Hit rate: {metrics['hit_rate']:.2%}")
    print(f"Net profit: {metrics['profit_units']:+.3f} units")
    print(f"ROI per recorded selection: {metrics['roi']:+.2%}")
    if metrics["brier"] is not None:
        print(f"Brier score (lower is better): {metrics['brier']:.4f}")
        print(f"Mean model probability: {metrics['mean_probability']:.2%}")
        print(f"Observed hit frequency: {metrics['observed_rate']:.2%}")


def print_report(report):
    print("DRAWORACLE - HISTORICAL VALUE PERFORMANCE")
    print("=" * 58)
    print(f"Settled priced bookmaker records: {report['settled_priced']}")
    print(f"Settled qualifying selections: {report['settled_qualified']}")
    _show_metrics("QUALIFYING VALUE STRATEGY (ROI)", report["qualified_strategy"])
    for book, metrics in report["qualified_by_bookmaker"].items():
        _show_metrics(f"Qualified selections - {book}", metrics)
    for market, metrics in report["qualified_by_market"].items():
        _show_metrics(f"Qualified selections - {market}", metrics)
    print("\nFORECAST DIAGNOSTICS (all settled priced records; not strategy ROI)")
    for book, metrics in report["forecast_by_bookmaker"].items():
        _show_metrics(f"Forecasts - {book}", metrics)
    print("\nCALIBRATION BINS")
    if not report["calibration_bins"]:
        print("No valid settled forecasts available.")
    for item in report["calibration_bins"]:
        print(
            f"{item['range']}: n={item['count']}, "
            f"mean estimate={item['mean_probability']:.2%}, "
            f"observed={item['observed_rate']:.2%}"
        )
    print("\nNOTE: bookmaker quotes for one fixture are separate price records,")
    print("not independent matches. Compare books separately; do not interpret")
    print("the combined quote count as the number of unique fixtures.")
    print("Small samples are descriptive only; they do not establish predictive skill.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", nargs="?", default="value_history.csv")
    args = parser.parse_args()
    try:
        rows = load_history(args.csv_path)
    except OSError as error:
        parser.error(f"cannot read history file: {error}")
    print_report(evaluate_history(rows))


if __name__ == "__main__":
    main()
