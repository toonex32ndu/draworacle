"""Read-only DrawOracle competition and statistics freshness diagnostic.

This script does not request bookmaker odds, create predictions, or modify
value_history.csv. It makes one PropLine sports-catalogue request, one
TheSportsDB league-catalogue request, and loads the configured Football Charts
historical statistics.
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
                grouped[engine.normalise_name(team)].append(match_date)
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
        print(f"  MAPPED   {sport.get('key')} -> {league.get('strLeague')} [{league.get('idLeague')}]")
    for key in unmapped:
        print(f"  UNMAPPED {key}")

    print("\nLOADING FOOTBALL CHARTS HISTORICAL DATA")
    engine.load_football_charts()
    today = engine._utc_now().date()
    team_samples = 0
    fresh_samples = 0
    stale_samples = 0
    invalid_samples = 0
    stale_examples = []

    print("\nFOOTBALL CHARTS TEAM-SAMPLE FRESHNESS")
    print(f"Reference date (UTC): {today}")
    print(f"Maximum permitted sample age: {engine.MAX_STAT_AGE_DAYS} days")
    for league_name, league_code in engine.FOOTBALL_CHARTS_LEAGUES.items():
        data = engine.football_charts_data.get(league_code)
        if not data:
            print(f"  UNAVAILABLE {league_name} ({league_code})")
            continue
        grouped = team_sample_dates(data)
        league_fresh = league_stale = league_invalid = 0
        for team_name, dates in grouped.items():
            ordered = sorted(dates, reverse=True)
            sample = ordered[:engine.RECENT_MATCH_LIMIT]
            if len(sample) < engine.MIN_TEAM_MATCHES:
                continue
            team_samples += 1
            stats = {
                "latest_match_date": ordered[0].isoformat(),
                "oldest_match_date": sample[-1].isoformat(),
                "matches_used": len(sample),
            }
            if engine.stats_are_fresh(stats):
                fresh_samples += 1
                league_fresh += 1
            else:
                stale_samples += 1
                league_stale += 1
                if len(stale_examples) < 20:
                    stale_examples.append(
                        (league_name, team_name, sample[-1].isoformat(),
                         ordered[0].isoformat())
                    )
        print(
            f"  {league_name}: fresh={league_fresh}, stale={league_stale}, "
            f"eligible team samples={league_fresh + league_stale}"
        )

    print("\nSUMMARY")
    print(f"Eligible team samples checked: {team_samples}")
    print(f"Fresh samples: {fresh_samples}")
    print(f"Stale samples: {stale_samples}")
    print(f"Invalid samples: {invalid_samples}")
    if stale_examples:
        print("\nSTALE SAMPLE EXAMPLES (oldest date -> latest date)")
        for league, team, oldest, latest in stale_examples:
            print(f"  {league} | {team} | {oldest} -> {latest}")

    print("\nIMPORTANT")
    print("- No bookmaker odds were requested.")
    print("- No prediction or history file was created or changed.")
    print("- This run audits Football Charts samples and league mapping.")
    print("- TheSportsDB fallback freshness is enforced by the shared stats_are_fresh check in the scanner.")
    print("=" * 72)


if __name__ == "__main__":
    main()
