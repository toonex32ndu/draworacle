
import requests
import time

API_KEY = "123"

BASE_URL = (
    f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"
)

COUNTRIES = [
    "Kenya",
    "Australia",
    "Iran",
    "Denmark",
    "Montenegro",
    "Italy",
    "Saudi Arabia",
    "Algeria",
    "Ecuador",
    "Argentina",
    "El Salvador",
    "Nigeria",
    "Bahrain",
    "South Africa",
    "South Korea",
    "Colombia",
    "Slovenia",
    "Spain",
    "Ukraine",
    "England",
    "Uruguay",
    "Malta",
    "Tunisia",
    "Ireland",
    "Portugal",
    "Austria",
    "Greece",
    "Morocco",
    "Chile"
]


def get_country_leagues(country):

    url = (
        f"{BASE_URL}/search_all_leagues.php"
    )

    try:

        response = requests.get(
            url,
            params={
                "c": country,
                "s": "Soccer"
            },
            timeout=20
        )

        if response.status_code == 429:

            print(
                f"Rate limit reached for {country}. "
                "Waiting 65 seconds."
            )

            time.sleep(65)

            response = requests.get(
                url,
                params={
                    "c": country,
                    "s": "Soccer"
                },
                timeout=20
            )

        response.raise_for_status()

        data = response.json()

        leagues = data.get("countries") or []

        if not isinstance(leagues, list):
            return []

        return leagues

    except requests.RequestException as error:

        print(
            f"Error retrieving {country}: {error}"
        )

        return []

    except ValueError:

        print(
            f"Invalid JSON response for {country}"
        )

        return []


def main():

    print("DRAWORACLE LEAGUE VERIFICATION")
    print("=" * 45)

    total_leagues = 0

    for country in COUNTRIES:

        print(f"\nCOUNTRY: {country}")

        leagues = get_country_leagues(country)

        if not leagues:

            print("No leagues returned.")

        for league in leagues:

            if not isinstance(league, dict):
                continue

            league_name = league.get("strLeague")
            league_id = league.get("idLeague")

            if league_name and league_id:

                print(
                    f"{league_name} | ID: {league_id}"
                )

                total_leagues += 1

        time.sleep(2.2)

    print("\n" + "=" * 45)

    print(
        f"Total league records retrieved: {total_leagues}"
    )

    print("Verification finished.")


if __name__ == "__main__":
    main()
