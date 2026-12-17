
import math
import time
import requests

from datetime import datetime, timezone
from requests.exceptions import RequestException


# ============================================================
# DRAWORACLE - 40 LEAGUE PREDICTION ENGINE
# ============================================================

API_KEY = "123"

BASE_URL = (
    f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"
)

DAYS_AHEAD = 4
MAX_PREDICTIONS = 10
MINIMUM_PASSED_CONDITIONS = 4
RECENT_MATCH_LIMIT = 5
MIN_TEAM_MATCHES = 3
SEASON_FALLBACK_ENABLED = True

REQUEST_TIMEOUT = 25
REQUEST_DELAY = 2
MAX_RETRIES = 4

session = requests.Session()

last_request_time = 0

team_id_cache = {}
team_stats_cache = {}
league_season_cache = {}
league_current_season_cache = {}


# ============================================================
# 40 VERIFIED LEAGUES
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
# PRELIMINARY LEAGUE DRAW RATES
# Based on the latest draw_rates.py analysis.
# These are sample statistics, not match probabilities.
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
                    wait_time = max(5, int(retry_after))
                except (TypeError, ValueError):
                    wait_time = 120

                print(
                    f"API rate limit reached. "
                    f"Waiting {wait_time} seconds..."
                )

                time.sleep(wait_time)
                continue

            if response.status_code >= 500:

                wait_time = 10 * attempt

                print(
                    f"API server error. "
                    f"Retry {attempt}/{MAX_RETRIES} "
                    f"in {wait_time} seconds."
                )

                time.sleep(wait_time)
                continue

            response.raise_for_status()

            data = response.json()

            if isinstance(data, dict):
                return data

            return {}

        except (RequestException, ValueError) as error:

            print(
                f"Request error for {endpoint}: {error}"
            )

            if attempt < MAX_RETRIES:
                time.sleep(5 * attempt)

    print(f"Could not retrieve endpoint: {endpoint}")

    return {}


# ============================================================
# SAFE SCORE CONVERSION
# ============================================================

def to_number(value):

    try:
        if value is None or str(value).strip() == "":
            return None

        return int(value)

    except (TypeError, ValueError):
        return None


# ============================================================
# TEAM NAME NORMALISATION
# ============================================================

def normalise_name(name):

    return " ".join(
        str(name or "").strip().casefold().split()
    )


def team_names_match(requested_name, api_team):

    requested = normalise_name(requested_name)

    official = normalise_name(
        api_team.get("strTeam")
    )

    if requested == official:
        return True

    alternate = api_team.get("strTeamAlternate") or ""

    alternatives = [
        normalise_name(name)
        for name in alternate.split(",")
    ]

    return requested in alternatives


# ============================================================
# FIND TEAM ID
# ============================================================

def get_team_id(team):

    cache_key = normalise_name(team)

    if cache_key in team_id_cache:
        return team_id_cache[cache_key]

    data = api_request(
        "searchteams.php",
        {"t": team}
    )

    teams = data.get("teams") or []

    if not isinstance(teams, list):
        return None

    selected_team = None

    # Prefer exact official or alternate-name matches.
    for item in teams:

        if not isinstance(item, dict):
            continue

        if team_names_match(team, item):
            selected_team = item
            break

    # Only use a single result if the API returned
    # exactly one possible team.
    if selected_team is None and len(teams) == 1:
        selected_team = teams[0]

    if not selected_team:

        print(
            f"Team ID not found for: {team}"
        )

        return None

    team_id = selected_team.get("idTeam")

    if not team_id:
        return None

    team_id_cache[cache_key] = str(team_id)

    print(
        f"Found team ID for {team}: {team_id}"
    )

    return str(team_id)


# ============================================================
# LEAGUE SEASON DATA
# ============================================================

def get_current_season(league_id, league_name):

    league_key = str(league_id)

    if league_key in league_current_season_cache:
        return league_current_season_cache[league_key]

    data = api_request(
        "lookupleague.php",
        {"id": league_id}
    )

    leagues = data.get("leagues") or []

    if not isinstance(leagues, list) or not leagues:
        print(
            f"Could not identify current season for "
            f"{league_name}."
        )
        league_current_season_cache[league_key] = None
        return None

    current_season = leagues[0].get("strCurrentSeason")

    if not current_season:
        print(
            f"Current season is missing for {league_name}."
        )
        league_current_season_cache[league_key] = None
        return None

    current_season = str(current_season).strip()
    league_current_season_cache[league_key] = current_season

    print(
        f"Current season for {league_name}: {current_season}"
    )

    return current_season


