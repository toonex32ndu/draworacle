
import requests
import time
from datetime import datetime

API_KEY = "123"

BASE_URL = (
    f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"
)

LEAGUES = [
    ("English Premier League", 4328),
    ("Spanish La Liga", 4335),
    ("Italian Serie A", 4332),
    ("Danish Superliga", 4340),
    ("Danish 1st Division", 4683),
    ("Danish 2nd Division", 4632),
    ("Denmark 3 Division", 5222),
    ("Montenegro First League", 4656),
    ("Montenegro Second League", 5385),
    ("Slovenian 1. SNL", 4692),
    ("Slovenian 2 SNL", 5313),
    ("Spanish Primera RFEF Group 1", 4673),
    ("Spanish Primera RFEF Group 2", 4750),
    ("Ukrainian Premier League", 4354),
    ("Ukrainian First League", 4677),
    ("Irish Premier Division", 4643),
    ("Irish First Division", 4757),
    ("Iranian Azadegan League", 4741),
    ("Iranian Persian Gulf Pro League", 4742),
    ("Saudi First Division League", 5627),
    ("Saudi Pro League", 4668),
    ("South Korean K League 1", 4689),
    ("South Korean K League 2", 4822),
    ("South Korean K3 League", 5639),
    ("Bahrain Premier League", 4826),
    ("Kenyan Premier League", 4745),
    ("Nigerian NPFL", 4827),
    ("Algerian Ligue 1", 4753),
    ("Algerian League 2", 5987),
    ("South African Premier Soccer League", 4802),
    ("Ecuadorian Serie A", 4686),
    ("Ecuadorian Serie B", 4957),
    ("Argentina Primera B Metropolitana", 5215),
    ("Argentina Torneo Federal A", 5523),
    ("Argentinian Primera B Nacional", 4616),
    ("Argentina Primera C", 5524),
    ("Colombian Liga DIMAYOR", 4497),
    ("Colombian Torneo DIMAYOR", 4951),
    ("Uruguayan Primera Division", 4432),
    ("Uruguayan Segunda Division", 5072),
]

session = requests.Session()

session.headers.update({
    "User-Agent": "DrawOracle/1.0"
})


def get_recent_matches(league_id):

    url = f"{BASE_URL}/eventspastleague.php"

    for attempt in range(5):

        try:
            response = session.get(
                url,
                params={"id": league_id},
                timeout=30
            )

            if response.status_code == 429:

                retry_after = response.headers.get(
                    "Retry-After"
                )

                try:
                    wait = int(retry_after)
                except (TypeError, ValueError):
                    wait = 65

                wait = min(max(wait, 10), 180)

                print(
                    f"Rate limit reached. "
                    f"Waiting {wait} seconds."
                )

                time.sleep(wait)
                continue

            if response.status_code >= 500:

                raise requests.RequestException(
                    f"Server error: {response.status_code}"
                )

            response.raise_for_status()

            data = response.json()

            # Correct TheSportsDB response field.
            events = data.get("events") or []

            if not isinstance(events, list):
                print("Unexpected API response format.")
                return []

            return events

        except (
            requests.RequestException,
            ValueError
        ) as error:

            wait = min(10 * (2 ** attempt), 120)

            print(
                f"Request failed for league "
                f"{league_id}: {error}"
            )

            if attempt < 4:
                print(f"Retrying in {wait} seconds.")
                time.sleep(wait)

    return []


def analyse_matches(events):

    played = 0
    draws = 0
    home_goals = 0
    away_goals = 0

    for event in events:

        if not isinstance(event, dict):
            continue

        home_score = event.get("intHomeScore")
        away_score = event.get("intAwayScore")

        # Ignore unplayed fixtures.
        if home_score is None or away_score is None:
            continue

        try:
            home_score = int(home_score)
            away_score = int(away_score)

        except (TypeError, ValueError):
            continue

        played += 1

        home_goals += home_score
        away_goals += away_score

        if home_score == away_score:
            draws += 1

    if played == 0:
        return None

    return {
        "played": played,
        "draws": draws,
        "draw_rate": (draws / played) * 100,
        "home_avg": home_goals / played,
        "away_avg": away_goals / played
    }


def main():

    print("=" * 75)
    print("DRAWORACLE HISTORICAL DRAW-RATE ANALYSIS")
    print("=" * 75)

    print(
        "Analysis date:",
        datetime.now().strftime("%Y-%m-%d")
    )

    print("Competitions:", len(LEAGUES))
    print("")

    results = []

    for number, (league_name, league_id) in enumerate(
        LEAGUES, start=1
    ):

        print(
            f"\n[{number}/{len(LEAGUES)}] "
            f"Analysing {league_name}..."
        )

        events = get_recent_matches(league_id)

        print(
            f"API match records returned: {len(events)}"
        )

        analysis = analyse_matches(events)

        if analysis:

            results.append({
                "name": league_name,
                "id": league_id,
                **analysis
            })

            print(
                f"Completed matches: {analysis['played']} | "
                f"Draws: {analysis['draws']} | "
                f"Draw rate: {analysis['draw_rate']:.1f}%"
            )

        else:

            print(
                "No usable completed match records."
            )

        # Pause between league requests.
        time.sleep(4)

    results.sort(
        key=lambda item: item["draw_rate"],
        reverse=True
    )

    print("\n")
    print("=" * 95)
    print("LEAGUES RANKED BY HISTORICAL DRAW RATE")
    print("=" * 95)

    print(
        f"{'RANK':<7}"
        f"{'LEAGUE':<40}"
        f"{'MATCHES':<12}"
        f"{'DRAWS':<10}"
        f"{'DRAW RATE':<12}"
    )

    print("-" * 95)

    for rank, item in enumerate(results, start=1):

        print(
            f"{rank:<7}"
            f"{item['name']:<40}"
            f"{item['played']:<12}"
            f"{item['draws']:<10}"
            f"{item['draw_rate']:.1f}%"
        )

    print("-" * 95)

    print(
        "\nCompetitions with usable data:",
        len(results)
    )

    print(
        "Competitions without usable data:",
        len(LEAGUES) - len(results)
    )

    print("\nAnalysis completed.")


if __name__ == "__main__":
    main()
