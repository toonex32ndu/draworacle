
import os
import json
import requests

API_KEY = os.getenv("FOOTBALL_CHARTS_API_KEY")
BASE_URL = "https://api.football-charts.com/api/v1"

def main():
    if not API_KEY:
        print("ERROR: API key is missing.")
        return

    url = f"{BASE_URL}/leagues/"

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Accept": "application/json"
    }

    print("=" * 65)
    print("DRAWORACLE - FOOTBALL CHARTS LEAGUE AUDIT")
    print("=" * 65)

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=30
        )

        print("HTTP status:", response.status_code)

        response.raise_for_status()
        data = response.json()

        print("\nSEASON WINDOW:")
        print(json.dumps(data.get("season_window"), indent=2))

        leagues = data.get("leagues", [])

        print("\nTOTAL LEAGUES:", data.get("count"))
        print("RECORDS RETURNED:", len(leagues))

        print("\nLEAGUE RECORD STRUCTURE:")
        if leagues:
            print(json.dumps(leagues[0], indent=2))
        else:
            print("No league records returned.")

        print("\nCOMPLETE LEAGUE CATALOGUE")
        print("-" * 65)

        for index, league in enumerate(leagues, start=1):
            if isinstance(league, dict):
                print(f"\n{index}. {json.dumps(league)}")
            else:
                print(f"\n{index}. {league}")

        print("\nLEAGUE AUDIT COMPLETED.")

    except requests.RequestException as error:
        print("API request failed:", error)
    except ValueError:
        print("Invalid JSON response.")

if __name__ == "__main__":
    main()
