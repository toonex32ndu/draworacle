
import math
import requests

from datetime import datetime, timedelta


# DrawOracle - Football Draw Prediction Engine
# Adapted from the original Meta-created Draw Screener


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


def poisson_p(k, lam):
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def get_stats(team):
    try:
        url = (
            "https://www.thesportsdb.com/api/v1/json/123/"
            f"eventslast.php?t={team.replace(' ', '%20')}"
        )

        response = requests.get(url, timeout=10)
        response.raise_for_status()

        data = response.json()
        events = data.get("results", []) or []

if not isinstance(events, list):
    print(f"Unexpected statistics response for {team}: {data}")
    return None

if not events:
    print(f"No recent match records found for {team}")
    return None

        goals = []
        draws = 0
        wins = 0
        games = 0

        for event in events[:5]:

            if not isinstance(event, dict):
                continue

            try:
                home_goals = int(event.get("intHomeScore"))
                away_goals = int(event.get("intAwayScore"))

                is_home = event.get("strHomeTeam") == team

                if is_home:
                    goals.append(home_goals)
                    team_goals = home_goals
                    opponent_goals = away_goals
                else:
                    goals.append(away_goals)
                    team_goals = away_goals
                    opponent_goals = home_goals

                games += 1

                if team_goals == opponent_goals:
                    draws += 1

                if team_goals > opponent_goals:
                    wins += 1

            except (TypeError, ValueError):
                continue

        if games == 0:
            return None

        return {
            "avg": sum(goals) / len(goals),
            "draw": draws / games,
            "win": wins / games
        }

    except (requests.RequestException, ValueError) as error:
        print(f"Statistics error for {team}: {error}")
        return None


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
        poisson_p(i, home_xg) * poisson_p(i, away_xg)
        for i in range(5)
    )

    elo_difference = (
        abs(home_stats["win"] - away_stats["win"]) * 400
        + abs(home_xg - away_xg) * 50
    )

    z = (
        -1.2
        + 2.1 * rate
        + 1.4 * ((home_stats["draw"] + away_stats["draw"]) / 2)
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


def get_fixtures():

    fixtures = []

    for league, league_id in BIG.items():

        try:
            url = (
                "https://www.thesportsdb.com/api/v1/json/123/"
                f"eventsnextleague.php?id={league_id}"
            )

            response = requests.get(url, timeout=15)
            response.raise_for_status()

            data = response.json()

            for event in data.get("events", []) or []:

                try:
                    match_date = datetime.strptime(
                        event.get("dateEvent", ""),
                        "%Y-%m-%d"
                    )

                    days_until_match = (
                        match_date.date() - datetime.now().date()
                    ).days

                    if 0 <= days_until_match <= 4:

                        home = event.get("strHomeTeam")
                        away = event.get("strAwayTeam")

                        if home and away:
                            fixtures.append({
                                "match": f"{home} vs {away}",
                                "league": league,
                                "home": home,
                                "away": away,
                                "date": event.get("dateEvent", "")
                            })

                except (ValueError, TypeError):
                    continue

        except requests.RequestException as error:
            print(f"Fixture retrieval error for {league}: {error}")

    return fixtures


def generate_predictions():

    print("Starting DrawOracle prediction engine...")

    fixtures = get_fixtures()
    results = []

    for fixture in fixtures:

        home_stats = get_stats(fixture["home"])
        away_stats = get_stats(fixture["away"])

        if not home_stats or not away_stats:
            print(f"Skipping incomplete statistics: {fixture['match']}")
            continue

        final, passed, elo = screen(
            home_stats,
            away_stats,
            LEAGUE_RATE.get(fixture["league"], 0.25)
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

    print(f"Fixtures examined: {len(fixtures)}")
    print(f"Qualifying matches: {len(results)}")
    print(f"Selected matches: {len(top)}")

    return top


if __name__ == "__main__":

    predictions = generate_predictions()

    print("\nDRAWORACLE TOP PREDICTIONS")

    for number, prediction in enumerate(predictions, 1):

        print(
            f"{number}. {prediction['match']} | "
            f"{prediction['league']} | "
            f"{prediction['score']:.1f}%"
        )
