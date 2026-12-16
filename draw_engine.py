
import math
import requests

from datetime import datetime
from urllib.parse import quote


# ==========================================
# DRAWORACLE FOOTBALL PREDICTION ENGINE
# ==========================================

API_KEY = "123"

BASE_URL = (
    f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"
)

BIG = {
    "EPL": 4328,
    "La Liga": 4335,
    "Serie A": 4332
}

LEAGUE_RATE = {
    "EPL": 0.25,
    "La Liga": 0.24,
    "Serie A": 0.27
}


# ==========================================
# POISSON PROBABILITY
# ==========================================

def poisson_p(k, lam):

    return (
        math.exp(-lam)
        * (lam ** k)
        / math.factorial(k)
    )


# ==========================================
# RETRIEVE TEAM STATISTICS
# ==========================================

def get_stats(team):

    try:

        # STEP 1: SEARCH FOR THE TEAM ID

        search_url = (
            f"{BASE_URL}/searchteams.php"
            f"?t={quote(team)}"
        )

        search_response = requests.get(
            search_url,
            timeout=15
        )

        search_response.raise_for_status()

        search_data = search_response.json()

        if not isinstance(search_data, dict):

            print(f"Invalid team search response: {team}")
            return None

        teams = search_data.get("teams") or []

        if not isinstance(teams, list) or not teams:

            print(f"Team not found: {team}")
            return None

        # Prefer an exact team-name match

        matching_team = None

        for item in teams:

            if not isinstance(item, dict):
                continue

            team_name = (
                item.get("strTeam") or ""
            ).strip().casefold()

            if team_name == team.strip().casefold():

                matching_team = item
                break

        # Use a single result if the search returns
        # only one possible team.

        if matching_team is None and len(teams) == 1:

            if isinstance(teams[0], dict):
                matching_team = teams[0]

        if matching_team is None:

            print(
                f"Could not identify an exact team match: {team}"
            )

            return None

        team_id = matching_team.get("idTeam")

        if not team_id:

            print(f"Team ID missing for {team}")
            return None

        team_id = str(team_id)

        print(
            f"Found team ID for {team}: {team_id}"
        )

        # STEP 2: RETRIEVE RECENT MATCHES USING TEAM ID

        stats_url = (
            f"{BASE_URL}/eventslast.php"
            f"?id={team_id}"
        )

        stats_response = requests.get(
            stats_url,
            timeout=15
        )

        stats_response.raise_for_status()

        stats_data = stats_response.json()

        if not isinstance(stats_data, dict):

            print(
                f"Invalid statistics response for {team}"
            )

            return None

        events = (
            stats_data.get("results")
            or stats_data.get("events")
            or []
        )

        if not isinstance(events, list):

            print(
                f"Unexpected statistics format for {team}"
            )

            return None

        # STEP 3: CALCULATE TEAM PERFORMANCE

        goals = []
        draws = 0
        wins = 0

        for event in events[:5]:

            if not isinstance(event, dict):
                continue

            try:

                home_goals = int(
                    event["intHomeScore"]
                )

                away_goals = int(
                    event["intAwayScore"]
                )

                home_id = str(
                    event.get("idHomeTeam") or ""
                )

                away_id = str(
                    event.get("idAwayTeam") or ""
                )

                if home_id == team_id:

                    team_goals = home_goals
                    opponent_goals = away_goals

                elif away_id == team_id:

                    team_goals = away_goals
                    opponent_goals = home_goals

                else:

                    continue

                goals.append(team_goals)

                if team_goals == opponent_goals:
                    draws += 1

                if team_goals > opponent_goals:
                    wins += 1

            except (KeyError, TypeError, ValueError):

                continue

        games = len(goals)

        if games == 0:

            print(
                f"No usable recent matches for {team}"
            )

            return None

        return {
            "avg": sum(goals) / games,
            "draw": draws / games,
            "win": wins / games
        }

    except requests.RequestException as error:

        print(
            f"Statistics retrieval error for {team}: {error}"
        )

        return None

    except (ValueError, AttributeError) as error:

        print(
            f"Invalid statistics data for {team}: {error}"
        )

        return None


