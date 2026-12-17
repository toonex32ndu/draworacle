
import csv
import os
import re
import time
from datetime import datetime, timezone

import requests
from requests.exceptions import RequestException

try:
    from football_charts_stats import get_football_charts_stats
except ImportError:
    get_football_charts_stats = None


# ============================================================
# DRAWORACLE — 40-LEAGUE DRAW-RATE ANALYSIS
# FOOTBALL CHARTS + THESPORTSDB
# ============================================================

API_KEY = "123"
BASE_URL = f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"

MINIMUM_MATCHES = 8
REQUEST_DELAY = 2.2
MAX_RETRIES = 4

session = requests.Session()
session.headers.update({
    "User-Agent": "DrawOracle/2.0"
})


# ============================================================
# ALL 40 MONITORED LEAGUES
# ============================================================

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
    (4627, "Chilean Primera Division"),
    (5072, "Uruguayan Segunda Division"),
]


# ============================================================
# FOOTBALL CHARTS SUPPORTED LEAGUES
# 13 OF THE 40 MONITORED COMPETITIONS
# ============================================================

FOOTBALL_CHARTS_LEAGUES = {
    "English Premier League": "premier",
    "Spanish La Liga": "spain1",
    "Italian Serie A": "italy1",
    "Danish Superliga": "denmark1",
    "Danish 1st Division": "denmark2",
    "Slovenian 1. SNL": "slovenia1",
    "Irish Premier Division": "ireland1",
    "Irish First Division": "ireland2",
    "Saudi First Division League": "saudi2",
    "Saudi Pro League": "saudi1",
    "South Korean K League 1": "korea1",
    "South Korean K League 2": "korea2",
    "Algerian Ligue 1": "algir1",
}


# ============================================================
# FOOTBALL CHARTS DATA LOADING
# ============================================================

def load_football_charts():
    """Load Football Charts statistics once for this analysis."""

    print("\n" + "=" * 60)
    print("LOADING FOOTBALL CHARTS STATISTICS")
    print("=" * 60)

    if get_football_charts_stats is None:
        print("Football Charts module is unavailable.")
        print("TheSportsDB will be used.")
        return {}

    if not os.getenv("FOOTBALL_CHARTS_API_KEY"):
        print("FOOTBALL_CHARTS_API_KEY is missing.")
        print("TheSportsDB will be used.")
        return {}

    try:
        statistics = get_football_charts_stats()

        if not isinstance(statistics, dict):
            print("Unexpected Football Charts response.")
            return {}

        print(
            f"Football Charts data loaded for "
            f"{len(statistics)} league entries."
        )

        return statistics

    except Exception as error:
        print(
            "Football Charts unavailable. "
            "TheSportsDB will be used."
        )
        print(f"Reason: {error}")
        return {}


# ============================================================
# FOOTBALL CHARTS DRAW-RATE CALCULATION
# ============================================================

def analyse_football_charts(league_name, league_code, statistics):
    """
    Calculate draw rate from Football Charts completed matches.
    Returns None when sufficient valid records are unavailable.
    """

    league_data = statistics.get(league_code)

    if not isinstance(league_data, dict):
        return None

    matches = league_data.get("valid_matches") or []

    completed = 0
    draws = 0

    for match in matches:

        if not isinstance(match, dict):
            continue

        home_goals = match.get("home_goals")
        away_goals = match.get("away_goals")

        if home_goals is None or away_goals is None:
            continue

        try:
            home_goals = int(home_goals)
            away_goals = int(away_goals)
        except (TypeError, ValueError):
            continue

        completed += 1

        if home_goals == away_goals:
            draws += 1

    if completed < MINIMUM_MATCHES:
        return None

    season = league_data.get("season", "Current season")

    draw_rate = (draws / completed) * 100

    print("  Provider: Football Charts")
    print(f"  Season: {season}")
    print(f"  Completed matches: {completed}")
    print(f"  Draws: {draws}")
    print(f"  Draw rate: {draw_rate:.1f}%")

    return {
        "league": league_name,
        "league_id": "",
        "season": season,
        "matches": completed,
        "draws": draws,
        "draw_rate": round(draw_rate, 2),
        "provider": "Football Charts"
    }


# ============================================================
# THESPORTSDB API
# ============================================================

def api_get(endpoint, params):
    """Request TheSportsDB with retry and rate-limit handling."""

    url = f"{BASE_URL}/{endpoint}"

    for attempt in range(MAX_RETRIES):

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
                except (ValueError, TypeError):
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

            if attempt < MAX_RETRIES - 1:
                wait = 5 * (attempt + 1)
                print(f"Retrying in {wait} seconds...")
                time.sleep(wait)

    print(f"Failed to retrieve {endpoint}.")

    return {}


