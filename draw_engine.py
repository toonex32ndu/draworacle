
import math
import time
import requests

from datetime import datetime, timezone
from requests.exceptions import RequestException


# ============================================================
# DRAWORACLE - 40-LEAGUE FOOTBALL DRAW PREDICTION ENGINE
# ============================================================

API_KEY = "123"

BASE_URL = (
    f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"
)

DAYS_AHEAD = 4
MAX_PREDICTIONS = 10
MINIMUM_PASSED_CONDITIONS = 4

REQUEST_TIMEOUT = 20
REQUEST_DELAY = 2
MAX_RETRIES = 4

session = requests.Session()

last_request_time = 0

team_id_cache = {}
team_stats_cache = {}


# ============================================================
# 40 VERIFIED COMPETITIONS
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
# OBSERVED DRAW RATES FROM THE LATEST 40-LEAGUE ANALYSIS
# These are preliminary sample rates, not match probabilities.
# ============================================================

LEAGUE_RATE = {
    "English Premier League": 0.200,
    "Spanish La Liga": 0.400,
    "Italian Serie A": 0.067,
    "Danish Superliga": 0.333,
    "Danish 1st Division": 0.267,
    "Danish 2nd Division": 0.200,
    "Denmark 3rd Division": 0.333,
    "Montenegro First League": 0.333,
    "Montenegro Second League": 0.133,
    "Slovenian 1. SNL": 0.333,
    "Slovenian 2. SNL": 0.133,
    "Tunisian Ligue 1": 0.200,
    "Chilean Primera B": 0.333,
    "Ukrainian Premier League": 0.214,
    "Ukrainian First League": 0.533,
    "Irish Premier Division": 0.467,
    "Irish First Division": 0.267,
    "Iranian Azadegan League": 0.533,
    "Iranian Persian Gulf Pro League": 0.400,
    "Saudi First Division League": 0.400,
    "Saudi Pro League": 0.133,
    "South Korean K League 1": 0.533,
    "South Korean K League 2": 0.200,
    "South Korean K3 League": 0.333,
    "Bahrain Premier League": 0.267,
    "Kenyan Premier League": 0.417,
    "Nigerian NPFL": 0.333,
    "Algerian Ligue 1": 0.267,
    "Algerian League 2": 0.400,
    "South African Premier Soccer League": 0.467,
    "Ecuadorian Serie A": 0.467,
    "Ecuadorian Serie B": 0.267,
    "Argentina Primera B Metropolitana": 0.267,
    "Argentina Torneo Federal A": 0.267,
    "Argentinian Primera B Nacional": 0.400,
    "Argentina Primera C": 0.067,
    "Colombian Liga DIMAYOR": 0.400,
    "Colombian Torneo DIMAYOR": 0.200,
    "Chilean Primera Division": 0.267,
    "Uruguayan Segunda Division": 0.600,
}


# ============================================================
# API REQUEST HANDLER
# ============================================================

def api_request(endpoint, params=None):

    global last_request_time

    url = f"{BASE_URL}/{endpoint}"

    for attempt in range(1, MAX_RETRIES + 1):

        elapsed = time.time() - last_request_time

        if elapsed < REQUEST_DELAY:
            time.sleep(REQUEST_DELAY - elapsed)

        try:
            response = session.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT
            )

            last_request_time = time.time()

            if response.status_code == 429:

                retry_after = response.headers.get(
                    "Retry-After"
                )

                try:
                    wait_time = int(retry_after)
                except (TypeError, ValueError):
                    wait_time = 120

                print(
                    f"API rate limit. Waiting "
                    f"{wait_time} seconds..."
                )

                time.sleep(wait_time)
                continue

            if response.status_code >= 500:

                wait_time = 15 * attempt

                print(
                    f"API server error. Retry "
                    f"{attempt}/{MAX_RETRIES} "
                    f"in {wait_time} seconds."
                )

                time.sleep(wait_time)
                continue

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):
                return {}

            return data

        except (RequestException, ValueError) as error:

            print(
                f"API request failed "
                f"({attempt}/{MAX_RETRIES}): {error}"
            )

            if attempt < MAX_RETRIES:
                time.sleep(10 * attempt)

    print(f"Unable to retrieve {endpoint}.")
    return {}