def get_previous_season(current_season):

    season = str(current_season).strip()

    # Example: 2026-2027 becomes 2025-2026.
    if "-" in season:
        parts = season.split("-")

        if len(parts) == 2 and all(
            part.isdigit() for part in parts
        ):
            start_year = int(parts[0])
            end_year = int(parts[1])

            return (
                f"{start_year - 1}-"
                f"{end_year - 1}"
            )

    # Example: 2026 becomes 2025.
    if season.isdigit() and len(season) == 4:
        return str(int(season) - 1)

    return None


def get_league_season_events(league_id, league_name, season):

    cache_key = (str(league_id), str(season))

    if cache_key in league_season_cache:
        return league_season_cache[cache_key]

    data = api_request(
        "eventsseason.php",
        {
            "id": league_id,
            "s": season
        }
    )

    events = data.get("events") or []

    if not isinstance(events, list):
        events = []

    league_season_cache[cache_key] = events

    print(
        f"Season records retrieved for {league_name} "
        f"({season}): {len(events)}"
    )

    return events


def get_team_season_matches(
    team,
    team_id,
    league_id,
    league_name
):

    current_season = get_current_season(
        league_id,
        league_name
    )

    if not current_season:
        return []

    events = get_league_season_events(
        league_id,
        league_name,
        current_season
    )

    matches = extract_team_matches(
        events,
        team,
        team_id
    )

    # The free API limits season schedules to 15 records.
    # If the current-season sample is too small, add the
    # previous season once, then retain the latest five games.
    if (
        len(matches) < MIN_TEAM_MATCHES
        and SEASON_FALLBACK_ENABLED
    ):

        previous_season = get_previous_season(
            current_season
        )

        if previous_season:
            previous_events = get_league_season_events(
                league_id,
                league_name,
                previous_season
            )

            previous_matches = extract_team_matches(
                previous_events,
                team,
                team_id
            )

            matches.extend(previous_matches)

    # Remove duplicate events using event ID where possible.
    unique = {}

    for match in matches:
        key = (
            match.get("event_id")
            or (
                match["date"],
                match["home"],
                match["away"]
            )
        )
        unique[key] = match

    matches = list(unique.values())

    matches.sort(
        key=lambda item: item["date"],
        reverse=True
    )

    return matches


# ============================================================
# EXTRACT COMPLETED MATCHES FOR ONE TEAM
# ============================================================

def extract_team_matches(events, team, team_id):

    if not isinstance(events, list):
        return []

    team_id = str(team_id or "")
    requested_name = normalise_name(team)
    today = datetime.now(timezone.utc).date()

    valid_matches = []

    unfinished_statuses = {
        "not started",
        "scheduled",
        "postponed",
        "cancelled",
        "canceled",
        "abandoned",
        "live",
        "in progress",
        "1h",
        "2h",
        "ht",
        "half time",
        "extra time",
        "penalties"
    }

    for event in events:

        if not isinstance(event, dict):
            continue

        home_score = to_number(
            event.get("intHomeScore")
        )

        away_score = to_number(
            event.get("intAwayScore")
        )

        if home_score is None or away_score is None:
            continue

        date_text = str(
            event.get("dateEvent") or ""
        ).strip()

        try:
            match_date = datetime.strptime(
                date_text,
                "%Y-%m-%d"
            ).date()
        except ValueError:
            continue

        # Never use a future fixture as a completed result.
        if match_date > today:
            continue

        status = str(
            event.get("strStatus") or ""
        ).strip().casefold()

        if status in unfinished_statuses:
            continue

        home_id = str(event.get("idHomeTeam") or "")
        away_id = str(event.get("idAwayTeam") or "")

        home_name = str(
            event.get("strHomeTeam") or ""
        )

        away_name = str(
            event.get("strAwayTeam") or ""
        )

        if team_id and home_id == team_id:
            team_goals = home_score
            opponent_goals = away_score

        elif team_id and away_id == team_id:
            team_goals = away_score
            opponent_goals = home_score

        else:
            # Name fallback is used only when the API does not
            # provide a matching team ID.
            if (
                not home_id
                and normalise_name(home_name) == requested_name
            ):
                team_goals = home_score
                opponent_goals = away_score

            elif (
                not away_id
                and normalise_name(away_name) == requested_name
            ):
                team_goals = away_score
                opponent_goals = home_score

            else:
                continue

        valid_matches.append({
            "event_id": str(event.get("idEvent") or ""),
            "date": date_text,
            "home": normalise_name(home_name),
            "away": normalise_name(away_name),
            "goals": team_goals,
            "opponent_goals": opponent_goals
        })

    return valid_matches