# ==========================================
# DRAW SCREENING MODEL
# ==========================================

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
            home_stats["win"]
            - away_stats["win"]
        ) * 400
        +
        abs(home_xg - away_xg) * 50
    )

    z = (
        -1.2
        + 2.1 * rate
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

    logistic_score = (
        1 / (1 + math.exp(-z))
    )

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


# ==========================================
# RETRIEVE UPCOMING FOOTBALL FIXTURES
# ==========================================

def get_fixtures():

    fixtures = []

    for league, league_id in BIG.items():

        try:

            url = (
                f"{BASE_URL}/eventsnextleague.php"
                f"?id={league_id}"
            )

            response = requests.get(
                url,
                timeout=20
            )

            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):

                print(
                    f"Invalid fixture response for {league}"
                )

                continue

            events = data.get("events") or []

            if not isinstance(events, list):

                print(
                    f"Unexpected fixture format for {league}"
                )

                continue

            for event in events:

                if not isinstance(event, dict):
                    continue

                try:

                    match_date = datetime.strptime(
                        event.get("dateEvent", ""),
                        "%Y-%m-%d"
                    )

                    days_until_match = (
                        match_date.date()
                        - datetime.now().date()
                    ).days

                    if 0 <= days_until_match <= 4:

                        home = event.get("strHomeTeam")
                        away = event.get("strAwayTeam")

                        if home and away:

                            fixtures.append({

                                "match": (
                                    f"{home} vs {away}"
                                ),

                                "league": league,

                                "home": home,

                                "away": away,

                                "date": event.get(
                                    "dateEvent", ""
                                )

                            })

                except (ValueError, TypeError):

                    continue

        except requests.RequestException as error:

            print(
                f"Fixture retrieval error for "
                f"{league}: {error}"
            )

        except ValueError as error:

            print(
                f"Invalid fixture data for "
                f"{league}: {error}"
            )

    return fixtures


# ==========================================
# GENERATE TOP DRAW CANDIDATES
# ==========================================

def generate_predictions():

    print("Starting DrawOracle prediction engine...")

    fixtures = get_fixtures()

    results = []

    for fixture in fixtures:

        home_stats = get_stats(
            fixture["home"]
        )

        away_stats = get_stats(
            fixture["away"]
        )

        if not home_stats or not away_stats:

            print(
                f"Skipping incomplete statistics: "
                f"{fixture['match']}"
            )

            continue

        final, passed, elo = screen(

            home_stats,

            away_stats,

            LEAGUE_RATE.get(
                fixture["league"],
                0.25
            )

        )

        # DIAGNOSTIC INFORMATION

        print(
            f"Match: {fixture['match']}"
        )

        print(
            f"Screening score: {final:.1f}%"
        )

        print(
            f"Conditions passed: {passed}/4"
        )

        if passed == 4:

            results.append({

                "match": fixture["match"],

                "league": fixture["league"],

                "date": fixture["date"],

                "score": final,

                "elo_difference": elo

            })

    results.sort(

        key=lambda item: item["score"],

        reverse=True

    )

    top = results[:10]

    print("--------------------------------")

    print(
        f"Fixtures examined: {len(fixtures)}"
    )

    print(
        f"Qualifying matches: {len(results)}"
    )

    print(
        f"Selected matches: {len(top)}"
    )

    print("--------------------------------")

    return top


# ==========================================
# RUN ENGINE DIRECTLY
# ==========================================

if __name__ == "__main__":

    predictions = generate_predictions()

    print("\nDRAWORACLE TOP PREDICTIONS\n")

    if not predictions:

        print("No qualifying matches found.")

    for number, prediction in enumerate(
        predictions,
        1
    ):

        print(
            f"{number}. {prediction['match']} | "
            f"{prediction['league']} | "
            f"{prediction['score']:.1f}%"
        )
