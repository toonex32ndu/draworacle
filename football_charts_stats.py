
import os
import re
import sys
import time
import requests

from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from collections import defaultdict


# ============================================================
# DRAWORACLE - FOOTBALL CHARTS STATISTICS ENGINE
# ============================================================

API_KEY = os.getenv("FOOTBALL_CHARTS_API_KEY")
BASE_URL = "https://api.football-charts.com/api/v1"

REQUEST_TIMEOUT = 30
REQUEST_RETRIES = 5

# Minimum delay between API requests.
MIN_REQUEST_INTERVAL = 1.1

# Maximum wait between retries.
MAX_RETRY_WAIT = 120

RECENT_MATCH_LIMIT = 10

# ============================================================
# SUPPORTED LEAGUES
# ============================================================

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

# Competitions using calendar-year seasons.
CALENDAR_YEAR_LEAGUES = {
    "ireland1",
    "ireland2",
    "korea1",
    "korea2",
}

# ============================================================
# SESSION AND CACHE
# ============================================================

SESSION = requests.Session()

SESSION.headers.update({
    "Authorization": f"Bearer {API_KEY}" if API_KEY else "",
    "Accept": "application/json",
    "User-Agent": "DrawOracle/2.0"
})

LEAGUE_CACHE = {}

LAST_REQUEST_TIME = 0.0


# ============================================================
# REQUEST PACING
# ============================================================

def wait_before_request():
    """Maintain a minimum interval between API requests."""

    global LAST_REQUEST_TIME

    elapsed = time.monotonic() - LAST_REQUEST_TIME

    remaining = MIN_REQUEST_INTERVAL - elapsed

    if remaining > 0:
        time.sleep(remaining)

    LAST_REQUEST_TIME = time.monotonic()


# ============================================================
# RETRY-AFTER HANDLING
# ============================================================

def get_retry_after(response, attempt):
    """
    Read Retry-After from the server.

    Supports both:
    - Seconds
    - HTTP date values
    """

    header = response.headers.get("Retry-After")

    if header:
        try:
            return min(
                max(float(header), 1),
                MAX_RETRY_WAIT
            )
        except (ValueError, TypeError):
            try:
                retry_date = parsedate_to_datetime(header)

                if retry_date.tzinfo is None:
                    retry_date = retry_date.replace(
                        tzinfo=timezone.utc
                    )

                seconds = (
                    retry_date - datetime.now(timezone.utc)
                ).total_seconds()

                return min(
                    max(seconds, 1),
                    MAX_RETRY_WAIT
                )

            except (TypeError, ValueError, OverflowError):
                pass

    # Exponential backoff when the server gives no instruction.
    return min(
        15 * (2 ** (attempt - 1)),
        MAX_RETRY_WAIT
    )


# ============================================================
# API REQUEST ENGINE
# ============================================================

def api_get(url, params=None):
    """
    Retrieve API data with:
    - Request pacing
    - Exponential backoff
    - Retry-After support
    - Temporary server-error recovery
    """

    for attempt in range(1, REQUEST_RETRIES + 1):

        wait_before_request()

        try:
            response = SESSION.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT
            )

            if response.status_code == 429:

                wait_time = get_retry_after(
                    response,
                    attempt
                )

                print(
                    f"Rate limit reached. "
                    f"Attempt {attempt}/{REQUEST_RETRIES}. "
                    f"Waiting {wait_time:.0f} seconds..."
                )

                if attempt < REQUEST_RETRIES:
                    time.sleep(wait_time)

                continue

            if response.status_code in (500, 502, 503, 504):

                wait_time = min(
                    5 * (2 ** (attempt - 1)),
                    MAX_RETRY_WAIT
                )

                print(
                    f"Server error {response.status_code}. "
                    f"Waiting {wait_time} seconds..."
                )

                if attempt < REQUEST_RETRIES:
                    time.sleep(wait_time)

                continue

            response.raise_for_status()

            try:
                return response.json()

            except ValueError:
                print("Invalid JSON response received.")
                return None

        except requests.Timeout:

            print(
                f"Request timed out "
                f"({attempt}/{REQUEST_RETRIES})."
            )

        except requests.ConnectionError as error:

            print(
                f"Connection error "
                f"({attempt}/{REQUEST_RETRIES}): {error}"
            )

        except requests.HTTPError as error:

            print("HTTP error:", error)
            return None

        except requests.RequestException as error:

            print(
                f"Request error "
                f"({attempt}/{REQUEST_RETRIES}): {error}"
            )

            return None

        if attempt < REQUEST_RETRIES:

            wait_time = min(
                5 * (2 ** (attempt - 1)),
                MAX_RETRY_WAIT
            )

            print(
                f"Retrying in {wait_time} seconds..."
            )

            time.sleep(wait_time)

    print("API request failed after all retry attempts.")

    return None


# ============================================================
# SEASON DETECTION
# ============================================================

def fallback_season(league_code):
    """
    Estimate the current season format if the table
    endpoint is temporarily unavailable.

    The fallback is only a season-format estimate.
    Results must still be retrieved successfully.
    """

    current_year = date.today().year

    if league_code in CALENDAR_YEAR_LEAGUES:
        return str(current_year)

    return f"{current_year}-{current_year + 1}"


def extract_season(data):
    """Extract a season from the API response."""

    if not isinstance(data, dict):
        return None

    possible_fields = [
        "season",
        "current_season",
        "currentSeason"
    ]

    for field in possible_fields:

        value = data.get(field)

        if value is not None and str(value).strip():
            return str(value).strip()

    return None


