"""Read-only DrawOracle competition and statistics freshness diagnostic.

This script does not request bookmaker odds, create predictions, or modify
value_history.csv. It audits verified league mappings and reports how many
team samples have at least MIN_TEAM_MATCHES completed matches inside the
configured freshness window.
"""

from collections import defaultdict

import draworacle_engine as engine


def team_sample_dates(league_data):
    grouped = defaultdict(list)
    for match in league_data.get("valid_matches", []):
        if not isinstance(match, dict):
            continue
        match_date = engine.parse_match_date(match.get("date"))
        if match_date is None:
            continue
        for side in ("home_team", "away_team"):
            team = str(match.get(side) or "").strip()
            if team:
                grouped[engine.normalise_name(team)].append({
                    "date": match_date.isoformat(),
                    "match_id": match.get("match_id"),
                    "home_team": match.get("home_team"),
                    "away_team": match.get("away_team"),
                    "goals": (
                        match.get("home_goals")
                        if side == "home_team"
                        else match.get("away_goals")
                    ),
                    "opponent_goals": (
                        match.get("away_goals")
                        if side == "home_team"
                        else match.get("home_goals")
                    ),
                })
    return grouped


def main():
    print("=" * 72)
    print("DRAWORACLE - READ-ONLY DATA QUALITY DIAGNOSTIC")
    print("=" * 72)

    competitions = engine.get_propline_soccer_competitions()
    leagues = engine.get_thesportsdb_soccer_leagues()
    mapped, unmapped = engine.map_propline_competitions(competitions, leagues)

    print("\nCOMPETITION MAPPING")
    print(f"PropLine competitions discovered: {len(competitions)}")
    print(f"TheSportsDB/verified league records: {len(leagues)}")
    print(f"Mapped: {len(mapped)}")
    print(f"Unmapped: {len(unmapped)}")
    for sport, league in mapped:
        print(
            f"  MAPPED   {sport.get('key')} -> "
            f"{league.get('strLeague')} [{league.get('idLeague')}]"
        )
    for key in unmapped:
        print(f"  UNMAPPED {key}")

    print("\nLOADING FOOTBALL CHARTS HISTORICAL DATA")
    engine.load_football_charts()
    today = engine._utc_now().date()
    team_samples = 0
    fresh_samples = 0
    insufficient_recent_samples = 0
    invalid_samples = 0
    insufficient_examples = []

    print("\nFOOTBALL CHARTS TEAM-SAMPLE FRESHNESS")
    print(f"Reference date (UTC): {today}")
    print(f"Maximum permitted match age: {engine.MAX_STAT_AGE_DAYS} days")
    print(f"Maximum matches used per team: {engine.RECENT_MATCH_LIMIT}")

    for league_name, league_code in engine.FOOTBALL_CHARTS_LEAGUES.items():
        data = engine.football_charts_data.get(league_code)
        if not data:
            print(f"  UNAVAILABLE {league_name} ({league_code})")
            continue

        grouped = team_sample_dates(data)
        league_fresh = 0
        league_insufficient = 0

        for team_name, matches in grouped.items():
            if len(matches) < engine.MIN_TEAM_MATCHES:
                continue

            team_samples += 1
            sample = engine.select_recent_fresh_matches(
                matches, reference_date=today
            )

            if len(sample) >= engine.MIN_TEAM_MATCHES:
                stats = {
                    "latest_match_date": sample[0]["date"],
                    "oldest_match_date": sample[-1]["date"],
                    "matches_used": len(sample),
                }
                if engine.stats_are_fresh(stats):
                    fresh_samples += 1
                    league_fresh += 1
                else:
                    invalid_samples += 1
            else:
                insufficient_recent_samples += 1
                league_insufficient += 1
                if len(insufficient_examples) < 20:
                    all_dates = sorted(
                        (item["date"] for item in matches), reverse=True
                    )
                    insufficient_examples.append(
                        (league_name, team_name, len(sample),
                         all_dates[0] if all_dates else "unknown")
                    )

        print(
            f"  {league_name}: usable fresh={league_fresh}, "
            f"insufficient recent matches={league_insufficient}, "
            f"teams checked={league_fresh + league_insufficient}"
        )

    print("\nSUMMARY")
    print(f"Teams with at least {engine.MIN_TEAM_MATCHES} historical matches checked: {team_samples}")
    print(f"Usable fresh team samples: {fresh_samples}")
    print(f"Insufficient fresh samples: {insufficient_recent_samples}")
    print(f"Invalid samples: {invalid_samples}")

    if insufficient_examples:
        print("\nINSUFFICIENT FRESH SAMPLE EXAMPLES")
        for league, team, fresh_count, latest in insufficient_examples:
            print(
                f"  {league} | {team} | fresh matches={fresh_count} "
                f"| latest completed match={latest}"
            )

    print("\nIMPORTANT")
    print("- No bookmaker odds were requested.")
    print("- No prediction or history file was created or changed.")
    print("- Old matches are now excluded before team averages are calculated.")
    print("- Teams with fewer than the minimum fresh sample remain ineligible.")
    print("- Cup/tournament feeds without a verified team-form league remain unmapped.")
    print("=" * 72)


if __name__ == "__main__":
    main()