# ============================================================
# RECENT TEAM STATISTICS
# ============================================================

def get_stats(
    team,
    team_id,
    league_id,
    league_name
):

    if not team_id:
        team_id = get_team_id(team)

    if not team_id:
        print(
            f"Cannot retrieve statistics: team ID missing "
            f"for {team}."
        )
        return None

    cache_key = (
        str(league_id),
        str(team_id)
    )

    if cache_key in team_stats_cache:
        return team_stats_cache[cache_key]

    matches = get_team_season_matches(
        team,
        team_id,
        league_id,
        league_name
    )

    if len(matches) < MIN_TEAM_MATCHES:
        print(
            f"Insufficient statistics for {team}: "
            f"{len(matches)} valid completed match(es); "
            f"minimum required is {MIN_TEAM_MATCHES}."
        )
        return None

    recent = matches[:RECENT_MATCH_LIMIT]
    games = len(recent)

    if games < MIN_TEAM_MATCHES:
        print(
            f"Skipping {team}: only {games} usable match(es)."
        )
        return None

    total_goals = sum(
        match["goals"] for match in recent
    )

    total_conceded = sum(
        match["opponent_goals"] for match in recent
    )

    draws = sum(
        1 for match in recent
        if match["goals"] == match["opponent_goals"]
    )

    wins = sum(
        1 for match in recent
        if match["goals"] > match["opponent_goals"]
    )

    stats = {
        "avg": total_goals / games,
        "avg_conceded": total_conceded / games,
        "draw": draws / games,
        "win": wins / games,
        "games": games,
        "matches_used": games,
        "latest_match_date": recent[0]["date"]
    }

    team_stats_cache[cache_key] = stats

    print(
        f"Statistics for {team}: "
        f"{games} matches used, "
        f"average goals scored {stats['avg']:.2f}, "
        f"average conceded {stats['avg_conceded']:.2f}, "
        f"draw rate {stats['draw'] * 100:.1f}%, "
        f"win rate {stats['win'] * 100:.1f}%"
    )

    return stats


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
# FOUR-CONDITION DRAW SCREENING MODEL
# ============================================================

def screen(home_stats, away_stats, league_rate):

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
        + 2.1 * league_rate
        + 1.4 * (
            (
                home_stats["draw"]
                + away_stats["draw"]
            ) / 2
        )
        + 0.45
        - 0.008 * elo_difference
        - 0.35 * abs(home_xg - away_xg)
    )

    logistic_score = 1 / (
        1 + math.exp(-z)
    )

    final_score = (
        0.5 * poisson_draw
        + 0.5 * logistic_score
    ) * 100

    condition_1 = league_rate >= 0.24
    condition_2 = poisson_draw >= 0.25
    condition_3 = elo_difference < 75
    condition_4 = final_score >= 34

    passed = sum([
        condition_1,
        condition_2,
        condition_3,
        condition_4
    ])

    conditions = {
        "league_rate": condition_1,
        "poisson": condition_2,
        "elo": condition_3,
        "score": condition_4
    }

    return (
        final_score,
        passed,
        elo_difference,
        poisson_draw,
        conditions
    )


# ============================================================
# UPCOMING FIXTURES FROM ALL 40 LEAGUES
# ============================================================

