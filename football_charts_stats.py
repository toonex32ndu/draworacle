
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

REQUEST_TIMEOUT = (4, 8)
REQUEST_RETRIES = 2
MIN_REQUEST_INTERVAL = 1.1
MAX_RETRY_WAIT = 5

MAX_RUNTIME_SECONDS = 180
RECENT_MATCH_LIMIT = 10

START_TIME = time.monotonic()
LAST_REQUEST_TIME = 0.0

# Global circuit breaker:
# Once HTTP 429 is received, no more Football Charts
# requests will be made during this execution.
RATE_LIMITED = False

SESSION = requests.Session()

SESSION.headers.update({
    "Authorization": f"Bearer {API_KEY}" if API_KEY else "",
    "Accept": "application/json",
    "User-Agent": "DrawOracle/3.1"
})

LEAGUE_CACHE = {}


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
    ("Saudi First Division League", "saudi2"),
    ("Saudi Pro League", "saudi1"),
    ("South Korean K League 1", "korea1"),
    ("South Korean K League 2", "korea2"),
    ("Algerian Ligue 1", "algir1"),
]

CALENDAR_YEAR_LEAGUES = {
    "ireland1",
    "ireland2",
    "korea1",
    "korea2",
}


# ============================================================
# EXECUTION TIME CONTROL
# ============================================================

def check_runtime():
    elapsed = time.monotonic() - START_TIME

    if elapsed >= MAX_RUNTIME_SECONDS:
        raise TimeoutError(
            "Maximum Football Charts execution time reached."
        )


def remaining_runtime():
    return max(
        0,
        MAX_RUNTIME_SECONDS - (
            time.monotonic() - START_TIME
        )
    )


# ============================================================
# REQUEST PACING
# ============================================================

def wait_before_request():

    global LAST_REQUEST_TIME

    check_runtime()

    elapsed = time.monotonic() - LAST_REQUEST_TIME
    remaining = MIN_REQUEST_INTERVAL - elapsed

    if remaining > 0:
        time.sleep(min(remaining, remaining_runtime()))

    check_runtime()

    LAST_REQUEST_TIME = time.monotonic()


# ============================================================
# RETRY-AFTER INFORMATION
# ============================================================

def get_retry_after(response):

    header = response.headers.get("Retry-After")

    if not header:
        return None

    try:
        return max(0, float(header))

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

            return max(0, seconds)

        except (TypeError, ValueError, OverflowError):
            return None


def print_rate_limit_information(response):

    print("\nFOOTBALL CHARTS RATE LIMIT INFORMATION")
    print("--------------------------------------")
    print("HTTP status:", response.status_code)

    retry_after = get_retry_after(response)

    if retry_after is not None:
        print("Retry-After:", retry_after, "seconds")

    useful_headers = (
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
        "RateLimit-Limit",
        "RateLimit-Remaining",
        "RateLimit-Reset",
    )

    for header in useful_headers:

        value = response.headers.get(header)

        if value is not None:
            print(f"{header}: {value}")

    try:
        data = response.json()

        if isinstance(data, dict):
            message = (
                data.get("message")
                or data.get("error")
                or data.get("detail")
            )

            if message:
                print("API message:", str(message)[:300])

    except ValueError:
        pass


# ============================================================
# API REQUEST ENGINE
# ============================================================

def api_get(url, params=None):

    global RATE_LIMITED

    if RATE_LIMITED:
        print(
            "Football Charts requests disabled for this run "
            "because the API rate limit was reached."
        )
        return None

    for attempt in range(1, REQUEST_RETRIES + 1):

        check_runtime()

        if RATE_LIMITED:
            return None

        wait_before_request()

        remaining = remaining_runtime()

        if remaining <= 0:
            raise TimeoutError(
                "Maximum execution time reached."
            )

        timeout = (
            max(1, min(REQUEST_TIMEOUT[0], remaining)),
            max(1, min(REQUEST_TIMEOUT[1], remaining))
        )

        try:

            response = SESSION.get(
                url,
                params=params,
                timeout=timeout
            )

            # GLOBAL RATE-LIMIT CIRCUIT BREAKER
            if response.status_code == 429:

                RATE_LIMITED = True

                print(
                    "\nFootball Charts returned HTTP 429."
                )

                print_rate_limit_information(response)

                print(
                    "\nCircuit breaker activated. "
                    "No further Football Charts requests "
                    "will be made during this run."
                )

                return None

            if response.status_code in (
                500, 502, 503, 504
            ):

                print(
                    f"Server error {response.status_code}; "
                    f"attempt {attempt}/{REQUEST_RETRIES}."
                )

                if attempt < REQUEST_RETRIES:
                    time.sleep(
                        min(2, remaining_runtime())
                    )
                    continue

                return None

            response.raise_for_status()

            try:
                return response.json()

            except ValueError:
                print("Invalid JSON response.")
                return None

        except requests.Timeout:

            print(
                f"Request timeout "
                f"({attempt}/{REQUEST_RETRIES})."
            )

        except requests.ConnectionError as error:

            print("Connection error:", error)

        except requests.HTTPError as error:

            print("HTTP error:", error)
            return None

        except requests.RequestException as error:

            print("Request error:", error)
            return None

        if attempt < REQUEST_RETRIES:

            wait_time = min(2, remaining_runtime())

            print(
                f"Retrying in {wait_time:.0f} seconds..."
            )

            time.sleep(wait_time)

    print("Request abandoned after maximum attempts.")
    return None


# ============================================================
# SEASON DETECTION
# ============================================================

def fallback_season(league_code):

    current_year = date.today().year

    if league_code in CALENDAR_YEAR_LEAGUES:
        return str(current_year)

    return f"{current_year}-{current_year + 1}"


