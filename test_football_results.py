
import os
import requests

API_KEY = os.getenv("FOOTBALL_CHARTS_API_KEY")
BASE_URL = "https://api.football-charts.com/api/v1"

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

def main():
    if not API_KEY:
        print("ERROR: API key is missing.")
        return

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Accept": "application/json"
    }

    print("=" * 70)
    print("DRAWORACLE - FOOTBALL CHARTS HISTORICAL RESULTS TEST")
    print("=" * 70)

    successful = 0
    failed = 0

    for name, code in LEAGUES:
        print(f"\nTesting: {name} ({code})")

        try:
            # Get available seasons for this league.
            league_url = f"{BASE_URL}/leagues/{code}/table/"
            table_response = requests.get(
                league_url,
                headers=headers,
                timeout=30
            )
            table_response.raise_for_status()
            table_data = table_response.json()

            season = table_data.get("season")

            if not season:
                print("Could not identify current season.")
                failed += 1
                continue

            # Retrieve completed match results.
            results_url = f"{BASE_URL}/leagues/{code}/results/"
            response = requests.get(
                results_url,
                headers=headers,
                params={"season": season},
                timeout=30
            )
            response.raise_for_status()

            data = response.json()

            print("Season:", season)
            print("HTTP status:", response.status_code)
            print("Response type:", type(data).__name__)

            if isinstance(data, dict):
                print("Response fields:", list(data.keys()))

                records = data.get("results")
                if records is None:
                    records = data.get("matches")

                if isinstance(records, list):
                    print("Match records:", len(records))
                    if records:
                        print("Sample record:", records[0])
                else:
                    print("Response preview:", str(data)[:700])

            elif isinstance(data, list):
                print("Match records:", len(data))
                if data:
                    print("Sample record:", data[0])

            successful += 1

        except requests.RequestException as error:
            print("REQUEST FAILED:", error)
            failed += 1

        except ValueError:
            print("Invalid JSON response.")
            failed += 1

    print("\n" + "=" * 70)
    print("RESULTS TEST SUMMARY")
    print("=" * 70)
    print("Successful leagues:", successful)
    print("Failed leagues:", failed)
    print("Total tested:", len(LEAGUES))

if __name__ == "__main__":
    main()