def get_fixtures():

    fixtures = []

    today = datetime.now(timezone.utc).date()

    # Highest observed league draw rates first.
    ordered_leagues = sorted(
        LEAGUES,
        key=lambda item: LEAGUE_RATE.get(
            item[1], 0
        ),
        reverse=True
    )

    print(
        f"Retrieving fixtures from "
        f"{len(ordered_leagues)} competitions..."
    )

    leagues_with_fixtures = 0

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

            print("Invalid fixture response.")
            continue

        league_count = 0

        for event in events:

            if not isinstance(event, dict):
                continue

            try:
                date_text = event.get("dateEvent", "")

                match_date = datetime.strptime(
                    date_text,
                    "%Y-%m-%d"
                ).date()

                days_until_match = (
                    match_date - today
                ).days

                if not 0 <= days_until_match <= DAYS_AHEAD:
                    continue

                # Skip postponed or cancelled matches.
                postponed = str(
                    event.get("strPostponed", "")
                ).strip().casefold()

                if postponed == "yes":
                    continue

                status = str(
                    event.get("strStatus", "")
                ).strip().casefold()

                if status in (
                    "postponed",
                    "cancelled",
                    "canceled",
                    "abandoned"
                ):
                    continue

                home = event.get("strHomeTeam")
                away = event.get("strAwayTeam")

                if not home or not away:
                    continue

                fixtures.append({
                    "match": f"{home} vs {away}",
                    "league": league_name,
                    "league_id": league_id,
                    "home": home,
                    "away": away,
                    "home_id": event.get("idHomeTeam"),
                    "away_id": event.get("idAwayTeam"),
                    "date": date_text,
                    "league_rate": LEAGUE_RATE.get(
                        league_name, 0
                    )
                })

                league_count += 1

            except (ValueError, TypeError):
                continue

        if league_count:
            leagues_with_fixtures += 1

        print(
            f"Upcoming fixtures found: {league_count}"
        )

    # Remove duplicate records.
    unique_fixtures = {}

    for fixture in fixtures:

        key = (
            fixture["league"],
            normalise_name(fixture["home"]),
            normalise_name(fixture["away"]),
            fixture["date"]
        )

        unique_fixtures[key] = fixture

    fixtures = list(unique_fixtures.values())

    print("\n" + "=" * 55)
    print("FIXTURE RETRIEVAL SUMMARY")
    print("=" * 55)

    print(f"Competitions monitored: {len(LEAGUES)}")

    print(
        f"Competitions with upcoming fixtures: "
        f"{leagues_with_fixtures}"
    )

    print(
        f"Total unique upcoming fixtures: "
        f"{len(fixtures)}"
    )

    return fixtures


# ============================================================
# GENERATE DRAW PREDICTIONS
# ============================================================

def generate_predictions():

    print("\n" + "=" * 55)
    print("DRAWORACLE - 40-LEAGUE PREDICTION ENGINE")
    print("=" * 55)

    fixtures = get_fixtures()

    results = []

    skipped = 0

    print("\nStarting fixture analysis...")

    for number, fixture in enumerate(fixtures, 1):

        print(
            f"\nAnalysing [{number}/{len(fixtures)}]: "
            f"{fixture['match']}"
        )

        home_stats = get_stats(
            fixture["home"],
            fixture.get("home_id"),
            fixture["league_id"],
            fixture["league"]
        )

        away_stats = get_stats(
            fixture["away"],
            fixture.get("away_id"),
            fixture["league_id"],
            fixture["league"]
        )

        if not home_stats or not away_stats:

            print(
                "Skipping: reliable statistics "
                "not available for both teams."
            )

            skipped += 1
            continue

        rate = fixture["league_rate"]

        (
            final_score,
            passed,
            elo_difference,
            poisson_draw,
            conditions
        ) = screen(
            home_stats,
            away_stats,
            rate
        )

        print(
            f"League draw rate: {rate * 100:.1f}%"
        )

        print(
            f"Poisson draw estimate: "
            f"{poisson_draw * 100:.1f}%"
        )

        print(
            f"Screening score: {final_score:.1f}%"
        )

        print(
            f"Conditions passed: {passed}/4"
        )

        if passed == MINIMUM_PASSED_CONDITIONS:

            results.append({
                "match": fixture["match"],
                "league": fixture["league"],
                "date": fixture["date"],
                "score": round(final_score, 1),
                "elo_difference": round(
                    elo_difference, 2
                ),
                "league_draw_rate": round(
                    rate * 100, 1
                ),
                "poisson_draw": round(
                    poisson_draw * 100, 1
                )
            })

    # Highest screening score first.
    results.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    top = results[:MAX_PREDICTIONS]

    print("\n" + "=" * 55)
    print("DRAWORACLE FINAL REPORT")
    print("=" * 55)

    print(
        f"Competitions monitored: {len(LEAGUES)}"
    )

    print(
        f"Fixtures examined: {len(fixtures)}"
    )

    print(
        f"Fixtures skipped for missing statistics: "
        f"{skipped}"
    )

    print(
        f"Minimum valid matches required per team: "
        f"{MIN_TEAM_MATCHES}"
    )

    print(
        f"Qualifying matches: {len(results)}"
    )

    print(
        f"Selected matches: {len(top)}"
    )

    if top:

        print("\nTOP DRAW CANDIDATES")

        for number, prediction in enumerate(top, 1):

            print(
                f"{number}. {prediction['match']} | "
                f"{prediction['league']} | "
                f"{prediction['date']} | "
                f"Score: {prediction['score']:.1f}%"
            )

    else:

        print(
            "\nNo matches passed all four conditions."
        )

    return top


# ============================================================
# LOCAL TEST
# ============================================================

if __name__ == "__main__":

    predictions = generate_predictions()

    print("\nDRAWORACLE TEST COMPLETE.")

    if not predictions:
        print(
            "No qualifying predictions were generated."
        )