# ============================================================
# THESPORTSDB SEASON RETRIEVAL
# ============================================================

def get_current_season(league_id):

    data = api_get(
        "lookupleague.php",
        {"id": league_id}
    )

    leagues = data.get("leagues") or []

    if not leagues:
        return None

    return leagues[0].get("strCurrentSeason")


def is_current_season(season):
    """Reject seasons that do not include the current calendar year."""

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

    return any(year in acceptable_years for year in years)


def get_season_events(league_id, season):

    data = api_get(
        "eventsseason.php",
        {
            "id": league_id,
            "s": season
        }
    )

    return data.get("events") or []


# ============================================================
# THESPORTSDB DRAW-RATE CALCULATION
# ============================================================

def analyse_thesportsdb(league_id, league_name):

    print("  Trying TheSportsDB...")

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
    print("  Provider: TheSportsDB")

    return {
        "league": league_name,
        "league_id": league_id,
        "season": season,
        "matches": completed,
        "draws": draws,
        "draw_rate": round(draw_rate, 2),
        "provider": "TheSportsDB"
    }


# ============================================================
# COMBINED LEAGUE ANALYSIS
# ============================================================

def analyse_league(
    league_id,
    league_name,
    football_charts_data
):

    print(f"\nAnalysing: {league_name}")

    league_code = FOOTBALL_CHARTS_LEAGUES.get(
        league_name
    )

    # Try Football Charts for its 13 supported leagues.
    if league_code and football_charts_data:

        print("  Checking Football Charts...")

        result = analyse_football_charts(
            league_name,
            league_code,
            football_charts_data
        )

        if result:
            return result

        print(
            "  Football Charts data insufficient or unavailable."
        )
        print("  Switching to TheSportsDB.")

    else:
        if league_code:
            print("  Football Charts unavailable for this run.")

    # Use TheSportsDB for unsupported leagues or as fallback.
    return analyse_thesportsdb(
        league_id,
        league_name
    )


# ============================================================
# CSV EXPORT
# ============================================================

def save_results(results):

    filename = "draw_rates.csv"

    columns = [
        "league",
        "league_id",
        "season",
        "matches",
        "draws",
        "draw_rate",
        "provider"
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


# ============================================================
# MAIN PROGRAM
# ============================================================

def main():

    print("=" * 60)
    print("DRAWORACLE — 40-LEAGUE DRAW-RATE ANALYSIS")
    print("=" * 60)

    print(f"Competitions to analyse: {len(LEAGUES)}")
    print(f"Minimum completed matches: {MINIMUM_MATCHES}")
    print("Football Charts supported leagues: 13")
    print("TheSportsDB fallback: Enabled")
    print("Season validation: Enabled")

    football_charts_data = load_football_charts()

    results = []
    excluded = 0

    football_charts_count = 0
    thesportsdb_count = 0

    for number, (league_id, league_name) in enumerate(
        LEAGUES,
        start=1
    ):

        print(f"\n[{number}/{len(LEAGUES)}]")

        result = analyse_league(
            league_id,
            league_name,
            football_charts_data
        )

        if result:

            results.append(result)

            if result["provider"] == "Football Charts":
                football_charts_count += 1
            else:
                thesportsdb_count += 1

        else:
            excluded += 1

        if number < len(LEAGUES):
            time.sleep(REQUEST_DELAY)

    results.sort(
        key=lambda item: item["draw_rate"],
        reverse=True
    )

    # --------------------------------------------------------
    # RANKING
    # --------------------------------------------------------

    print("\n" + "=" * 60)
    print("40-LEAGUE DRAW-RATE RANKING")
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
                f"Season: {item['season']} | "
                f"Source: {item['provider']}"
            )

    save_results(results)

    # --------------------------------------------------------
    # SUMMARY
    # --------------------------------------------------------

    print("\n" + "=" * 60)
    print("ANALYSIS SUMMARY")
    print("=" * 60)

    print(f"Competitions checked: {len(LEAGUES)}")
    print(f"Competitions ranked: {len(results)}")
    print(f"Competitions excluded: {excluded}")

    print("\nSTATISTICS PROVIDERS")
    print("-" * 60)

    print(
        f"Football Charts leagues: {football_charts_count}"
    )

    print(
        f"TheSportsDB leagues: {thesportsdb_count}"
    )

    print(
        f"Total leagues with statistics: {len(results)}"
    )

    print("\nDrawOracle analysis complete.")


if __name__ == "__main__":
    main()