# ============================================================
# POISSON PROBABILITY
# ============================================================

def poisson_p(k, lam):

    return (
        math.exp(-lam)
        * (lam ** k)
        / math.factorial(k)
    )


# ============================================================
# FIND TEAM ID
# ============================================================

def get_team_id(team):

    if team in team_id_cache:
        return team_id_cache[team]

    data = api_request(
        "searchteams.php",
        {"t": team}
    )

    teams = data.get("teams") or []

    if not isinstance(teams, list):
        return None

    selected_team = None

    for item in teams:

        if not isinstance(item, dict):
            continue

        if (
            item.get("strTeam", "").strip().casefold()
            == team.strip().casefold()
        ):
            selected_team = item
            break

    if selected_team is None and len(teams) == 1:
        selected_team = teams[0]

    if not selected_team:
        print(f"Team ID not found: {team}")
        return None

    team_id = selected_team.get("idTeam")

    if not team_id:
        return None

    team_id_cache[team] = team_id

    print(f"Found team ID for {team}: {team_id}")

    return team_id


# ============================================================
# RECENT TEAM STATISTICS
# ============================================================

def get_stats(team):

    if team in team_stats_cache:
        return team_stats_cache[team]

    team_id = get_team_id(team)

    if not team_id:
        return None

    data = api_request(
        "eventslast.php",
        {"id": team_id}
    )

    events = data.get("results") or data.get("events") or []

    if not isinstance(events, list) or not events:
        print(f"No recent match records found for {team}")
        return None

    goals = []
    draws = 0
    wins = 0
    games = 0

    for event in events:

        if not isinstance(event, dict):
            continue

        try:
            home_goals = int(event["intHomeScore"])
            away_goals = int(event["intAwayScore"])

            home_team = (
                event.get("strHomeTeam", "")
                .strip()
                .casefold()
            )

            is_home = (
                home_team == team.strip().casefold()
            )

            if is_home:
                team_goals = home_goals
                opponent_goals = away_goals
            else:
                team_goals = away_goals
                opponent_goals = home_goals

            goals.append(team_goals)
            games += 1

            if team_goals == opponent_goals:
                draws += 1

            elif team_goals > opponent_goals:
                wins += 1

            if games >= 5:
                break

        except (KeyError, TypeError, ValueError):
            continue

    if games == 0:
        print(f"Insufficient statistics for {team}")
        return None

    stats = {
        "avg": sum(goals) / len(goals),
        "draw": draws / games,
        "win": wins / games,
    }

    team_stats_cache[team] = stats

    return stats


# ============================================================
# DRAW SCREENING MODEL
# ============================================================

def screen(home_stats, away_stats, rate):

    home_xg = max(
        0.4,
        min(home_stats["avg"] * 1.1, 2.5)
    )

    away_xg = max(
        0.4,
        min(away_stats["avg"] * 0.95, 2.5)
    )

    poisson_draw = sum(
        poisson_p(i, home_xg)
        * poisson_p(i, away_xg)
        for i in range(5)
    )

    elo_difference = (
        abs(
            home_stats["win"] - away_stats["win"]
        ) * 400
        + abs(home_xg - away_xg) * 50
    )

    z = (
        -1.2
        + 2.1 * rate
        + 1.4 * (
            (home_stats["draw"] + away_stats["draw"]) / 2
        )
        + 0.45
        - 0.008 * elo_difference
        - 0.35 * abs(home_xg - away_xg)
    )

    logistic_score = 1 / (1 + math.exp(-z))

    final_score = (
        0.5 * poisson_draw
        + 0.5 * logistic_score
    ) * 100

    passed = sum([
        rate >= 0.24,
        poisson_draw >= 0.25,
        elo_difference < 75,
        final_score >= 34
    ])

    return final_score, passed, elo_difference


# ============================================================
# RETRIEVE FIXTURES FROM ALL 40 LEAGUES
# ============================================================

