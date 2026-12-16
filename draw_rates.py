
import csv
import re
import time
from datetime import datetime, timezone

import requests
from requests.exceptions import RequestException


# ============================================================
# DRAWORACLE — 40 LEAGUE HISTORICAL DRAW-RATE ANALYSIS
# ============================================================

API_KEY = "123"
BASE_URL = f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"

MINIMUM_MATCHES = 8
REQUEST_DELAY = 2.2

LEAGUES = [
    (4328, "English Premier League"),
    (4335, "Spanish La Liga"),
    (4332, "Italian Serie A"),
    (4340, "Danish Superliga"),
    (4683, "Danish 1st Division"),
    (4632, "Danish 2nd Division"),
    (5222, "Denmark 3rd Division"),
    (4656, "Montenegro First League"),
    (5385, "Montenegro Second League"),
    (4692, "Slovenian 1. SNL"),
    (5313, "Slovenian 2. SNL"),
    (4828, "Tunisian Ligue 1"),
    (4899, "Chilean Primera B"),
    (4354, "Ukrainian Premier League"),
    (4677, "Ukrainian First League"),
    (4643, "Irish Premier Division"),
    (4757, "Irish First Division"),
    (4741, "Iranian Azadegan League"),
    (4742, "Iranian Persian Gulf Pro League"),
    (5627, "Saudi First Division League"),
    (4668, "Saudi Pro League"),
    (4689, "South Korean K League 1"),
    (4822, "South Korean K League 2"),
    (5639, "South Korean K3 League"),
    (4826, "Bahrain Premier League"),
    (4745, "Kenyan Premier League"),
    (4827, "Nigerian NPFL"),
    (4753, "Algerian Ligue 1"),
    (5987, "Algerian League 2"),
    (4802, "South African Premier Soccer League"),
    (4686, "Ecuadorian Serie A"),
    (4957, "Ecuadorian Serie B"),
    (5215, "Argentina Primera B Metropolitana"),
    (5523, "Argentina Torneo Federal A"),
    (4616, "Argentinian Primera B Nacional"),
    (5524, "Argentina Primera C"),
    (4497, "Colombian Liga DIMAYOR"),
    (4951, "Colombian Torneo DIMAYOR"),
    (4432, "Uruguayan Primera Division"),
    (5072, "Uruguayan Segunda Division"),
]


session = requests.Session()
session.headers.update({
    "User-Agent": "DrawOracle/1.1"
})


def api_get(endpoint, params):
    """Request TheSportsDB with retries and rate-limit handling."""

    url = f"{BASE_URL}/{endpoint}"

    for attempt in range(4):
        try:
            response = session.get(
                url,
                params=params,
                timeout=30
            )

            if response.status_code == 429:
                retry_after = response.headers.get(
                    "Retry-After", "60"
                )

                try:
                    wait = max(5, int(retry_after))
                except ValueError:
                    wait = 60

                print(
                    f"Rate limited. Waiting {wait} seconds..."
                )
                time.sleep(wait)
                continue

            if response.status_code >= 500:
                wait = 5 * (attempt + 1)
                print(
                    f"Server error. Retrying in {wait} seconds..."
                )
                time.sleep(wait)
                continue

            response.raise_for_status()
            return response.json()

        except (RequestException, ValueError) as error:
            print(f"API request error: {error}")

            if attempt < 3:
                wait = 5 * (attempt + 1)
                print(f"Retrying in {wait} seconds...")
                time.sleep(wait)

    print(f"Failed to retrieve {endpoint}.")
    return {}


def get_current_season(league_id):
    """Retrieve the current season recorded for a league."""

    data = api_get(
        "lookupleague.php",
        {"id": league_id}
    )

    leagues = data.get("leagues") or []

    if not leagues:
        return None

    return leagues[0].get("strCurrentSeason")