def get_current_season(league_code):
    """Retrieve the season from the league table endpoint."""

    url = f"{BASE_URL}/leagues/{league_code}/table/"

    data = api_get(url)

    season = extract_season(data)

    if season:
        print("Season identified by league table:", season)
        return season

    # Do not abandon the league immediately.
    season = fallback_season(league_code)

    print(
        "League table season unavailable. "
        f"Trying season-format fallback: {season}"
    )

    return season


# ============================================================
# SCORE EXTRACTION
# ============================================================

def extract_score(score):
    """Extract valid full-time football scores."""

    if not isinstance(score, str):
        return None

    match = re.fullmatch(
        r"\s*(\d+)\s*[:\-]\s*(\d+)\s*",
        score
    )

    if not match:
        return None

    return (
        int(match.group(1)),
        int(match.group(2))
    )


# ============================================================
# MATCH VALIDATION
# ============================================================

def validate_match(match):
    """Validate and standardise completed match records."""

    if not isinstance(match, dict):
        return None

    home_team = match.get("homeTeam")
    away_team = match.get("awayTeam")

    if not isinstance(home_team, str):
        return None

    if not isinstance(away_team, str):
        return None

    if not home_team.strip() or not away_team.strip():
        return None

    score = extract_score(match.get("score"))

    if score is None:
        return None

    match_date = match.get("date")

    if not isinstance(match_date, str):
        return None

    try:
        parsed_date = date.fromisoformat(match_date)

    except ValueError:
        return None

    # Exclude future-dated matches.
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
# RETRIEVE LEAGUE RESULTS
# ============================================================

def fetch_league_results(league_name, league_code):
    """
    Retrieve and validate current-season match results.

    Successful results are cached to avoid duplicate requests.
    """

    if league_code in LEAGUE_CACHE:
        print("Using cached results.")
        return LEAGUE_CACHE[league_code]

    print(f"\nRetrieving results for {league_name}...")

    season = get_current_season(league_code)

    if not season:
        print("Could not identify a usable season.")
        return None

    url = f"{BASE_URL}/leagues/{league_code}/results/"

    data = api_get(
        url,
        params={"season": season}
    )

    if not isinstance(data, dict):

        print(
            "Could not retrieve results for season:",
            season
        )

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

    valid_matches.sort(
        key=lambda item: item["date"]
    )

    result = {
        "league": league_name,
        "league_code": league_code,
        "season": season,
        "api_records": len(records),
        "valid_matches": valid_matches,
        "valid_match_count": len(valid_matches)
    }

    # Cache successful API responses, including empty seasons.
    LEAGUE_CACHE[league_code] = result

    print("Season:", season)
    print("API records:", len(records))
    print("Valid completed matches:", len(valid_matches))

    if valid_matches:

        draws = sum(
            1 for match in valid_matches
            if match["is_draw"]
        )

        rate = draws / len(valid_matches) * 100

        print("Draws:", draws)
        print(f"Draw rate: {rate:.2f}%")

    return result


# ============================================================
# LEAGUE STATISTICS
# ============================================================

def calculate_league_stats(matches):
    """Calculate overall league statistics."""

    total = len(matches)

    draws = sum(
        1 for match in matches
        if match["is_draw"]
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
    """Calculate overall and recent draw statistics for teams."""

    team_matches = defaultdict(list)

    for match in matches:

        team_matches[match["home_team"]].append(match)
        team_matches[match["away_team"]].append(match)

    statistics = {}

    for team, games in team_matches.items():

        games.sort(
            key=lambda item: item["date"]
        )

        total = len(games)

        draws = sum(
            1 for game in games
            if game["is_draw"]
        )

        recent_games = games[-RECENT_MATCH_LIMIT:]

        recent_draws = sum(
            1 for game in recent_games
            if game["is_draw"]
        )

        recent_total = len(recent_games)

        statistics[team] = {
            "matches": total,
            "draws": draws,
            "draw_rate": (
                round(draws / total, 4)
                if total else 0.0
            ),
            "recent_matches": recent_total,
            "recent_draws": recent_draws,
            "recent_draw_rate": (
                round(recent_draws / recent_total, 4)
                if recent_total else 0.0
            ),
            "last_match_date": (
                games[-1]["date"] if games else None
            )
        }

    return statistics


# ============================================================
# COMPLETE LEAGUE ANALYSIS
# ============================================================

def analyse_league(league_name, league_code):
    """Retrieve and calculate statistics for one league."""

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

    Returns statistics keyed by league code.

    Failed leagues are skipped without stopping
    the remaining competitions.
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
    print("Request retries:", REQUEST_RETRIES)
    print("Minimum request interval:", MIN_REQUEST_INTERVAL)

    for index, (league_name, league_code) in enumerate(
        LEAGUES,
        start=1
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

                print("Provider: Football Charts")
                print("Successful league:", league_name)

                print(
                    "Completed matches:",
                    stats["total_matches"]
                )

                print("Draws:", stats["draws"])

                print(
                    "Draw rate:",
                    f"{stats['draw_rate'] * 100:.2f}%"
                )

            else:

                print(
                    "Football Charts data unavailable:",
                    league_name
                )

        except Exception as error:

            print(
                "LEAGUE ANALYSIS ERROR:",
                league_name,
                error
            )

        # Additional pause between competitions.
        time.sleep(0.5)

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

    if team_name in team_statistics:
        return team_statistics[team_name]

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

    print(
        "COMBINED DRAW RATE:",
        f"{overall_rate * 100:.2f}%"
    )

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