def extract_season(data):

    if not isinstance(data, dict):
        return None

    for field in (
        "season",
        "current_season",
        "currentSeason"
    ):

        value = data.get(field)

        if value is not None and str(value).strip():
            return str(value).strip()

    return None


def get_current_season(league_code):

    if RATE_LIMITED:
        return None

    url = (
        f"{BASE_URL}/leagues/"
        f"{league_code}/table/"
    )

    data = api_get(url)

    # Do not make another request after HTTP 429.
    if RATE_LIMITED:
        return None

    season = extract_season(data)

    if season:
        print("Season identified:", season)
        return season

    season = fallback_season(league_code)

    print("Using season-format fallback:", season)

    return season


# ============================================================
# SCORE EXTRACTION
# ============================================================

def extract_score(score):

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
        parsed_date = date.fromisoformat(
            match_date[:10]
        )

    except ValueError:
        return None

    if parsed_date > date.today():
        return None

    home_goals, away_goals = score

    return {
        "date": match_date[:10],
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

    if league_code in LEAGUE_CACHE:
        return LEAGUE_CACHE[league_code]

    if RATE_LIMITED:
        return None

    check_runtime()

    print(
        f"\nRetrieving results for {league_name}..."
    )

    season = get_current_season(league_code)

    if RATE_LIMITED:
        print(
            "Skipping results request because "
            "Football Charts is rate-limited."
        )
        return None

    if not season:
        print("Could not identify a usable season.")
        return None

    url = (
        f"{BASE_URL}/leagues/"
        f"{league_code}/results/"
    )

    data = api_get(
        url,
        params={"season": season}
    )

    if RATE_LIMITED:
        return None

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

    return {
        "total_matches": total,
        "draws": draws,
        "home_wins": home_wins,
        "away_wins": away_wins,
        "draw_rate": (
            round(draws / total, 4)
            if total else 0.0
        )
    }


# ============================================================
# TEAM STATISTICS
# ============================================================

def calculate_team_stats(matches):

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

    result = fetch_league_results(
        league_name,
        league_code
    )

    if not result:
        return None

    matches = result["valid_matches"]

    return {
        "league": league_name,
        "league_code": league_code,
        "season": result["season"],
        "api_records": result["api_records"],
        "valid_matches": matches,
        "league_stats": calculate_league_stats(matches),
        "team_stats": calculate_team_stats(matches),
        "source": "Football Charts"
    }


# ============================================================
# RETRIEVE ALL SUPPORTED LEAGUES
# ============================================================

def get_football_charts_stats():

    global RATE_LIMITED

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
    print("Request timeout:", REQUEST_TIMEOUT)
    print("Maximum attempts:", REQUEST_RETRIES)
    print("Maximum runtime:", MAX_RUNTIME_SECONDS, "seconds")

    for index, (league_name, league_code) in enumerate(
        LEAGUES,
        start=1
    ):

        if RATE_LIMITED:
            print(
                "\nStopping remaining leagues: "
                "Football Charts rate limit reached."
            )
            break

        if remaining_runtime() <= 0:
            print(
                "\nMaximum runtime reached. "
                "Stopping analysis."
            )
            break

        print(
            f"\n[{index}/{len(LEAGUES)}] {league_name}"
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
                print("Completed matches:", stats["total_matches"])
                print("Draws:", stats["draws"])

                print(
                    "Draw rate:",
                    f"{stats['draw_rate'] * 100:.2f}%"
                )

            else:
                print(
                    "Football Charts unavailable:",
                    league_name
                )

        except TimeoutError as error:

            print("\nEXECUTION TIME LIMIT:", error)
            break

        except Exception as error:

            print(
                "LEAGUE ANALYSIS ERROR:",
                league_name,
                error
            )

        if RATE_LIMITED:
            print(
                "\nCircuit breaker active. "
                "No more API requests will be attempted."
            )
            break

        if remaining_runtime() > 0:
            time.sleep(
                min(0.5, remaining_runtime())
            )

    print("\n" + "=" * 70)
    print("FOOTBALL CHARTS ANALYSIS COMPLETED")
    print("=" * 70)

    print("Successful leagues:", len(all_statistics))
    print(
        "Failed or skipped leagues:",
        len(LEAGUES) - len(all_statistics)
    )

    print(
        "Execution time:",
        round(time.monotonic() - START_TIME, 2),
        "seconds"
    )

    if RATE_LIMITED:
        print(
            "\nSTATUS: Football Charts rate-limited."
        )
        print(
            "DrawOracle should use its configured "
            "TheSportsDB fallback."
        )

    return all_statistics


# ============================================================
# HELPER FUNCTIONS FOR DRAWORACLE
# ============================================================

def get_league_stats(all_statistics, league_code):

    league = all_statistics.get(league_code)

    if not league:
        return None

    return league["league_stats"]


def get_team_stats(all_statistics, league_code, team_name):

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

            if RATE_LIMITED:
                print(
                    "This is an API availability issue, "
                    "not a confirmed programming error."
                )
                print(
                    "TheSportsDB fallback should be used "
                    "by the main DrawOracle application."
                )

                # Graceful completion for an API rate limit.
                return

            sys.exit(1)

        print_summary(statistics)

    except RuntimeError as error:

        print("\nCONFIGURATION ERROR:", error)
        sys.exit(1)

    except TimeoutError as error:

        print("\nEXECUTION TIME ERROR:", error)
        sys.exit(1)

    except KeyboardInterrupt:

        print("\nAnalysis cancelled.")
        sys.exit(1)

    finally:
        SESSION.close()


if __name__ == "__main__":
    main()
