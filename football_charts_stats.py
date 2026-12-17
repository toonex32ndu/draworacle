
import os
import re
import sys
import time
import requests

from datetime import date
from collections import defaultdict


# ============================================================
# DRAWORACLE - FOOTBALL CHARTS STATISTICS MODULE
# ============================================================

API_KEY = os.getenv("FOOTBALL_CHARTS_API_KEY")

BASE_URL = "https://api.football-charts.com/api/v1"

REQUEST_TIMEOUT = 30
REQUEST_RETRIES = 3
RECENT_MATCH_LIMIT = 10

# Supported competitions verified by our API test.
LEAGUES = [
    ("English Premier League", "premier"),
    ("Spanish La Liga", "spain1"),
    ("Italian Serie A", "italy1"),
    ("Danish Superliga", "denmark1"),
    ("Danish 1st Division", "denmark2"),
    ("Slovenian 1. SNL", "slovenia1"),
    ("Irish Premier Division", "ireland1"),
    ("Irish First Division", "ireland2"),
    ("Saudi First Division", "saudi2"),
    ("Saudi Pro League", "saudi1"),
    ("South Korean K League 1", "korea1"),
    ("South Korean K League 2", "korea2"),
    ("Algerian Ligue 1", "algir1"),
]

SESSION = requests.Session()

SESSION.headers.update({
    "Authorization": f"Bearer {API_KEY}" if API_KEY else "",
    "Accept": "application/json",
    "User-Agent": "DrawOracle/1.0"
})

# In-memory cache: avoids requesting the same league twice
# during one execution of this Python program.
LEAGUE_CACHE = {}


# ============================================================
# API REQUEST
# ============================================================

def api_get(url, params=None):
    """Request API data with retries for temporary failures."""

    for attempt in range(1, REQUEST_RETRIES + 1):

        try:
            response = SESSION.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT
            )

            if response.status_code == 429:
                wait_time = min(10 * attempt, 30)
                print(
                    f"Rate limit reached. Waiting {wait_time} seconds..."
                )
                time.sleep(wait_time)
                continue

            response.raise_for_status()
            return response.json()

        except requests.RequestException as error:

            print(
                f"Request attempt {attempt}/{REQUEST_RETRIES} failed: "
                f"{error}"
            )

            if attempt < REQUEST_RETRIES:
                time.sleep(2 * attempt)

        except ValueError as error:

            print("Invalid JSON response:", error)
            return None

    return None


# ============================================================
# SCORE EXTRACTION
# ============================================================

def extract_score(score):
    """
    Extract valid full-time scores.

    Examples accepted:
        2:1
        0:0
        3-2

    Invalid or unfinished scores are excluded.
    """

    if not isinstance(score, str):
        return None

    match = re.fullmatch(
        r"\s*(\d+)\s*[:\-]\s*(\d+)\s*",
        score
    )

    if not match:
        return None

    home_goals = int(match.group(1))
    away_goals = int(match.group(2))

    return home_goals, away_goals


# ============================================================
# MATCH VALIDATION
# ============================================================

def validate_match(match):
    """Validate and standardise a completed match record."""

    if not isinstance(match, dict):
        return None

    home_team = match.get("homeTeam")
    away_team = match.get("awayTeam")

    if not home_team or not away_team:
        return None

    score = extract_score(match.get("score"))

    if score is None:
        return None

    match_date = match.get("date")

    if not match_date:
        return None

    try:
        parsed_date = date.fromisoformat(match_date)
    except (TypeError, ValueError):
        return None

    # Do not accept future-dated records as completed matches.
    if parsed_date > date.today():
        return None

    home_goals, away_goals = score

    return {
        "date": match_date,
        "home_team": home_team.strip(),
        "away_team": away_team.strip(),
        "home_goals": home_goals,
        "away_goals": away_goals,
        "score": f"{home_goals}:{away_goals}",
        "is_draw": home_goals == away_goals,
        "stage": match.get("stage", "unknown"),
        "match_id": match.get("id")
    }


# ============================================================
# RETRIEVE CURRENT SEASON
# ============================================================

def get_current_season(league_code):
    """Retrieve the current season from the league table endpoint."""

    url = f"{BASE_URL}/leagues/{league_code}/table/"

    data = api_get(url)

    if not isinstance(data, dict):
        return None

    return data.get("season")