def is_current_season(season):
    """
    Reject seasons outside the current and next calendar year.

    Examples accepted in 2026:
    2026
    2026-2027
    2027
    """

    if not season:
        return False

    years = re.findall(r"\d{4}", str(season))

    if not years:
        return False

    current_year = datetime.now(timezone.utc).year

    acceptable_years = {
        str(current_year),
        str(current_year + 1)
    }

    return any(
        year in acceptable_years
        for year in years
    )


def get_season_events(league_id, season):
    """Retrieve available events for a specified season."""

    data = api_get(
        "eventsseason.php",
        {
            "id": league_id,
            "s": season
        }
    )

    return data.get("events") or []


def analyse_league(league_id, league_name):
    """Calculate a competition's historical draw rate."""

    print(f"\nAnalysing: {league_name}")

    season = get_current_season(league_id)

    if not season:
        print("  Current season unavailable.")
        return None

    print(f"  Season: {season}")

    if not is_current_season(season):
        print("  Excluded: outdated season.")
        return None

    time.sleep(REQUEST_DELAY)

    events = get_season_events(
        league_id,
        season
    )

    if not events:
        print("  No season events returned.")
        return None

    completed = 0
    draws = 0

    for event in events:
        home_score = event.get("intHomeScore")
        away_score = event.get("intAwayScore")

        if home_score is None or away_score is None:
            continue

        try:
            home_score = int(home_score)
            away_score = int(away_score)

        except (TypeError, ValueError):
            continue

        completed += 1

        if home_score == away_score:
            draws += 1

    print(f"  Events returned: {len(events)}")
    print(f"  Completed matches: {completed}")
    print(f"  Draws: {draws}")

    if completed < MINIMUM_MATCHES:
        print(
            f"  Excluded: fewer than "
            f"{MINIMUM_MATCHES} completed matches."
        )
        return None

    draw_rate = (draws / completed) * 100

    print(f"  Draw rate: {draw_rate:.1f}%")

    return {
        "league": league_name,
        "league_id": league_id,
        "season": season,
        "matches": completed,
        "draws": draws,
        "draw_rate": round(draw_rate, 2)
    }


def save_results(results):
    """Save the ranking as a CSV file."""

    filename = "draw_rates.csv"

    columns = [
        "league",
        "league_id",
        "season",
        "matches",
        "draws",
        "draw_rate"
    ]

    with open(
        filename,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns
        )

        writer.writeheader()
        writer.writerows(results)

    print(f"\nResults saved to {filename}")


def main():

    print("=" * 60)
    print("DRAWORACLE — CURRENT SEASON DRAW-RATE ANALYSIS")
    print("=" * 60)

    print(f"Competitions to analyse: {len(LEAGUES)}")
    print(f"Minimum completed matches: {MINIMUM_MATCHES}")
    print("Maximum free season results: 15 events")
    print("Outdated seasons: automatically excluded")

    results = []
    excluded = 0

    for number, (league_id, league_name) in enumerate(
        LEAGUES,
        start=1
    ):

        print(f"\n[{number}/{len(LEAGUES)}]")

        result = analyse_league(
            league_id,
            league_name
        )

        if result:
            results.append(result)
        else:
            excluded += 1

        if number < len(LEAGUES):
            time.sleep(REQUEST_DELAY)

    results.sort(
        key=lambda item: item["draw_rate"],
        reverse=True
    )

    print("\n" + "=" * 60)
    print("DRAW-RATE RANKING")
    print("=" * 60)

    if not results:
        print("No competitions qualified for ranking.")

    else:
        for position, item in enumerate(
            results,
            start=1
        ):

            print(
                f"{position:2}. {item['league']} | "
                f"{item['draw_rate']:.1f}% | "
                f"{item['draws']}/{item['matches']} draws | "
                f"Season: {item['season']}"
            )

    save_results(results)

    print("\n" + "=" * 60)
    print("ANALYSIS SUMMARY")
    print("=" * 60)

    print(f"Competitions checked: {len(LEAGUES)}")
    print(f"Competitions ranked: {len(results)}")
    print(f"Competitions excluded: {excluded}")

    print("\nDrawOracle analysis complete.")


if __name__ == "__main__":
    main()
