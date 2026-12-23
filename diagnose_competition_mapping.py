"""Read-only DrawOracle mapping and statistics-freshness diagnostic.

This script retrieves competition catalogues and Football Charts statistics only.
It does NOT request bookmaker odds, create predictions, write history, or send email.
"""

from contextlib import redirect_stdout
from io import StringIO

import draworacle_engine as engine


def main():
    print("=" * 72)
    print("DRAWORACLE - READ-ONLY COMPETITION / STATISTICS DIAGNOSTIC")
    print("=" * 72)
    print("Bookmaker odds: NOT requested")
    print("Prediction history: NOT changed")
    print("Email: NOT sent")
    print()

    competitions = engine.get_propline_soccer_competitions()
    print(f"PropLine soccer competitions discovered: {len(competitions)}")

    leagues = engine.get_thesportsdb_soccer_leagues()
    print(f"TheSportsDB + verified fallback league catalogue: {len(leagues)}")

    mapped, unmapped = engine.map_propline_competitions(competitions, leagues)
    print(f"Mapped competition feeds: {len(mapped)}")
    print(f"Unmapped competition feeds: {len(unmapped)}")
    print()

    print("COMPETITION MAPPING")
    for sport, league in mapped:
        print(
            f"  MAPPED   {sport.get('key', 'unknown')} | "
            f"{sport.get('title', sport.get('name', 'Untitled'))} -> "
            f"{league.get('strLeague')} (TheSportsDB ID {league.get('idLeague')})"
        )

    for key in unmapped:
        sport = next(
            (item for item in competitions if item.get("key") == key), {}
        )
        print(
            f"  UNMAPPED {key} | "
            f"{sport.get('title', sport.get('name', 'Untitled'))} "
            "(no exact or verified alias match)"
        )

    print()
    print("FOOTBALL CHARTS TEAM-STATISTICS FRESHNESS")
    loaded = engine.load_football_charts()
    if not loaded:
        print(
            "Football Charts data unavailable. Team-level freshness was not "
            "checked; no TheSportsDB team/event fallback calls were made."
        )
        return

    totals = {
        "checked": 0,
        "fresh": 0,
        "stale_or_insufficient": 0,
        "unavailable": 0,
    }

    mapped_fc = 0
    for sport, league in mapped:
        league_name = str(league.get("strLeague") or "")
        code = engine.FOOTBALL_CHARTS_LEAGUES.get(league_name)
        if not code:
            print(
                f"  NOT CHECKED {league_name}: no Football Charts league feed; "
                "TheSportsDB team-level checks would require fixture/team requests."
            )
            continue

        league_data = engine.football_charts_data.get(code) or {}
        valid_matches = league_data.get("valid_matches") or []
        team_names = set()
        for match in valid_matches:
            if not isinstance(match, dict):
                continue
            if match.get("home_team"):
                team_names.add(str(match["home_team"]).strip())
            if match.get("away_team"):
                team_names.add(str(match["away_team"]).strip())

        mapped_fc += 1
        league_counts = {"fresh": 0, "stale": 0, "unavailable": 0}
        for team in sorted(team_names):
            with redirect_stdout(StringIO()):
                stats = engine.get_football_charts_team_stats(team, league_name)
            if not stats:
                league_counts["unavailable"] += 1
                totals["unavailable"] += 1
                continue

            totals["checked"] += 1
            if engine.stats_are_fresh(stats):
                league_counts["fresh"] += 1
                totals["fresh"] += 1
            else:
                league_counts["stale"] += 1
                totals["stale_or_insufficient"] += 1

        print(
            f"  {league_name}: teams found={len(team_names)}, "
            f"fresh={league_counts['fresh']}, "
            f"stale={league_counts['stale']}, "
            f"unavailable/insufficient={league_counts['unavailable']}"
        )

    print()
    print("SUMMARY")
    print(f"Mapped competitions with Football Charts coverage: {mapped_fc}")
    print(f"Team samples checked: {totals['checked']}")
    print(f"Fresh team samples: {totals['fresh']}")
    print(f"Stale/insufficient team samples: {totals['stale_or_insufficient']}")
    print(f"Unavailable/insufficient samples: {totals['unavailable']}")
    print(
        "Note: competitions without Football Charts coverage are not declared "
        "fresh or stale here. Their team-level fallback is intentionally not "
        "queried by this diagnostic."
    )
    print(
        "This is a data-coverage diagnostic, not evidence that the model's "
        "probabilities are calibrated."
    )


if __name__ == "__main__":
    main()