def get_fixtures():

    fixtures = []

    today = datetime.now(timezone.utc).date()

    # Analyse leagues with higher observed draw rates first.
    ordered_leagues = sorted(
        LEAGUES,
        key=lambda item: LEAGUE_RATE.get(item[1], 0),
        reverse=True
    )

    print(
        f"Retrieving fixtures from "
        f"{len(ordered_leagues)} competitions..."
    )

    for number, (league_id, league_name) in enumerate(
        ordered_leagues, 1
    ):

        print(
            f"\n[{number}/{len(ordered_leagues)}] "
            f"{league_name}"
        )

        data = api_request(
            "eventsnextleague.php",
            {"id": league_id}
        )

        events = data.get("events") or []

        if not isinstance(events, list):
            print("Unexpected fixture response.")
            continue

        league_count = 0

        for event in events:

            if not isinstance(event, dict):
                continue

            try:
                match_date = datetime.strptime(
                    event.get("dateEvent", ""),
                    "%Y-%m-%d"
                ).date()

                days_until_match = (
                    match_date - today
                ).days

                if not 0 <= days_until_match <= DAYS_AHEAD:
                    continue

                home = event.get("strHomeTeam")
                away = event.get("strAwayTeam")

                if not home or not away:
                    continue

                fixtures.append({
                    "match": f"{home} vs {away}",
                    "league": league_name,
                    "home": home,
                    "away": away,
                    "date": event.get("dateEvent", ""),
                    "league_rate": LEAGUE_RATE.get(
                        league_name, 0
                    )
                })

                league_count += 1

            except (ValueError, TypeError):
                continue

        print(f"Upcoming fixtures found: {league_count}")

    # Remove duplicate fixtures.
    unique_fixtures = {}
    
    for fixture in fixtures:
        key = (
            fixture["league"],
            fixture["home"],
            fixture["away"],
            fixture["date"]
        )

        unique_fixtures[key] = fixture

    fixtures = list(unique_fixtures.values())

    print(
        f"\nTotal unique upcoming fixtures: {len(fixtures)}"
    )

    return fixtures


# ============================================================
# GENERATE TOP DRAW PREDICTIONS
# ============================================================

def generate_predictions():

    print("\n" + "=" * 55)
    print("DRAWORACLE - 40-LEAGUE PREDICTION ENGINE")
    print("=" * 55)

    fixtures = get_fixtures()

    results = []

    print("\nStarting fixture analysis...")

    for number, fixture in enumerate(fixtures, 1):

        print(
            f"\nAnalysing [{number}/{len(fixtures)}]: "
            f"{fixture['match']}"
        )

        home_stats = get_stats(fixture["home"])
        away_stats = get_stats(fixture["away"])

        if not home_stats or not away_stats:
            print("Skipping: incomplete team statistics.")
            continue

        rate = fixture["league_rate"]

        final, passed, elo = screen(
            home_stats,
            away_stats,
            rate
        )

        print(f"League draw rate: {rate * 100:.1f}%")
        print(f"Screening score: {final:.1f}%")
        print(f"Conditions passed: {passed}/4")

        if passed == MINIMUM_PASSED_CONDITIONS:

            results.append({
                "match": fixture["match"],
                "league": fixture["league"],
                "date": fixture["date"],
                "score": final,
                "elo_difference": elo,
                "league_draw_rate": rate * 100
            })

    results.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    top = results[:MAX_PREDICTIONS]

    print("\n" + "=" * 55)
    print("DRAWORACLE FINAL REPORT")
    print("=" * 55)

    print(f"Competitions monitored: {len(LEAGUES)}")
    print(f"Fixtures examined: {len(fixtures)}")
    print(f"Qualifying matches: {len(results)}")
    print(f"Selected matches: {len(top)}")

    return top


# ============================================================
# LOCAL TEST
# ============================================================

if __name__ == "__main__":

    predictions = generate_predictions()

    print("\nDRAWORACLE TOP PREDICTIONS")

    if not predictions:
        print("No fixtures passed all four conditions.")

    for number, prediction in enumerate(predictions, 1):

        print(
            f"{number}. {prediction['match']} | "
            f"{prediction['league']} | "
            f"{prediction['date']} | "
            f"Score: {prediction['score']:.1f}%"
        )