# ============================================================
# RETRIEVE LEAGUE RESULTS
# ============================================================

def fetch_league_results(league_name, league_code):
    """
    Retrieve and validate current-season match results.

    Results are cached in memory for the current execution.
    """

    if league_code in LEAGUE_CACHE:
        print("Using cached results.")
        return LEAGUE_CACHE[league_code]

    print(f"\nRetrieving results for {league_name}...")

    season = get_current_season(league_code)

    if not season:
        print("Could not identify current season.")
        return None

    url = f"{BASE_URL}/leagues/{league_code}/results/"

    data = api_get(
        url,
        params={"season": season}
    )

    if not isinstance(data, dict):
        print("Could not retrieve league results.")
        return None

    records = data.get("matches", [])

    if not isinstance(records, list):
        print("Unexpected matches response format.")
        return None

    valid_matches = []

    for record in records:

        validated = validate_match(record)

        if validated:
            valid_matches.append(validated)

    valid_matches.sort(key=lambda item: item["date"])

    result = {
        "league": league_name,
        "league_code": league_code,
        "season": season,
        "api_records": len(records),
        "valid_matches": valid_matches,
        "valid_match_count": len(valid_matches)
    }

    LEAGUE_CACHE[league_code] = result

    print("Season:", season)
    print("API records:", len(records))
    print("Valid completed matches:", len(valid_matches))

    return result


# ============================================================
# LEAGUE STATISTICS
# ============================================================

def calculate_league_stats(matches):
    """Calculate overall league statistics."""

    total = len(matches)

    draws = sum(
        1 for match in matches if match["is_draw"]
    )

    home_wins = sum(
        1 for match in matches
        if match["home_goals"] > match["away_goals"]
    )

    away_wins = sum(
        1 for match in matches
        if match["away_goals"] > match["home_goals"]
    )

    if total == 0:
        return {
            "total_matches": 0,
            "draws": 0,
            "home_wins": 0,
            "away_wins": 0,
            "draw_rate": 0.0
        }

    return {
        "total_matches": total,
        "draws": draws,
        "home_wins": home_wins,
        "away_wins": away_wins,
        "draw_rate": round(draws / total, 4)
    }


# ============================================================
# TEAM STATISTICS
# ============================================================

def calculate_team_stats(matches):
    """
    Calculate each team's overall and recent draw statistics.

    Each match is counted once for each participating team.
    """

    team_matches = defaultdict(list)

    for match in matches:

        team_matches[match["home_team"]].append(match)
        team_matches[match["away_team"]].append(match)

    statistics = {}

    for team, games in team_matches.items():

        games.sort(key=lambda item: item["date"])

        total = len(games)

        draws = sum(
            1 for game in games if game["is_draw"]
        )

        recent_games = games[-RECENT_MATCH_LIMIT:]

        recent_draws = sum(
            1 for game in recent_games if game["is_draw"]
        )

        recent_total = len(recent_games)

        statistics[team] = {
            "matches": total,
            "draws": draws,
            "draw_rate": round(draws / total, 4) if total else 0.0,
            "recent_matches": recent_total,
            "recent_draws": recent_draws,
            "recent_draw_rate": (
                round(recent_draws / recent_total, 4)
                if recent_total else 0.0
            ),
            "last_match_date": games[-1]["date"] if games else None
        }

    return statistics


# ============================================================
# COMPLETE LEAGUE ANALYSIS
# ============================================================

def analyse_league(league_name, league_code):
    """Retrieve and calculate all statistics for one league."""

    result = fetch_league_results(
        league_name,
        league_code
    )

    if not result:
        return None

    matches = result["valid_matches"]

    league_stats = calculate_league_stats(matches)

    team_stats = calculate_team_stats(matches)

    return {
        "league": league_name,
        "league_code": league_code,
        "season": result["season"],
        "api_records": result["api_records"],
        "valid_matches": matches,
        "league_stats": league_stats,
        "team_stats": team_stats,
        "source": "Football Charts"
    }


# ============================================================
# RETRIEVE ALL SUPPORTED LEAGUES
# ============================================================

