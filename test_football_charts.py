
import os
import json
import requests

API_KEY = os.getenv("FOOTBALL_CHARTS_API_KEY")
BASE_URL = "https://api.football-charts.com/api/v1"

def main():
    if not API_KEY:
        print("ERROR: FOOTBALL_CHARTS_API_KEY is missing.")
        return

    url = f"{BASE_URL}/leagues/"

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Accept": "application/json"
    }

    print("=" * 65)
    print("DRAWORACLE - FOOTBALL CHARTS CONNECTION TEST")
    print("=" * 65)

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=30
        )

        print("HTTP status:", response.status_code)

        if response.status_code != 200:
            print("API request failed.")
            print("Response:", response.text[:1000])
            return

        data = response.json()

        print("Connection successful!")
        print("Response type:", type(data).__name__)

        if isinstance(data, dict):
            print("Top-level fields:", list(data.keys()))

        print("\nLEAGUE CATALOGUE")
        print("-" * 65)

        def inspect(obj, depth=0):
            if depth > 5:
                return

            if isinstance(obj, dict):
                keys = {str(k).lower(): k for k in obj}

                code_key = next(
                    (keys[k] for k in ("code", "slug", "league_code")
                     if k in keys),
                    None
                )

                name_key = next(
                    (keys[k] for k in ("name", "league_name", "title")
                     if k in keys),
                    None
                )

                if code_key and name_key:
                    print(
                        "League:",
                        obj.get(name_key),
                        "| Code:",
                        obj.get(code_key)
                    )

                    for key in obj:
                        if "season" in str(key).lower():
                            print("  ", key, ":", obj[key])

                for value in obj.values():
                    if isinstance(value, (dict, list)):
                        inspect(value, depth + 1)

            elif isinstance(obj, list):
                for item in obj:
                    inspect(item, depth + 1)

        inspect(data)

        print("\nRaw response structure:")
        if isinstance(data, dict):
            print("Fields:", list(data.keys()))
        elif isinstance(data, list):
            print("Number of records:", len(data))
            if data:
                print("First record:", json.dumps(data[0], indent=2))

        print("\nFootball Charts API test completed.")

    except requests.RequestException as error:
        print("Connection error:", str(error))
    except ValueError:
        print("The API response was not valid JSON.")

if __name__ == "__main__":
    main()