def get_football_charts_stats():
    """
    Main public function for DrawOracle.

    Returns a dictionary keyed by league code.
    Failed leagues are skipped without stopping other leagues.
    """

    if not API_KEY:
        raise RuntimeError(
            "FOOTBALL_CHARTS_API_KEY is missing. "
            "Configure it as a GitHub Actions secret."
        )

    all_statistics = {}

    print("\n" + "=" * 70)
    print("DRAWORACLE - FOOTBALL CHARTS STATISTICS ENGINE")
    print("=" * 70)

    print("Competitions:", len(LEAGUES))

    for index, (league_name, league_code) in enumerate(
        LEAGUES, start=1
    ):

        print(
            f"\n[{index}/{len(LEAGUES)}] "
            f"{league_name}"
        )

        try:
            result = analyse_league(
                league_name,
                league_code
            )

            if result:
                all_statistics[league_code] = result

                stats = result["league_stats"]

                print("Draws:", stats["draws"])
                print(
                    "Draw rate:",
                    f"{stats['draw_rate'] * 100:.2f}%"
                )

        except Exception as error:
            print("LEAGUE ANALYSIS ERROR:", error)

        # Small delay between competitions.
        time.sleep(0.25)

    print("\n" + "=" * 70)
    print("FOOTBALL CHARTS ANALYSIS COMPLETED")
    print("=" * 70)

    print("Successful leagues:", len(all_statistics))
    print("Failed leagues:", len(LEAGUES) - len(all_statistics))

    return all_statistics


# ============================================================
# HELPER FUNCTIONS FOR DRAWORACLE
# ============================================================

def get_league_stats(all_statistics, league_code):
    """Get statistics for one league."""

    league = all_statistics.get(league_code)

    if not league:
        return None

    return league["league_stats"]


def get_team_stats(all_statistics, league_code, team_name):
    """Get statistics for a team in a particular league."""

    league = all_statistics.get(league_code)

    if not league:
        return None

    team_statistics = league["team_stats"]

    # First try an exact match.
    if team_name in team_statistics:
        return team_statistics[team_name]

    # Then try a case-insensitive match.
    target = team_name.strip().casefold()

    for name, stats in team_statistics.items():

        if name.strip().casefold() == target:
            return stats

    return None


# ============================================================
# DISPLAY SUMMARY
# ============================================================

def print_summary(all_statistics):

    print("\n" + "=" * 90)
    print("DRAWORACLE - FOOTBALL CHARTS DRAW RATE SUMMARY")
    print("=" * 90)

    print(
        f"{'Competition':35} "
        f"{'Matches':>10} "
        f"{'Draws':>8} "
        f"{'Draw Rate':>12}"
    )

    print("-" * 90)

    ordered = sorted(
        all_statistics.values(),
        key=lambda item: item["league_stats"]["draw_rate"],
        reverse=True
    )

    for league in ordered:

        stats = league["league_stats"]

        print(
            f"{league['league'][:35]:35} "
            f"{stats['total_matches']:>10} "
            f"{stats['draws']:>8} "
            f"{stats['draw_rate'] * 100:>11.2f}%"
        )

    print("-" * 90)

    total_matches = sum(
        item["league_stats"]["total_matches"]
        for item in all_statistics.values()
    )

    total_draws = sum(
        item["league_stats"]["draws"]
        for item in all_statistics.values()
    )

    overall_rate = (
        total_draws / total_matches
        if total_matches else 0.0
    )

    print("TOTAL MATCHES:", total_matches)
    print("TOTAL DRAWS:", total_draws)
    print("COMBINED DRAW RATE:", f"{overall_rate * 100:.2f}%")

    print("=" * 90)

    print(
        "\nNote: These are descriptive current-season statistics, "
        "not guaranteed future match probabilities."
    )


# ============================================================
# MAIN PROGRAM
# ============================================================

def main():

    try:
        statistics = get_football_charts_stats()

        if not statistics:
            print("\nNo league statistics were retrieved.")
            sys.exit(1)

        print_summary(statistics)

    except RuntimeError as error:
        print("\nCONFIGURATION ERROR:", error)
        sys.exit(1)

    except KeyboardInterrupt:
        print("\nAnalysis cancelled.")
        sys.exit(1)


if __name__ == "__main__":
    main()
