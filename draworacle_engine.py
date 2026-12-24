import math
import os
import csv
import smtplib
from email.message import EmailMessage
import time
import re
import unicodedata
from difflib import SequenceMatcher

import requests

from datetime import datetime, timezone, timedelta
from requests.exceptions import RequestException

from football_charts_stats import get_football_charts_stats


# ============================================================
# DRAWORACLE - FIXTURE AND VALUE PREDICTION ENGINE
# ============================================================

# TheSportsDB is optional. Never silently fall back to the shared demo key
# when the repository secret is absent; that can trigger provider throttling.
API_KEY = os.getenv("THESPORTSDB_API_KEY", "").strip()
BASE_URL = (
    f"https://www.thesportsdb.com/api/v1/json/{API_KEY}"
    if API_KEY else None
)
thesportsdb_disabled_notice_printed = False

DAYS_AHEAD = 4
MAX_PREDICTIONS = 10
MINIMUM_PASSED_CONDITIONS = 4
RECENT_MATCH_LIMIT = 8
MIN_TEAM_MATCHES = 3
MAX_STAT_AGE_DAYS = 60
SEASON_FALLBACK_ENABLED = True

REQUEST_TIMEOUT = 25
REQUEST_DELAY = 2
MAX_RETRIES = 4

FOOTBALL_CHARTS_MIN_LEAGUE_MATCHES = 8

session = requests.Session()

last_request_time = 0

team_id_cache = {}
team_stats_cache = {}
football_charts_team_cache = {}
# Per-run negative caches prevent repeated provider lookups for the same team.
team_stats_miss_cache = set()
thesportsdb_event_index_cache = {}

league_season_cache = {}
league_current_season_cache = {}

football_charts_data = {}
football_charts_enabled = False


# ============================================================
# FOOTBALL CHARTS SUPPORTED LEAGUES
# ============================================================

FOOTBALL_CHARTS_LEAGUES = {
    "English Premier League": "premier",
    "Spanish La Liga": "spain1",
    "Italian Serie A": "italy1",
    "Danish Superliga": "denmark1",
    "Danish 1st Division": "denmark2",
    "Slovenian 1. SNL": "slovenia1",
    "Irish Premier Division": "ireland1",
    "Irish First Division": "ireland2",
    "Saudi First Division League": "saudi2",
    "Saudi Pro League": "saudi1",
    "South Korean K League 1": "korea1",
    "South Korean K League 2": "korea2",
    "Algerian Ligue 1": "algir1",
}


# ============================================================
# 40 VERIFIED LEAGUES
# ============================================================

LEAGUES = [
    (4328, "English Premier League"),
    (4335, "Spanish La Liga"),
    (4332, "Italian Serie A"),
    (4340, "Danish Superliga"),
    (4683, "Danish 1st Division"),
    (4632, "Danish 2nd Division"),
    (5222, "Denmark 3rd Division"),
    (4656, "Montenegro First League"),
    (5385, "Montenegro Second League"),
    (4692, "Slovenian 1. SNL"),
    (5313, "Slovenian 2. SNL"),
    (4828, "Tunisian Ligue 1"),
    (4899, "Chilean Primera B"),
    (4354, "Ukrainian Premier League"),
    (4677, "Ukrainian First League"),
    (4643, "Irish Premier Division"),
    (4757, "Irish First Division"),
    (4741, "Iranian Azadegan League"),
    (4742, "Iranian Persian Gulf Pro League"),
    (5627, "Saudi First Division League"),
    (4668, "Saudi Pro League"),
    (4689, "South Korean K League 1"),
    (4822, "South Korean K League 2"),
    (5639, "South Korean K3 League"),
    (4826, "Bahrain Premier League"),
    (4745, "Kenyan Premier League"),
    (4827, "Nigerian NPFL"),
    (4753, "Algerian Ligue 1"),
    (5987, "Algerian League 2"),
    (4802, "South African Premier Soccer League"),
    (4686, "Ecuadorian Serie A"),
    (4957, "Ecuadorian Serie B"),
    (5215, "Argentina Primera B Metropolitana"),
    (5523, "Argentina Torneo Federal A"),
    (4616, "Argentinian Primera B Nacional"),
    (5524, "Argentina Primera C"),
    (4497, "Colombian Liga DIMAYOR"),
    (4951, "Colombian Torneo DIMAYOR"),
    (4627, "Chilean Primera Division"),
    (5072, "Uruguayan Segunda Division"),

    # Additional TheSportsDB soccer competitions with verified IDs.
    (4330, "Scottish Premier League"),
    (4336, "Greek Super League 1"),
    (4339, "Turkish Super Lig"),
    (4344, "Portuguese Primeira Liga"),
    (4346, "American Major League Soccer"),
    (4347, "Swedish Allsvenskan"),
    (4350, "Mexican Primera League"),
    (4351, "Brazilian Serie A"),
    (4356, "Australian A-League"),
    (4358, "Norwegian Eliteserien"),
    (4394, "Italian Serie B"),
    (4397, "English League 2"),
    (4399, "German 2. Bundesliga"),
    (4400, "Spanish La Liga 2"),
    (4406, "Argentinian Primera Division"),
    (4633, "Japanese J1 League"),
    (4640, "Greek Super League 2"),
    (4641, "Dutch Eerste Divisie"),
    (4675, "Swiss Super League"),
    (4824, "Japanese J2 League"),
]


# ============================================================
# FALLBACK LEAGUE DRAW RATES
# ============================================================

LEAGUE_RATE = {
    "English Premier League": 0.200,
    "Spanish La Liga": 0.400,
    "Italian Serie A": 0.067,
    "Danish Superliga": 0.333,
    "Danish 1st Division": 0.267,
    "Danish 2nd Division": 0.200,
    "Denmark 3rd Division": 0.333,
    "Montenegro First League": 0.333,
    "Montenegro Second League": 0.133,
    "Slovenian 1. SNL": 0.333,
    "Slovenian 2. SNL": 0.133,
    "Tunisian Ligue 1": 0.200,
    "Chilean Primera B": 0.333,
    "Ukrainian Premier League": 0.214,
    "Ukrainian First League": 0.533,
    "Irish Premier Division": 0.467,
    "Irish First Division": 0.267,
    "Iranian Azadegan League": 0.533,
    "Iranian Persian Gulf Pro League": 0.400,
    "Saudi First Division League": 0.400,
    "Saudi Pro League": 0.133,
    "South Korean K League 1": 0.533,
    "South Korean K League 2": 0.200,
    "South Korean K3 League": 0.333,
    "Bahrain Premier League": 0.267,
    "Kenyan Premier League": 0.417,
    "Nigerian NPFL": 0.333,
    "Algerian Ligue 1": 0.267,
    "Algerian League 2": 0.400,
    "South African Premier Soccer League": 0.467,
    "Ecuadorian Serie A": 0.467,
    "Ecuadorian Serie B": 0.267,
    "Argentina Primera B Metropolitana": 0.267,
    "Argentina Torneo Federal A": 0.267,
    "Argentinian Primera B Nacional": 0.400,
    "Argentina Primera C": 0.067,
    "Colombian Liga DIMAYOR": 0.400,
    "Colombian Torneo DIMAYOR": 0.200,
    "Chilean Primera Division": 0.267,
    "Uruguayan Segunda Division": 0.600,
}


# ============================================================
# API REQUEST HANDLER - THESPORTSDB
# ============================================================

def api_request(endpoint, params=None):
    """Make a rate-limited TheSportsDB request with bounded retries.

    If no explicit API key is configured, return immediately instead of
    using the shared demo key or repeatedly retrying an unavailable provider.
    """
    global last_request_time, thesportsdb_disabled_notice_printed

    if not API_KEY or not BASE_URL:
        if not thesportsdb_disabled_notice_printed:
            print(
                "TheSportsDB disabled: THESPORTSDB_API_KEY is not configured. "
                "Football Charts and other available sources remain enabled."
            )
            thesportsdb_disabled_notice_printed = True
        return {}

    url = f"{BASE_URL}/{endpoint}"

    for attempt in range(1, MAX_RETRIES + 1):
        elapsed = time.time() - last_request_time
        if elapsed < REQUEST_DELAY:
            time.sleep(REQUEST_DELAY - elapsed)

        try:
            response = session.get(
                url,
                params=params,
                timeout=REQUEST_TIMEOUT
            )
            last_request_time = time.time()

            if response.status_code == 429:
                # Some provider limits are daily quotas, not short-lived
                # throttles. Retrying those requests only wastes workflow time.
                try:
                    error_payload = response.json()
                except ValueError:
                    error_payload = {}

                error_text = str(error_payload).casefold()
                if "daily_limit" in error_text or "daily limit" in error_text:
                    print(
                        f"TheSportsDB daily request quota has been reached "
                        f"for {endpoint}. Stopping retries for this request."
                    )
                    break

                if attempt >= MAX_RETRIES:
                    print(
                        f"API rate limit reached for {endpoint}; "
                        "retry limit exhausted."
                    )
                    break

                retry_after = response.headers.get("Retry-After")
                try:
                    wait_time = max(5, min(int(retry_after), 60))
                except (TypeError, ValueError):
                    wait_time = min(15 * attempt, 60)

                print(
                    f"API rate limit reached. Waiting {wait_time} "
                    f"seconds before retry {attempt + 1}/{MAX_RETRIES}."
                )
                time.sleep(wait_time)
                continue

            if response.status_code >= 500:
                if attempt >= MAX_RETRIES:
                    print(f"API server error for {endpoint}; retry limit exhausted.")
                    break
                wait_time = 5 * attempt
                print(
                    f"API server error. Retry {attempt + 1}/{MAX_RETRIES} "
                    f"in {wait_time} seconds."
                )
                time.sleep(wait_time)
                continue

            response.raise_for_status()
            data = response.json()
            return data if isinstance(data, dict) else {}

        except (RequestException, ValueError) as error:
            print(f"Request error for {endpoint}: {error}")
            if attempt < MAX_RETRIES:
                time.sleep(3 * attempt)

    print(f"Could not retrieve endpoint: {endpoint}")
    return {}


# ============================================================
# SAFE SCORE CONVERSION
# ============================================================

def to_number(value):

    try:
        if value is None or str(value).strip() == "":
            return None

        return int(value)

    except (TypeError, ValueError):
        return None


# ============================================================
# TEAM NAME NORMALISATION AND MATCHING
# ============================================================

# These are verified/common naming variations, not general
# fuzzy guesses. Add new aliases only after confirming that
# both names refer to the same club.
TEAM_NAME_ALIASES = {
    "brighton": {
        "brighton and hove albion",
    },
    "brighton and hove albion": {
        "brighton",
    },
    "acf fiorentina": {
        "fiorentina",
    },
    "fiorentina": {
        "acf fiorentina",
    },
    "bologna fc 1909": {
        "bologna",
    },
    "bologna": {
        "bologna fc 1909",
    },
    "js kabylie": {
        "jsk",
        "jeunesse sportive de kabylie",
        "jeunesse sportive kabylie",
        "jeunesse sportive de kabylie football club",
    },
    "jsk": {
        "js kabylie",
        "jeunesse sportive de kabylie",
    },
    "jeunesse sportive de kabylie": {
        "js kabylie",
        "jsk",
        "jeunesse sportive kabylie",
    },
    "ipswich town": {
        "ipswich",
        "ipswich town football club",
    },
    "ipswich": {
        "ipswich town",
        "ipswich town football club",
    },
    "cr belouizdad": {
        "chabab riadi belouizdad",
        "chabab riadi de belouizdad",
        "cr belouizdad algiers",
    },
    "chabab riadi belouizdad": {
        "cr belouizdad",
        "chabab riadi de belouizdad",
    },
    "al orobah": {
        "al orubah",
        "al orobah fc",
        "al orubah fc",
    },
    "al orubah": {
        "al orobah",
        "al orobah fc",
        "al orubah fc",
    },
    "al wehda": {
        "al wahda",
        "al wehda mecca",
        "al wahda mecca",
    },
    "al wahda": {
        "al wehda",
        "al wehda mecca",
        "al wahda mecca",
    },
    "al hilal": {
        "al hilal sfc",
        "al hilal riyadh",
    },
    "al hilal sfc": {
        "al hilal",
        "al hilal riyadh",
    },
    "pars jonoubi jam": {
        "pars jonoubi jam bushehr",
    },
    "rayo vallecano": {
        "rayo vallecano de madrid",
    },
    "malaga": {
        "malaga cf",
    },
    "malaga cf": {
        "malaga",
    },
    # Verified naming differences observed in Football Charts match records.
    "leeds united": {"leeds"},
    "leeds": {"leeds united"},
    "tottenham hotspur": {"tottenham"},
    "tottenham": {"tottenham hotspur"},
    "hull city": {"hull"},
    "hull": {"hull city"},
    "coventry city": {"coventry"},
    "coventry": {"coventry city"},
}

# Club suffixes are removed only when they occur as separate
# tokens at the beginning or end of a name.
CLUB_DESIGNATORS = {
    "fc", "cf", "afc", "sc", "fk", "sk",
    "ac", "as", "cd", "ud", "rc",
}


def normalise_name(name):
    """
    Standardise a club name for comparison.

    Removes accents and punctuation, normalises '&', and
    ignores common club designators at the edges.
    """
    if name is None:
        return ""

    value = str(name).strip().casefold()

    value = unicodedata.normalize("NFKD", value)
    value = "".join(
        character
        for character in value
        if not unicodedata.combining(character)
    )

    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)

    tokens = value.split()

    while tokens and tokens[0] in CLUB_DESIGNATORS:
        tokens.pop(0)

    while tokens and tokens[-1] in CLUB_DESIGNATORS:
        tokens.pop()

    return " ".join(tokens)


def team_name_variants(name):
    """Return the normalised name and explicitly configured aliases."""
    normalised = normalise_name(name)

    if not normalised:
        return set()

    variants = {normalised}

    for alias in TEAM_NAME_ALIASES.get(normalised, set()):
        variants.add(normalise_name(alias))

    # Also include aliases that point back to this name.
    for alias, targets in TEAM_NAME_ALIASES.items():
        if normalised in {
            normalise_name(target) for target in targets
        }:
            variants.add(normalise_name(alias))

    return {variant for variant in variants if variant}


def team_name_similarity(name_one, name_two):
    """
    Return a conservative similarity score from 0.0 to 1.0.

    Exact normalised/alias matches score 1.0. Fuzzy matching
    is used only as a candidate-ranking aid; it is not by
    itself enough to accept a short or unrelated club name.
    """
    first = normalise_name(name_one)
    second = normalise_name(name_two)

    if not first or not second:
        return 0.0

    if first == second:
        return 1.0

    if team_name_variants(first).intersection(
        team_name_variants(second)
    ):
        return 1.0

    character_score = SequenceMatcher(
        None, first, second
    ).ratio()

    first_tokens = set(first.split())
    second_tokens = set(second.split())

    if not first_tokens or not second_tokens:
        return character_score

    overlap = len(first_tokens.intersection(second_tokens))
    token_score = (
        2.0 * overlap
        / (len(first_tokens) + len(second_tokens))
    )

    return max(character_score, token_score)


def team_names_match(requested_name, api_team):
    """
    Compare a requested team with a TheSportsDB team record.

    Supports strTeam and comma/semicolon/pipe-separated
    strTeamAlternate values. Exact aliases and conservative
    fuzzy matches are accepted.
    """
    if isinstance(api_team, dict):
        official_name = api_team.get("strTeam") or ""
        alternate = api_team.get("strTeamAlternate") or ""

        candidates = [official_name]
        candidates.extend(
            part.strip()
            for part in re.split(r"[,;|]", str(alternate))
            if part.strip()
        )
    else:
        candidates = [str(api_team or "")]

    requested = normalise_name(requested_name)

    if not requested:
        return False

    for candidate in candidates:
        candidate_normalised = normalise_name(candidate)

        if not candidate_normalised:
            continue

        if team_name_similarity(
            requested, candidate_normalised
        ) >= 0.92:
            return True

    return False


def find_football_charts_team_name(requested_name, valid_matches):
    """
    Find the best supported team-name equivalent in a league's
    Football Charts match records.

    Fuzzy matching requires a high score and meaningful token
    overlap. If the best two different clubs are too close,
    the match is treated as ambiguous and fallback is used.
    """
    available_names = set()

    for match in valid_matches:
        home = match.get("home_team")
        away = match.get("away_team")

        if home:
            available_names.add(str(home).strip())

        if away:
            available_names.add(str(away).strip())

    requested = normalise_name(requested_name)

    if not requested:
        return None

    requested_variants = team_name_variants(requested)
    ranked = []

    for candidate in available_names:
        candidate_normalised = normalise_name(candidate)

        if not candidate_normalised:
            continue

        candidate_variants = team_name_variants(
            candidate_normalised
        )

        if requested_variants.intersection(candidate_variants):
            score = 1.0
        else:
            score = team_name_similarity(
                requested, candidate_normalised
            )

        # For non-alias fuzzy matches, require strong character
        # similarity and at least one shared meaningful token.
        if score < 0.92:
            continue

        requested_tokens = set(requested.split())
        candidate_tokens = set(candidate_normalised.split())

        if score < 1.0:
            shared = requested_tokens.intersection(candidate_tokens)

            if not shared:
                continue

            # Avoid matching short names to longer unrelated names.
            if min(len(requested), len(candidate_normalised)) < 7:
                continue

        ranked.append((score, candidate))

    ranked.sort(
        key=lambda item: (item[0], len(item[1])),
        reverse=True
    )

    if not ranked:
        return None

    best_score, best_name = ranked[0]

    if len(ranked) > 1:
        second_score, second_name = ranked[1]

        same_club_aliases = bool(
            team_name_variants(best_name).intersection(
                team_name_variants(second_name)
            )
        )

        if (
            not same_club_aliases
            and normalise_name(best_name)
            != normalise_name(second_name)
            and best_score - second_score < 0.04
        ):
            print(
                f"Football Charts: ambiguous team match for "
                f"{requested_name}: {best_name} / {second_name}. "
                f"Using TheSportsDB fallback."
            )
            return None

    return best_name, best_score


# ============================================================
# MATCH DATE PARSING
# ============================================================

def parse_match_date(value):
    """Parse common provider date formats; return None if unknown."""
    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    try:
        return datetime.fromisoformat(
            text.replace("Z", "+00:00")
        ).date()
    except ValueError:
        pass

    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], date_format).date()
        except ValueError:
            continue

    return None


def select_recent_fresh_matches(matches, reference_date=None):
    """Select up to the latest N completed matches inside the freshness window.

    Older matches are excluded before calculating team averages. A team may
    use fewer than RECENT_MATCH_LIMIT matches, but never fewer than
    MIN_TEAM_MATCHES; callers must enforce that minimum.
    """
    if reference_date is None:
        reference_date = _utc_now().date()

    cutoff = reference_date - timedelta(days=MAX_STAT_AGE_DAYS)
    selected = []
    seen = set()

    for match in matches or []:
        if not isinstance(match, dict):
            continue
        match_date = parse_match_date(match.get("date"))
        if match_date is None or not (cutoff <= match_date <= reference_date):
            continue

        provider_id = str(
            match.get("event_id") or match.get("match_id") or ""
        ).strip()
        identity = (
            ("id", provider_id) if provider_id else (
                "record",
                match_date.isoformat(),
                normalise_name(match.get("home") or match.get("home_team") or ""),
                normalise_name(match.get("away") or match.get("away_team") or ""),
                match.get("goals", match.get("home_goals")),
                match.get("opponent_goals", match.get("away_goals")),
            )
        )
        if identity in seen:
            continue
        seen.add(identity)
        selected.append((match_date, match))

    selected.sort(key=lambda item: item[0], reverse=True)
    return [match for _, match in selected[:RECENT_MATCH_LIMIT]]


# ============================================================
# FOOTBALL CHARTS TEAM STATISTICS
# IMPROVED NAME MATCHING AND DATA VALIDATION
# ============================================================

def get_football_charts_team_stats(team, league_name):

    league_code = FOOTBALL_CHARTS_LEAGUES.get(
        league_name
    )

    if not league_code:
        return None

    cache_key = (
        league_code,
        normalise_name(team)
    )

    if cache_key in football_charts_team_cache:
        return football_charts_team_cache[cache_key]

    league_data = football_charts_data.get(league_code)

    if not league_data:
        # Do not cache absent provider data; it may be a transient load/API issue.
        return None

    valid_matches = league_data.get("valid_matches", [])

    matched = find_football_charts_team_name(
        team,
        valid_matches
    )

    if not matched:
        print(
            f"Football Charts: no reliable team-name match "
            f"found for {team}. Using TheSportsDB fallback."
        )
        # The league dataset is present and was searched successfully.
        football_charts_team_cache[cache_key] = None
        return None

    matched_name, match_score = matched

    print(
        f"Football Charts team match: {team} -> {matched_name} "
        f"(similarity: {match_score * 100:.1f}%)"
    )

    team_matches_by_id = {}
    today = datetime.now(timezone.utc).date()

    for match in valid_matches:
        if not isinstance(match, dict):
            continue

        match_date_text = str(match.get("date") or "").strip()
        match_date = parse_match_date(match_date_text)

        # A completed-result dataset should not contain future fixtures.
        # Exclude unknown dates rather than accidentally treating them as recent.
        if match_date is None or match_date > today:
            continue

        home_team = match.get("home_team")
        away_team = match.get("away_team")

        if team_names_match(matched_name, home_team):
            team_goals = to_number(match.get("home_goals"))
            opponent_goals = to_number(match.get("away_goals"))
        elif team_names_match(matched_name, away_team):
            team_goals = to_number(match.get("away_goals"))
            opponent_goals = to_number(match.get("home_goals"))
        else:
            continue

        if team_goals is None or opponent_goals is None:
            continue

        record = {
            "date": match_date.isoformat(),
            "goals": team_goals,
            "opponent_goals": opponent_goals,
        }

        # Prevent duplicate provider records from inflating the sample.
        match_id = str(match.get("match_id") or "").strip()
        if match_id:
            dedupe_key = ("id", match_id)
        else:
            dedupe_key = (
                "record", record["date"],
                normalise_name(home_team),
                normalise_name(away_team),
                match.get("home_goals"), match.get("away_goals"),
            )

        team_matches_by_id[dedupe_key] = record

    team_matches = list(team_matches_by_id.values())
    team_matches.sort(
        key=lambda item: item["date"],
        reverse=True
    )

    recent = select_recent_fresh_matches(team_matches)
    if len(recent) < MIN_TEAM_MATCHES:
        print(
            f"Football Charts: insufficient fresh statistics for {team}. "
            f"Matched as {matched_name}; {len(recent)} match(es) are within "
            f"the {MAX_STAT_AGE_DAYS}-day window; minimum required is "
            f"{MIN_TEAM_MATCHES}."
        )
        football_charts_team_cache[cache_key] = None
        return None

    games = len(recent)

    total_goals = sum(
        match["goals"] for match in recent
    )

    total_conceded = sum(
        match["opponent_goals"] for match in recent
    )

    draws = sum(
        1 for match in recent
        if match["goals"] == match["opponent_goals"]
    )

    wins = sum(
        1 for match in recent
        if match["goals"] > match["opponent_goals"]
    )

    stats = {
        "avg": total_goals / games,
        "avg_conceded": total_conceded / games,
        "draw": draws / games,
        "win": wins / games,
        "btts": sum(
            1 for match in recent
            if match["goals"] > 0 and match["opponent_goals"] > 0
        ) / games,
        "games": games,
        "matches_used": games,
        "latest_match_date": recent[0]["date"],
        "oldest_match_date": recent[-1]["date"],
        "matched_team_name": matched_name,
        "source": "Football Charts"
    }

    football_charts_team_cache[cache_key] = stats

    print(
        f"Football Charts statistics for {team}: "
        f"{games} recent matches "
        f"({stats['oldest_match_date']} to {stats['latest_match_date']}), "
        f"average goals {stats['avg']:.2f}, "
        f"average conceded {stats['avg_conceded']:.2f}, "
        f"draw rate {stats['draw'] * 100:.1f}%"
    )

    return stats


# ============================================================
# EFFECTIVE LEAGUE DRAW RATE
# ============================================================

def get_effective_league_rate(league_name):

    league_code = FOOTBALL_CHARTS_LEAGUES.get(
        league_name
    )

    if league_code:

        league_data = football_charts_data.get(
            league_code
        )

        if league_data:

            stats = league_data.get(
                "league_stats", {}
            )

            total_matches = stats.get(
                "total_matches", 0
            )

            draw_rate = stats.get("draw_rate")

            if (
                total_matches >= FOOTBALL_CHARTS_MIN_LEAGUE_MATCHES
                and draw_rate is not None
            ):

                try:
                    draw_rate = float(draw_rate)

                    if 0 <= draw_rate <= 1:

                        return draw_rate

                except (TypeError, ValueError):
                    pass

    fallback_rate = LEAGUE_RATE.get(
        league_name,
        0
    )

    return fallback_rate


# ============================================================
# FIND TEAM ID - THESPORTSDB
# ============================================================

def get_team_id(team, league_id=None):
    """Find a verified TheSportsDB team ID.

    A single search result is not automatically trusted: it must match
    the requested club name. When TheSportsDB supplies a league ID,
    reject a result that explicitly belongs to another league.
    """
    cache_key = (str(league_id or ""), normalise_name(team))

    if cache_key in team_id_cache:
        return team_id_cache[cache_key]

    data = api_request("searchteams.php", {"t": team})
    raw_teams = data.get("teams")

    # Only cache a negative result when the provider returned a valid
    # teams list. An empty/malformed API response may be transient.
    if raw_teams is None:
        return None
    if not isinstance(raw_teams, list):
        return None
    teams = raw_teams

    candidates = []
    expected_league_id = str(league_id or "")

    for item in teams:
        if not isinstance(item, dict) or not team_names_match(team, item):
            continue

        result_league_id = str(item.get("idLeague") or "")
        if expected_league_id and result_league_id and result_league_id != expected_league_id:
            continue

        official_name = item.get("strTeam") or ""
        exact = normalise_name(team) == normalise_name(official_name)
        candidates.append((1 if exact else 0, item))

    if not candidates:
        print(
            f"No verified team ID found for {team}"
            + (f" in league {league_id}." if league_id else ".")
        )
        team_id_cache[cache_key] = None
        return None

    # Prefer an exact official-name match over an alternate-name match.
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)

    # If multiple different clubs remain equally plausible, do not guess.
    best_rank = candidates[0][0]
    best = [item for rank, item in candidates if rank == best_rank]
    distinct_ids = {str(item.get("idTeam") or "") for item in best}
    distinct_ids.discard("")

    if len(distinct_ids) != 1:
        print(f"Ambiguous TheSportsDB team search for {team}; refusing to guess.")
        team_id_cache[cache_key] = None
        return None

    team_id = next(iter(distinct_ids))
    team_id_cache[cache_key] = team_id

    print(f"Found verified team ID for {team}: {team_id}")
    return team_id


# ============================================================
# LEAGUE SEASON DATA - THESPORTSDB
# ============================================================

def get_current_season(league_id, league_name):

    league_key = str(league_id)

    if league_key in league_current_season_cache:
        return league_current_season_cache[league_key]

    data = api_request(
        "lookupleague.php",
        {"id": league_id}
    )

    leagues = data.get("leagues") or []

    if not isinstance(leagues, list) or not leagues:

        print(
            f"Could not identify current season for "
            f"{league_name}."
        )

        league_current_season_cache[league_key] = None

        return None

    current_season = leagues[0].get(
        "strCurrentSeason"
    )

    if not current_season:

        print(
            f"Current season is missing for {league_name}."
        )

        league_current_season_cache[league_key] = None

        return None

    current_season = str(current_season).strip()

    league_current_season_cache[league_key] = current_season

    print(
        f"Current season for {league_name}: "
        f"{current_season}"
    )

    return current_season


def get_previous_season(current_season):

    season = str(current_season).strip()

    if "-" in season:

        parts = season.split("-")

        if len(parts) == 2 and all(
            part.isdigit() for part in parts
        ):

            start_year = int(parts[0])
            end_year = int(parts[1])

            return (
                f"{start_year - 1}-"
                f"{end_year - 1}"
            )

    if season.isdigit() and len(season) == 4:
        return str(int(season) - 1)

    return None


def get_league_season_events(
    league_id,
    league_name,
    season
):

    cache_key = (
        str(league_id),
        str(season)
    )

    if cache_key in league_season_cache:
        return league_season_cache[cache_key]

    data = api_request(
        "eventsseason.php",
        {
            "id": league_id,
            "s": season
        }
    )

    events = data.get("events") or []

    if not isinstance(events, list):
        events = []

    league_season_cache[cache_key] = events

    print(
        f"Season records retrieved for {league_name} "
        f"({season}): {len(events)}"
    )

    return events


# ============================================================
# EXTRACT COMPLETED MATCHES FOR ONE TEAM
# ============================================================

def extract_team_matches(events, team, team_id):

    if not isinstance(events, list):
        return []

    team_id = str(team_id or "")

    requested_name = normalise_name(team)

    today = datetime.now(timezone.utc).date()

    valid_matches = []

    unfinished_statuses = {
        "not started",
        "scheduled",
        "postponed",
        "cancelled",
        "canceled",
        "abandoned",
        "live",
        "in progress",
        "1h",
        "2h",
        "ht",
        "half time",
        "extra time",
        "penalties"
    }

    for event in events:

        if not isinstance(event, dict):
            continue

        home_score = to_number(
            event.get("intHomeScore")
        )

        away_score = to_number(
            event.get("intAwayScore")
        )

        if home_score is None or away_score is None:
            continue

        date_text = str(
            event.get("dateEvent") or ""
        ).strip()

        try:
            match_date = datetime.strptime(
                date_text,
                "%Y-%m-%d"
            ).date()

        except ValueError:
            continue

        if match_date > today:
            continue

        status = str(
            event.get("strStatus") or ""
        ).strip().casefold()

        if status in unfinished_statuses:
            continue

        home_id = str(
            event.get("idHomeTeam") or ""
        )

        away_id = str(
            event.get("idAwayTeam") or ""
        )

        home_name = str(
            event.get("strHomeTeam") or ""
        )

        away_name = str(
            event.get("strAwayTeam") or ""
        )

        if team_id and home_id == team_id:

            team_goals = home_score
            opponent_goals = away_score

        elif team_id and away_id == team_id:

            team_goals = away_score
            opponent_goals = home_score

        else:

            if (
                not home_id
                and team_names_match(team, home_name)
            ):

                team_goals = home_score
                opponent_goals = away_score

            elif (
                not away_id
                and team_names_match(team, away_name)
            ):

                team_goals = away_score
                opponent_goals = home_score

            else:
                continue

        valid_matches.append({
            "event_id": str(
                event.get("idEvent") or ""
            ),
            "date": date_text,
            "home": normalise_name(home_name),
            "away": normalise_name(away_name),
            "goals": team_goals,
            "opponent_goals": opponent_goals
        })

    return valid_matches


# ============================================================
# GET TEAM MATCHES FROM CURRENT AND PREVIOUS SEASONS
# ============================================================

def get_team_season_matches(
    team,
    team_id,
    league_id,
    league_name
):

    current_season = get_current_season(
        league_id,
        league_name
    )

    if not current_season:
        return []

    events = get_league_season_events(
        league_id,
        league_name,
        current_season
    )

    matches = extract_team_matches(
        events,
        team,
        team_id
    )

    if (
        len(matches) < RECENT_MATCH_LIMIT
        and SEASON_FALLBACK_ENABLED
    ):

        previous_season = get_previous_season(
            current_season
        )

        if previous_season:

            previous_events = get_league_season_events(
                league_id,
                league_name,
                previous_season
            )

            previous_matches = extract_team_matches(
                previous_events,
                team,
                team_id
            )

            matches.extend(previous_matches)

    unique = {}

    for match in matches:

        key = (
            match.get("event_id")
            or (
                match["date"],
                match["home"],
                match["away"]
            )
        )

        unique[key] = match

    matches = list(unique.values())

    matches.sort(
        key=lambda item: item["date"],
        reverse=True
    )

    return matches


# ============================================================
# RECENT TEAM STATISTICS
# FOOTBALL CHARTS FIRST, THESPORTSDB FALLBACK
# ============================================================

def get_stats(
    team,
    team_id,
    league_id,
    league_name
):
    negative_key = (str(league_id), normalise_name(team))
    if negative_key in team_stats_miss_cache:
        return None

    # First choice: Football Charts.
    football_stats = get_football_charts_team_stats(
        team,
        league_name
    )

    if football_stats:
        return football_stats

    # Second choice: TheSportsDB. Do not attempt lookups when the optional
    # provider is disabled; cache the miss so repeated fixtures stay fast.
    if not API_KEY or not BASE_URL:
        team_stats_miss_cache.add(negative_key)
        print(
            f"Statistics unavailable for {team}: no Football Charts match "
            "and TheSportsDB API key is not configured."
        )
        return None

    if not team_id:
        team_id = get_team_id(team, league_id)

    if not team_id:
        team_stats_miss_cache.add(negative_key)
        print(
            f"Cannot retrieve statistics: verified team ID missing "
            f"for {team}."
        )
        return None

    cache_key = (
        str(league_id),
        str(team_id)
    )

    if cache_key in team_stats_cache:
        return team_stats_cache[cache_key]

    matches = get_team_season_matches(
        team,
        team_id,
        league_id,
        league_name
    )

    recent = select_recent_fresh_matches(matches)
    games = len(recent)

    if games < MIN_TEAM_MATCHES:
        print(
            f"Insufficient fresh statistics for {team}: {games} match(es) "
            f"within the {MAX_STAT_AGE_DAYS}-day window; "
            f"minimum required is {MIN_TEAM_MATCHES}."
        )
        team_stats_miss_cache.add(negative_key)
        return None

    total_goals = sum(
        match["goals"] for match in recent
    )

    total_conceded = sum(
        match["opponent_goals"] for match in recent
    )

    draws = sum(
        1 for match in recent
        if match["goals"] == match["opponent_goals"]
    )

    wins = sum(
        1 for match in recent
        if match["goals"] > match["opponent_goals"]
    )

    stats = {
        "avg": total_goals / games,
        "avg_conceded": total_conceded / games,
        "draw": draws / games,
        "win": wins / games,
        "btts": sum(
            1 for match in recent
            if match["goals"] > 0 and match["opponent_goals"] > 0
        ) / games,
        "games": games,
        "matches_used": games,
        "latest_match_date": recent[0]["date"],
        "oldest_match_date": recent[-1]["date"],
        "source": "TheSportsDB"
    }

    team_stats_cache[cache_key] = stats

    print(
        f"TheSportsDB statistics for {team}: "
        f"{games} recent matches used "
        f"({stats['oldest_match_date']} to {stats['latest_match_date']}), "
        f"average goals scored {stats['avg']:.2f}, "
        f"average conceded {stats['avg_conceded']:.2f}, "
        f"draw rate {stats['draw'] * 100:.1f}%, "
        f"win rate {stats['win'] * 100:.1f}%"
    )

    return stats


# ============================================================
# POISSON PROBABILITY
# ============================================================

def poisson_p(k, lam):

    return (
        math.exp(-lam)
        * (lam ** k)
        / math.factorial(k)
    )


# ============================================================
# FOUR-CONDITION DRAW SCREENING MODEL
# DO NOT CHANGE THESE FOUR CONDITIONS
# ============================================================

def screen(home_stats, away_stats, league_rate):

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
            home_stats["win"] - away_stats["win"]
        ) * 400
        + abs(home_xg - away_xg) * 50
    )

    z = (
        -1.2
        + 2.1 * league_rate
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

    logistic_score = 1 / (
        1 + math.exp(-z)
    )

    final_score = (
        0.5 * poisson_draw
        + 0.5 * logistic_score
    ) * 100

    # CONDITION 1
    condition_1 = league_rate >= 0.24

    # CONDITION 2
    condition_2 = poisson_draw >= 0.25

    # CONDITION 3
    condition_3 = elo_difference < 75

    # CONDITION 4
    condition_4 = final_score >= 34

    passed = sum([
        condition_1,
        condition_2,
        condition_3,
        condition_4
    ])

    conditions = {
        "league_rate": condition_1,
        "poisson": condition_2,
        "elo": condition_3,
        "score": condition_4
    }

    return (
        final_score,
        passed,
        elo_difference,
        poisson_draw,
        conditions
    )


# ============================================================
# UPCOMING FIXTURES FROM ALL 40 LEAGUES
# ============================================================

def get_fixtures():

    fixtures = []

    today = datetime.now(timezone.utc).date()

    ordered_leagues = sorted(
        LEAGUES,
        key=lambda item: get_effective_league_rate(
            item[1]
        ),
        reverse=True
    )

    print(
        f"Retrieving fixtures from "
        f"{len(ordered_leagues)} competitions..."
    )

    leagues_with_fixtures = 0

    for number, (league_id, league_name) in enumerate(
        ordered_leagues,
        1
    ):

        print(
            f"\n[{number}/{len(ordered_leagues)}] "
            f"{league_name}"
        )

        data = api_request(
            "eventsnextleague.php",
            {"id": league_id}
        )

        events = data.get("events") or []

        if not isinstance(events, list):

            print("Invalid fixture response.")
            continue

        league_count = 0

        effective_rate = get_effective_league_rate(
            league_name
        )

        for event in events:

            if not isinstance(event, dict):
                continue

            try:

                date_text = event.get(
                    "dateEvent",
                    ""
                )

                match_date = datetime.strptime(
                    date_text,
                    "%Y-%m-%d"
                ).date()

                days_until_match = (
                    match_date - today
                ).days

                if not 0 <= days_until_match <= DAYS_AHEAD:
                    continue

                postponed = str(
                    event.get("strPostponed", "")
                ).strip().casefold()

                if postponed == "yes":
                    continue

                status = str(
                    event.get("strStatus", "")
                ).strip().casefold()

                if status in (
                    "postponed",
                    "cancelled",
                    "canceled",
                    "abandoned"
                ):
                    continue

                home = event.get("strHomeTeam")
                away = event.get("strAwayTeam")

                if not home or not away:
                    continue

                fixtures.append({
                    "match": f"{home} vs {away}",
                    "league": league_name,
                    "league_id": league_id,
                    "home": home,
                    "away": away,
                    "home_id": event.get("idHomeTeam"),
                    "away_id": event.get("idAwayTeam"),
                    "date": date_text,
                    "league_rate": effective_rate
                })

                league_count += 1

            except (ValueError, TypeError):
                continue

        if league_count:
            leagues_with_fixtures += 1

        print(
            f"Upcoming fixtures found: {league_count}"
        )

    # Remove duplicate records.
    unique_fixtures = {}

    for fixture in fixtures:

        key = (
            fixture["league"],
            normalise_name(fixture["home"]),
            normalise_name(fixture["away"]),
            fixture["date"]
        )

        unique_fixtures[key] = fixture

    fixtures = list(unique_fixtures.values())

    print("\n" + "=" * 55)
    print("FIXTURE RETRIEVAL SUMMARY")
    print("=" * 55)

    print(
        f"Competitions monitored: {len(LEAGUES)}"
    )

    print(
        f"Competitions with upcoming fixtures: "
        f"{leagues_with_fixtures}"
    )

    print(
        f"Total unique upcoming fixtures: "
        f"{len(fixtures)}"
    )

    return fixtures


# ============================================================
# LOAD FOOTBALL CHARTS DATA
# ============================================================

def load_football_charts():

    global football_charts_data
    global football_charts_enabled

    print("\n" + "=" * 55)
    print("LOADING FOOTBALL CHARTS STATISTICS")
    print("=" * 55)

    football_charts_data = {}
    football_charts_enabled = False

    try:

        data = get_football_charts_stats()

        if not isinstance(data, dict):
            raise ValueError(
                "Football Charts returned an invalid data structure."
            )

        football_charts_data = data

        football_charts_enabled = bool(data)

        print(
            f"\nFootball Charts successfully loaded "
            f"{len(data)}/"
            f"{len(FOOTBALL_CHARTS_LEAGUES)} "
            f"supported leagues."
        )

        if football_charts_enabled:
            return True

        print(
            "No Football Charts league data was returned."
        )

        return False

    except Exception as error:

        football_charts_data = {}
        football_charts_enabled = False

        print(
            "\nFootball Charts unavailable. "
            "TheSportsDB will be used as the statistics provider."
        )

        print(f"Reason: {error}")

        return False


# ============================================================
# DATA FRESHNESS AND ADDITIONAL MARKET SCREENS
# ============================================================

def stats_are_fresh(stats):
    """Validate that every match used is inside the configured freshness window."""
    if not isinstance(stats, dict):
        return False

    try:
        latest = datetime.strptime(
            str(stats.get("latest_match_date"))[:10], "%Y-%m-%d"
        ).date()
        oldest = datetime.strptime(
            str(stats.get("oldest_match_date"))[:10], "%Y-%m-%d"
        ).date()
    except (TypeError, ValueError):
        return False

    matches_used = stats.get("matches_used", stats.get("games", 0))
    try:
        matches_used = int(matches_used)
    except (TypeError, ValueError):
        return False

    today = datetime.now(timezone.utc).date()
    latest_age = (today - latest).days
    oldest_age = (today - oldest).days

    return (
        matches_used >= MIN_TEAM_MATCHES
        and oldest <= latest
        and 0 <= latest_age <= MAX_STAT_AGE_DAYS
        and 0 <= oldest_age <= MAX_STAT_AGE_DAYS
    )


def additional_market_scores(home_stats, away_stats):
    """Return independent experimental non-draw and BTTS screening scores."""
    home_draw = float(home_stats.get("draw", 0))
    away_draw = float(away_stats.get("draw", 0))
    home_win = float(home_stats.get("win", 0))
    away_win = float(away_stats.get("win", 0))

    # A non-draw score requires positive decisive-result evidence from both
    # teams; simply failing the draw screen is not sufficient.
    decisive_rate = 1.0 - ((home_draw + away_draw) / 2.0)
    win_activity = (home_win + away_win) / 2.0
    scoring_activity = min(
        1.0,
        (float(home_stats.get("avg", 0)) + float(away_stats.get("avg", 0))) / 3.0
    )
    non_draw_score = 100.0 * (
        0.50 * decisive_rate + 0.30 * win_activity + 0.20 * scoring_activity
    )

    home_btts = float(home_stats.get("btts", 0))
    away_btts = float(away_stats.get("btts", 0))
    home_attack = min(1.0, float(home_stats.get("avg", 0)) / 1.5)
    away_attack = min(1.0, float(away_stats.get("avg", 0)) / 1.5)
    home_defence = min(1.0, float(home_stats.get("avg_conceded", 0)) / 1.2)
    away_defence = min(1.0, float(away_stats.get("avg_conceded", 0)) / 1.2)
    btts_score = 100.0 * (
        0.50 * ((home_btts + away_btts) / 2.0)
        + 0.25 * ((home_attack + away_attack) / 2.0)
        + 0.25 * ((home_defence + away_defence) / 2.0)
    )
    return round(non_draw_score, 1), round(btts_score, 1)


# ============================================================
# GENERATE DRAW PREDICTIONS
# ============================================================

def generate_predictions():

    print("\n" + "=" * 55)
    print("DRAWORACLE - 40-LEAGUE PREDICTION ENGINE")
    print("=" * 55)

    load_football_charts()
    fixtures = get_fixtures()

    draw_results = []
    non_draw_results = []
    btts_results = []
    skipped = 0
    stale = 0

    print("\nStarting fixture analysis...")

    for number, fixture in enumerate(fixtures, 1):
        print(f"\nAnalysing [{number}/{len(fixtures)}]: {fixture['match']}")

        home_stats = get_stats(
            fixture["home"], fixture.get("home_id"),
            fixture["league_id"], fixture["league"]
        )
        away_stats = get_stats(
            fixture["away"], fixture.get("away_id"),
            fixture["league_id"], fixture["league"]
        )

        if not home_stats or not away_stats:
            print("Skipping: reliable statistics not available for both teams.")
            skipped += 1
            continue

        if not stats_are_fresh(home_stats) or not stats_are_fresh(away_stats):
            print(
                "Skipping: at least one team's latest statistics are older "
                f"than {MAX_STAT_AGE_DAYS} days or have an invalid date."
            )
            stale += 1
            continue

        rate = fixture["league_rate"]
        final_score, passed, elo_difference, poisson_draw, conditions = screen(
            home_stats, away_stats, rate
        )
        non_draw_score, btts_score = additional_market_scores(
            home_stats, away_stats
        )

        common = {
            "match": fixture["match"],
            "league": fixture["league"],
            "date": fixture["date"],
            "home_matches": home_stats.get("matches_used", home_stats.get("games", 0)),
            "away_matches": away_stats.get("matches_used", away_stats.get("games", 0)),
            "home_latest_match": home_stats.get("latest_match_date", "Unknown"),
            "away_latest_match": away_stats.get("latest_match_date", "Unknown"),
            "home_btts_rate": round(float(home_stats.get("btts", 0)) * 100, 1),
            "away_btts_rate": round(float(away_stats.get("btts", 0)) * 100, 1),
            "home_source": home_stats.get("source", "Unknown"),
            "away_source": away_stats.get("source", "Unknown"),
        }

        print(f"League draw rate: {rate * 100:.1f}%")
        print(f"Poisson draw estimate: {poisson_draw * 100:.1f}%")
        print(f"Elo-like difference: {elo_difference:.2f}")
        print(f"Draw screening score: {final_score:.1f}% ({passed}/4 conditions)")
        print(f"Non-draw screening score: {non_draw_score:.1f}%")
        print(f"GG/BTTS screening score: {btts_score:.1f}%")

        if passed == MINIMUM_PASSED_CONDITIONS:
            draw_results.append({
                **common,
                "score": round(final_score, 1),
                "elo_difference": round(elo_difference, 2),
                "league_draw_rate": round(rate * 100, 1),
                "poisson_draw": round(poisson_draw * 100, 1),
                "conditions_passed": passed,
            })

        # Independent qualification: both teams must show meaningful recent
        # decisive-result activity; a draw-screen failure alone never qualifies.
        if (
            non_draw_score >= 55.0
            and (home_stats.get("win", 0) + away_stats.get("win", 0)) / 2 >= 0.20
            and (home_stats.get("draw", 0) + away_stats.get("draw", 0)) / 2 <= 0.55
        ):
            non_draw_results.append({**common, "score": non_draw_score})

        # GG means both teams to score (BTTS Yes); require evidence from both.
        if (
            btts_score >= 55.0
            and home_stats.get("btts", 0) >= 0.30
            and away_stats.get("btts", 0) >= 0.30
            and home_stats.get("avg", 0) >= 0.65
            and away_stats.get("avg", 0) >= 0.65
        ):
            btts_results.append({**common, "score": btts_score})

    draw_results.sort(key=lambda item: item["score"], reverse=True)
    non_draw_results.sort(key=lambda item: item["score"], reverse=True)
    btts_results.sort(key=lambda item: item["score"], reverse=True)

    report = {
        "draws": draw_results[:MAX_PREDICTIONS],
        "non_draws": non_draw_results[:MAX_PREDICTIONS],
        "btts": btts_results[:MAX_PREDICTIONS],
        "fixtures_examined": len(fixtures),
        "fixtures_skipped": skipped,
        "fixtures_stale": stale,
        "max_stat_age_days": MAX_STAT_AGE_DAYS,
    }

    print("\n" + "=" * 55)
    print("DRAWORACLE FINAL REPORT")
    print("=" * 55)
    print(f"Competitions monitored: {len(LEAGUES)}")
    print(f"Fixtures examined: {len(fixtures)}")
    print(f"Fixtures skipped for missing statistics: {skipped}")
    print(f"Fixtures skipped for stale statistics: {stale}")
    print(f"Maximum statistics age: {MAX_STAT_AGE_DAYS} days")
    print(f"Draw candidates: {len(report['draws'])}")
    print(f"Non-draw candidates: {len(report['non_draws'])}")
    print(f"GG/BTTS candidates: {len(report['btts'])}")

    for key, heading in (
        ("draws", "MOST LIKELY DRAWS"),
        ("non_draws", "MOST LIKELY NON-DRAWS"),
        ("btts", "MOST LIKELY GG / BTTS YES"),
    ):
        print(f"\n{heading}")
        for index, item in enumerate(report[key], 1):
            print(
                f"{index}. {item['match']} | {item['league']} | "
                f"{item['date']} | Score: {item['score']:.1f}%"
            )
        if not report[key]:
            print("No matches met this category's screening criteria.")

    print("\nNOTE: Scores are experimental screening scores, not calibrated probabilities.")
    return report



# ============================================================
# DRAWORACLE INTEGRATED VALUE ENGINE
# Markets: Home or Draw (1X), BTTS Yes, Over 2.5 Goals
# Existing ranking scores are NOT used as probabilities.
# Probabilities below are provisional Poisson estimates and
# must be paper-tested and calibrated before real-money use.
# ============================================================

PROPLINE_BASE_URL = "https://api.prop-line.com/v1"
PROPLINE_BOOKMAKERS = ("sportybet_ng", "bet9ja")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VALUE_HISTORY_FILE = os.path.abspath(os.getenv("DRAWORACLE_VALUE_HISTORY_FILE", os.path.join(BASE_DIR, "value_history.csv")))
VALUE_THRESHOLDS = {
    "home_or_draw_1x": 0.80,
    "btts_yes": 0.68,
    "over_2_5": 0.68,
}
VALUE_MARKET_LABELS = {
    "home_or_draw_1x": "Home or Draw (1X)",
    "btts_yes": "GG Yes",
    "over_2_5": "Over 2.5 Goals",
}
VALUE_HISTORY_FIELDS = [
    "prediction_id", "provider_event_id", "thesportsdb_event_id",
    "sport_key", "league", "home", "away", "kickoff_utc",
    "bookmaker", "market", "selection", "model_probability",
    "minimum_probability", "american_odds", "decimal_odds",
    "implied_probability", "expected_value", "qualifies",
    "status", "actual_home_goals", "actual_away_goals",
    "hit", "profit_units", "created_at_utc", "settled_at_utc",
    "settlement_note",
]
VALUE_FINAL_STATUSES = {
    "ft", "full time", "match finished", "finished",
    "after extra time", "aet", "penalties", "after penalties",
    "ended", "complete", "completed",
}

# PropLine competition keys are mapped to TheSportsDB league names.
# The catalogue is discovered from PropLine and TheSportsDB at runtime;
# this alias table only resolves differences in competition naming.
PROPLINE_LEAGUE_ALIASES = {
    "soccer_epl": ["English Premier League"],
    "soccer_la_liga": ["Spanish La Liga"],
    "soccer_serie_a": ["Italian Serie A"],
    "soccer_bundesliga": ["German Bundesliga", "German Bundesliga 1"],
    "soccer_ligue_1": ["French Ligue 1"],
    "soccer_mls": ["American Major League Soccer", "Major League Soccer"],
    "soccer_championship": ["English League Championship", "English Championship"],
    "soccer_eredivisie": ["Dutch Eredivisie"],
    "soccer_liga_mx": ["Mexican Primera League", "Mexican Primera Division", "Liga MX"],
    "soccer_primeira_liga": ["Portuguese Primeira Liga"],
    "soccer_brasileirao": ["Brazilian Serie A", "Campeonato Brasileiro Serie A"],
    "soccer_argentina_primera": ["Argentinian Primera Division", "Argentine Primera Division"],
    "soccer_scottish_premiership": ["Scottish Premier League", "Scottish Premiership"],
    "soccer_eliteserien": ["Norwegian Eliteserien", "Eliteserien"],
    "soccer_saudi_pro": ["Saudi Pro League", "Saudi-Arabian Pro League"],
    "soccer_japan_j_league": ["Japanese J1 League", "J1 League"],
    "soccer_turkey_super_lig": ["Turkish Super Lig"],
    "soccer_belgium_pro_league": ["Belgian Pro League"],
    "soccer_sweden_allsvenskan": ["Swedish Allsvenskan", "Allsvenskan"],
    "soccer_greek_super_league": ["Greek Super League 1", "Greek Superleague Greece", "Greek Super League"],
    "soccer_swiss_super_league": ["Swiss Super League"],
    "soccer_a_league": ["Australian A-League", "A-League"],
    "soccer_uefa_champions_league": ["UEFA Champions League"],
    "soccer_copa_libertadores": ["Copa Libertadores"],
    "soccer_copa_sudamericana": ["Copa Sudamericana"],
    "soccer_uefa_europa_league": ["UEFA Europa League"],
    "soccer_uefa_conference_league": ["UEFA Conference League", "UEFA Europa Conference League"],
    "soccer_uefa_nations_league": ["UEFA Nations League"],
    "soccer_fifa_world_cup": ["FIFA World Cup"],
    "soccer_germany_bundesliga2": ["German 2. Bundesliga", "2. Bundesliga"],
    "soccer_spain_segunda_division": ["Spanish La Liga 2", "Spanish Segunda Division", "Segunda Division"],
    "soccer_italy_serie_b": ["Italian Serie B"],
    "soccer_england_league2": ["English League 2", "English League Two"],
    "soccer_japan_j2_league": ["Japanese J2 League", "J2 League"],
    "soccer_netherlands_eerste_divisie": ["Dutch Eerste Divisie"],
    "soccer_england_efl_cup": ["EFL Cup", "English League Cup"],
    "soccer_spain_copa_del_rey": ["Copa del Rey", "Spanish Copa del Rey"],
    "soccer_italy_coppa_italia": ["Coppa Italia", "Italian Coppa Italia"],
    "soccer_turkey_cup": ["Turkish Cup"],
    "soccer_greek_super_league_2": ["Greek Super League 2"],
    "soccer_fa_cup": ["FA Cup", "English FA Cup"],
    "soccer_france_coupe_de_france": ["Coupe de France", "French Coupe de France"],
}

def _utc_now():
    return datetime.now(timezone.utc)

def _iso_utc(value):
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return str(value)

def _response_items(payload, key):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        value = payload.get(key)
        return value if isinstance(value, list) else []
    return []

def _propline_get(path, params=None):
    api_key = os.getenv("PROPLINE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PROPLINE_API_KEY is missing from the environment.")
    headers = {"X-API-Key": api_key, "Accept": "application/json"}
    response = requests.get(
        f"{PROPLINE_BASE_URL}{path}",
        headers=headers,
        params=params,
        timeout=45,
    )
    remaining = response.headers.get("X-Daily-Remaining")
    if remaining is not None:
        print(f"PropLine daily requests remaining: {remaining}")
    if response.status_code == 429:
        raise RuntimeError("PropLine rate limit reached; stopping further odds requests.")
    response.raise_for_status()
    return response.json()

def get_propline_soccer_competitions():
    payload = _propline_get("/sports")
    sports = _response_items(payload, "sports")
    return [
        item for item in sports
        if isinstance(item, dict)
        and str(item.get("key", "")).casefold().startswith("soccer_")
    ]

def get_thesportsdb_soccer_leagues():
    """Combine the live catalogue with DrawOracle's existing verified league IDs.

    The live catalogue can be incomplete on some API responses. The curated
    LEAGUES entries are a fallback catalogue, not a limit on discovered feeds.
    Live records take precedence when an ID or normalised league name overlaps.
    """
    payload = api_request("all_leagues.php")
    live_leagues = payload.get("leagues") or []

    combined = []
    seen_ids = set()
    seen_names = set()

    for item in live_leagues:
        if not isinstance(item, dict):
            continue
        if str(item.get("strSport", "")).casefold() != "soccer":
            continue
        league_id = str(item.get("idLeague") or "").strip()
        league_name = str(item.get("strLeague") or "").strip()
        if not league_id or not league_name:
            continue
        name_key = normalise_name(league_name)
        if league_id in seen_ids or name_key in seen_names:
            continue
        combined.append({
            **item,
            "idLeague": league_id,
            "strLeague": league_name,
            "strSport": "Soccer",
        })
        seen_ids.add(league_id)
        seen_names.add(name_key)

    for league_id, league_name in LEAGUES:
        league_id = str(league_id).strip()
        league_name = str(league_name).strip()
        name_key = normalise_name(league_name)
        if not league_id or not name_key:
            continue
        if league_id in seen_ids or name_key in seen_names:
            continue
        combined.append({
            "idLeague": league_id,
            "strLeague": league_name,
            "strSport": "Soccer",
        })
        seen_ids.add(league_id)
        seen_names.add(name_key)

    return combined

def resolve_thesportsdb_league(sport, leagues):
    """Resolve exact verified names, including TheSportsDB alternate names.

    No fuzzy matching is used: similarly named competition tiers must never
    be conflated. Alternate names are split into individual exact candidates.
    """
    key = str(sport.get("key") or "").strip()
    title = str(sport.get("title") or sport.get("name") or "").strip()
    candidates = []
    if title:
        candidates.append(title)
    candidates.extend(PROPLINE_LEAGUE_ALIASES.get(key, []))

    wanted_names = {
        normalise_name(candidate)
        for candidate in candidates
        if normalise_name(candidate)
    }
    if not wanted_names:
        return None

    matches = []
    seen_ids = set()
    for league in leagues:
        if not isinstance(league, dict):
            continue
        if str(league.get("strSport") or "Soccer").casefold() != "soccer":
            continue

        names = {normalise_name(league.get("strLeague"))}
        alternate = str(league.get("strLeagueAlternate") or "")
        names.update(
            normalise_name(part)
            for part in re.split(r"[,;|]", alternate)
            if normalise_name(part)
        )
        if wanted_names.intersection(names):
            league_id = str(league.get("idLeague") or "").strip()
            if league_id and league_id not in seen_ids:
                matches.append(league)
                seen_ids.add(league_id)

    # One unique league ID is acceptable; multiple matches are ambiguous.
    return matches[0] if len(matches) == 1 else None

def american_to_decimal(american_odds):
    try:
        value = float(american_odds)
    except (TypeError, ValueError):
        return None
    if value == 0:
        return None
    if value > 0:
        return 1.0 + value / 100.0
    return 1.0 + 100.0 / abs(value)

def poisson_distribution(lam, max_goals=12):
    lam = max(0.05, min(float(lam), 5.0))
    probabilities = [poisson_p(k, lam) for k in range(max_goals)]
    probabilities.append(max(0.0, 1.0 - sum(probabilities)))
    total = sum(probabilities)
    return [value / total for value in probabilities]

def calculate_market_probabilities(home_stats, away_stats):
    # Attack-versus-defence rates with a modest home advantage.
    home_attack = max(0.05, float(home_stats.get("avg", 0)))
    away_defence = max(0.05, float(away_stats.get("avg_conceded", 0)))
    away_attack = max(0.05, float(away_stats.get("avg", 0)))
    home_defence = max(0.05, float(home_stats.get("avg_conceded", 0)))

    home_lambda = max(0.20, min(math.sqrt(home_attack * away_defence) * 1.10, 4.0))
    away_lambda = max(0.20, min(math.sqrt(away_attack * home_defence) * 0.95, 4.0))

    home_probs = poisson_distribution(home_lambda)
    away_probs = poisson_distribution(away_lambda)

    p_home_or_draw = 0.0
    p_btts = 0.0
    p_over_25 = 0.0

    for home_goals, p_home in enumerate(home_probs):
        for away_goals, p_away in enumerate(away_probs):
            joint = p_home * p_away
            if home_goals >= away_goals:
                p_home_or_draw += joint
            if home_goals > 0 and away_goals > 0:
                p_btts += joint
            if home_goals + away_goals >= 3:
                p_over_25 += joint

    return {
        "home_or_draw_1x": max(0.0, min(1.0, p_home_or_draw)),
        "btts_yes": max(0.0, min(1.0, p_btts)),
        "over_2_5": max(0.0, min(1.0, p_over_25)),
        "home_expected_goals": home_lambda,
        "away_expected_goals": away_lambda,
        "probability_method": "Independent Poisson from recent team scoring/conceding averages",
        "probability_status": "PROVISIONAL_UNCALIBRATED",
    }

def _outcome_price(outcome):
    if not isinstance(outcome, dict):
        return None
    return outcome.get("price")

def extract_bookmaker_market_prices(bookmaker, home, away):
    found = {}
    for market in bookmaker.get("markets", []) or []:
        if not isinstance(market, dict):
            continue
        market_key = str(market.get("key") or "").casefold()
        outcomes = market.get("outcomes", []) or []

        if market_key == "double_chance":
            for outcome in outcomes:
                name = str(outcome.get("name") or "").strip()
                normalized = normalise_name(name)
                if normalized in {"1x", "home or draw"}:
                    found["home_or_draw_1x"] = _outcome_price(outcome)
                    continue
                parts = [part.strip() for part in name.split("/") if part.strip()]
                has_draw = any("draw" in part.casefold() for part in parts)
                has_home = any(team_names_match(home, part) for part in parts)
                has_away = any(team_names_match(away, part) for part in parts)
                if has_home and has_draw and not has_away:
                    found["home_or_draw_1x"] = _outcome_price(outcome)

        elif market_key in {"both_teams_to_score", "btts"}:
            for outcome in outcomes:
                name = str(outcome.get("name") or "").strip().casefold()
                if name in {"yes", "gg", "both teams to score yes"}:
                    found["btts_yes"] = _outcome_price(outcome)

        elif market_key == "totals":
            # Only match totals are accepted; team-specific totals are different markets.
            if market.get("team") not in (None, ""):
                continue
            for outcome in outcomes:
                name = str(outcome.get("name") or "").strip().casefold()
                point = outcome.get("point")
                try:
                    is_25 = abs(float(point) - 2.5) < 0.0001
                except (TypeError, ValueError):
                    is_25 = False
                if is_25 and name == "over":
                    found["over_2_5"] = _outcome_price(outcome)
    return found

def _kickoff_is_upcoming(value):
    try:
        kickoff = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        return kickoff > _utc_now()
    except (TypeError, ValueError):
        return False

def build_thesportsdb_event_index(league_id):
    league_key = str(league_id)
    if league_key in thesportsdb_event_index_cache:
        return thesportsdb_event_index_cache[league_key]

    payload = api_request("eventsnextleague.php", {"id": league_id})
    events = payload.get("events") or []
    index = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        home = normalise_name(event.get("strHomeTeam"))
        away = normalise_name(event.get("strAwayTeam"))
        date_text = str(event.get("dateEvent") or "")
        if home and away and date_text:
            index[(home, away, date_text)] = str(event.get("idEvent") or "")
    # Cache even an empty, valid event list to avoid duplicate calls for
    # PropLine aliases resolving to the same historical league.
    thesportsdb_event_index_cache[league_key] = index
    return index

def find_thesportsdb_event_id(index, home, away, kickoff):
    try:
        match_date = datetime.fromisoformat(str(kickoff).replace("Z", "+00:00")).date().isoformat()
    except (TypeError, ValueError):
        return ""
    return index.get((normalise_name(home), normalise_name(away), match_date), "")

def fetch_odds_events(sport_key):
    params = {
        "markets": "double_chance,both_teams_to_score,totals",
        "bookmakers": ",".join(PROPLINE_BOOKMAKERS),
    }
    payload = _propline_get(f"/sports/{sport_key}/odds", params=params)
    return _response_items(payload, "events")

def _prediction_key(provider_event_id, bookmaker, market):
    return "|".join((str(provider_event_id), str(bookmaker), str(market)))

def _history_read():
    if not os.path.exists(VALUE_HISTORY_FILE):
        return []
    try:
        with open(VALUE_HISTORY_FILE, "r", newline="", encoding="utf-8-sig") as handle:
            return [
                row for row in csv.DictReader(handle)
                if row.get("prediction_id")
            ]
    except (OSError, csv.Error) as error:
        print(f"Value history read error: {error}")
        return []

def _history_write(rows):
    directory = os.path.dirname(os.path.abspath(VALUE_HISTORY_FILE))
    os.makedirs(directory, exist_ok=True)
    import tempfile
    fd, temp_path = tempfile.mkstemp(prefix="draworacle_value_", suffix=".csv", dir=directory)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=VALUE_HISTORY_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") for field in VALUE_HISTORY_FIELDS})
        os.replace(temp_path, VALUE_HISTORY_FILE)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise

def _upsert_value_history(rows, new_rows):
    """Keep the first-seen odds/probability snapshot for each prediction.

    Later scans may fill missing settlement metadata, but must not rewrite
    the original price, model estimate, EV, or creation timestamp.
    """
    by_id = {row.get("prediction_id"): row for row in rows}
    added = 0
    updated = 0
    for item in new_rows:
        key = item["prediction_id"]
        existing = by_id.get(key)
        if existing:
            if str(existing.get("status", "pending")).casefold() == "settled":
                continue
            # Only enrich missing event-settlement metadata. Keep the original
            # prediction snapshot immutable for honest historical evaluation.
            for field in ("thesportsdb_event_id",):
                if not existing.get(field) and item.get(field):
                    existing[field] = item[field]
                    updated += 1
            if existing.get("settlement_note", "").startswith(
                "No matching TheSportsDB event ID"
            ) and item.get("thesportsdb_event_id"):
                existing["settlement_note"] = "Awaiting final result."
            continue
        rows.append(item)
        by_id[key] = item
        added += 1
    return added, updated

def settle_value_history(rows, max_lookups=30):
    lookups = 0
    settled = 0
    for row in rows:
        if row.get("status") == "settled":
            continue
        event_id = str(row.get("thesportsdb_event_id") or "").strip()
        if not event_id or lookups >= max_lookups:
            continue
        payload = api_request("lookupevent.php", {"id": event_id})
        lookups += 1
        events = payload.get("events") or []
        if not events or not isinstance(events[0], dict):
            continue
        event = events[0]
        status = str(event.get("strStatus") or "").strip().casefold()
        if status not in VALUE_FINAL_STATUSES:
            continue
        try:
            home_goals = int(event.get("intHomeScore"))
            away_goals = int(event.get("intAwayScore"))
        except (TypeError, ValueError):
            row["settlement_note"] = "Final score unavailable from TheSportsDB."
            continue

        market = row.get("market")
        if market == "home_or_draw_1x":
            hit = home_goals >= away_goals
        elif market == "btts_yes":
            hit = home_goals > 0 and away_goals > 0
        elif market == "over_2_5":
            hit = home_goals + away_goals >= 3
        else:
            row["settlement_note"] = "Unknown market; not settled."
            continue

        try:
            decimal_odds = float(row.get("decimal_odds") or 0)
        except (TypeError, ValueError):
            decimal_odds = 0.0
        profit = (decimal_odds - 1.0) if hit and decimal_odds > 1 else (-1.0 if not hit else 0.0)
        row.update({
            "status": "settled",
            "actual_home_goals": home_goals,
            "actual_away_goals": away_goals,
            "hit": "1" if hit else "0",
            "profit_units": round(profit, 6),
            "settled_at_utc": _utc_now().isoformat(timespec="seconds"),
            "settlement_note": "Settled from TheSportsDB final score.",
        })
        settled += 1
    return lookups, settled

def map_propline_competitions(competitions, leagues):
    """Map every PropLine key independently; do not drop aliases sharing a league ID.

    Different PropLine keys can be separate odds feeds even when their
    historical-statistics lookup resolves to the same TheSportsDB league.
    Duplicate fixtures are handled later using provider event IDs.
    """
    mapped = []
    unmapped = []
    for sport in competitions:
        league = resolve_thesportsdb_league(sport, leagues)
        if league:
            mapped.append((sport, league))
        else:
            unmapped.append(sport.get("key", "unknown"))
    return mapped, unmapped


def scan_value_opportunities():
    api_key = os.getenv("PROPLINE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("PROPLINE_API_KEY is missing.")

    print("\n" + "=" * 68)
    print("DRAWORACLE - INTEGRATED VALUE SCANNER")
    print("=" * 68)
    print("Markets: Home or Draw (1X), GG Yes, Over 2.5 Goals")
    print("Bookmakers: SportyBet NG and Bet9ja")
    print("All available upcoming soccer competitions are discovered dynamically.")

    competitions = get_propline_soccer_competitions()
    print("PropLine soccer competitions discovered:", len(competitions))
    if not competitions:
        return [], {
            "competitions_discovered": 0, "competitions_mapped": 0,
            "fixtures_discovered": 0, "fixtures_analysed": 0,
            "skipped_no_stats": 0, "skipped_stale_stats": 0,
            "market_prices_seen": 0, "opportunities": 0,
            "unmapped_competitions": [],
        }, []

    thesportsdb_leagues = get_thesportsdb_soccer_leagues()
    print("TheSportsDB soccer leagues available for mapping:", len(thesportsdb_leagues))
    load_football_charts()

    mapped, unmapped = map_propline_competitions(
        competitions, thesportsdb_leagues
    )

    print("Competitions mapped to TheSportsDB:", len(mapped))
    print("Competitions not mapped to a historical-statistics league:", len(unmapped))

    opportunities = []
    history_rows = []
    fixtures_discovered = 0
    fixtures_analysed = 0
    skipped_no_stats = 0
    skipped_stale_stats = 0
    market_prices_seen = 0
    competitions_scanned = 0
    processed_event_league_pairs = set()

    for index, (sport, league) in enumerate(mapped, 1):
        competitions_scanned += 1
        sport_key = str(sport.get("key"))
        league_id = str(league.get("idLeague"))
        league_name = str(league.get("strLeague"))
        print(f"\n[{index}/{len(mapped)}] {sport_key} -> {league_name}")

        try:
            odds_events = fetch_odds_events(sport_key)
        except Exception as error:
            print(f"Odds retrieval failed for {sport_key}: {error}")
            continue

        print("Fixtures with bookmaker odds returned:", len(odds_events))
        tsdb_event_index = build_thesportsdb_event_index(league_id)

        for event in odds_events:
            if not isinstance(event, dict):
                continue
            kickoff = event.get("commence_time")
            if not _kickoff_is_upcoming(kickoff):
                continue

            home = str(event.get("home_team") or "").strip()
            away = str(event.get("away_team") or "").strip()
            provider_event_id = str(event.get("id") or "").strip()
            if not home or not away or not provider_event_id:
                continue

            # The same provider event may appear under aliased competition
            # keys. Analyse it once per historical-statistics league.
            event_identity = (provider_event_id, league_id)
            if event_identity in processed_event_league_pairs:
                continue
            processed_event_league_pairs.add(event_identity)

            fixtures_discovered += 1
            home_stats = get_stats(home, None, league_id, league_name)
            away_stats = get_stats(away, None, league_id, league_name)
            if not home_stats or not away_stats:
                skipped_no_stats += 1
                continue
            if not stats_are_fresh(home_stats) or not stats_are_fresh(away_stats):
                skipped_stale_stats += 1
                continue

            probabilities = calculate_market_probabilities(home_stats, away_stats)
            fixtures_analysed += 1
            tsdb_event_id = find_thesportsdb_event_id(
                tsdb_event_index, home, away, kickoff
            )

            for bookmaker in event.get("bookmakers", []) or []:
                if not isinstance(bookmaker, dict):
                    continue
                book_key = str(bookmaker.get("key") or "").casefold()
                if book_key not in PROPLINE_BOOKMAKERS:
                    continue

                prices = extract_bookmaker_market_prices(bookmaker, home, away)
                for market, american in prices.items():
                    market_prices_seen += 1
                    decimal_odds = american_to_decimal(american)
                    if decimal_odds is None or decimal_odds <= 1:
                        continue
                    model_probability = probabilities[market]
                    minimum_probability = VALUE_THRESHOLDS[market]
                    implied_probability = 1.0 / decimal_odds
                    expected_value = model_probability * decimal_odds - 1.0
                    qualifies = (
                        model_probability >= minimum_probability
                        and expected_value > 0
                    )
                    selection = {
                        "home_or_draw_1x": "Home or Draw (1X)",
                        "btts_yes": "GG Yes",
                        "over_2_5": "Over 2.5 Goals",
                    }[market]
                    row = {
                        "prediction_id": _prediction_key(provider_event_id, book_key, market),
                        "provider_event_id": provider_event_id,
                        "thesportsdb_event_id": tsdb_event_id,
                        "sport_key": sport_key,
                        "league": league_name,
                        "home": home,
                        "away": away,
                        "kickoff_utc": _iso_utc(kickoff),
                        "bookmaker": book_key,
                        "market": market,
                        "selection": selection,
                        "model_probability": round(model_probability, 6),
                        "minimum_probability": minimum_probability,
                        "american_odds": american,
                        "decimal_odds": round(decimal_odds, 6),
                        "implied_probability": round(implied_probability, 6),
                        "expected_value": round(expected_value, 6),
                        "qualifies": "1" if qualifies else "0",
                        "status": "pending",
                        "actual_home_goals": "",
                        "actual_away_goals": "",
                        "hit": "",
                        "profit_units": "",
                        "created_at_utc": _utc_now().isoformat(timespec="seconds"),
                        "settled_at_utc": "",
                        "settlement_note": (
                            "Awaiting final result."
                            if tsdb_event_id else
                            "No matching TheSportsDB event ID; automatic settlement unavailable."
                        ),
                    }
                    history_rows.append(row)

                    if qualifies:
                        opportunities.append({
                            **row,
                            "model_probability_pct": round(model_probability * 100, 2),
                            "implied_probability_pct": round(implied_probability * 100, 2),
                            "expected_value_pct": round(expected_value * 100, 2),
                            "home_expected_goals": round(probabilities["home_expected_goals"], 3),
                            "away_expected_goals": round(probabilities["away_expected_goals"], 3),
                            "probability_status": probabilities["probability_status"],
                        })

    opportunities.sort(key=lambda item: item["expected_value"], reverse=True)
    summary = {
        "competitions_discovered": len(competitions),
        "competitions_mapped": len(mapped),
        "competitions_scanned": competitions_scanned,
        "unmapped_competitions": unmapped,
        "fixtures_discovered": fixtures_discovered,
        "fixtures_analysed": fixtures_analysed,
        "skipped_no_stats": skipped_no_stats,
        "skipped_stale_stats": skipped_stale_stats,
        "market_prices_seen": market_prices_seen,
        "opportunities": len(opportunities),
    }
    return opportunities, summary, history_rows

def format_integrated_report(opportunities, summary, settlement_summary=None):
    lines = [
        "DRAWORACLE - DAILY VALUE SCANNER",
        "=" * 68,
        f"Report date (UTC): {_utc_now():%Y-%m-%d %H:%M}",
        "Markets: Home or Draw (1X) 80% | GG Yes 68% | Over 2.5 Goals 68%",
        "Bookmakers: SportyBet NG and Bet9ja",
        "",
        "DATA SUMMARY",
        f"PropLine soccer competitions discovered: {summary.get('competitions_discovered', 0)}",
        f"Competitions mapped to historical statistics: {summary.get('competitions_mapped', 0)}",
        f"Mapped competition feeds scanned: {summary.get('competitions_scanned', 0)}",
        f"Upcoming fixtures with odds discovered: {summary.get('fixtures_discovered', 0)}",
        f"Fixtures analysed: {summary.get('fixtures_analysed', 0)}",
        f"Skipped - missing statistics: {summary.get('skipped_no_stats', 0)}",
        f"Skipped - stale statistics: {summary.get('skipped_stale_stats', 0)}",
        f"Market prices examined: {summary.get('market_prices_seen', 0)}",
        f"Qualifying opportunities: {len(opportunities)}",
        "",
        "QUALIFYING VALUE OPPORTUNITIES (ranked by expected value)",
        "-" * 68,
    ]
    if not opportunities:
        lines.append("No selections met BOTH the probability threshold and positive-EV conditions.")
    for number, item in enumerate(opportunities, 1):
        lines.extend([
            f"{number}. {item['home']} vs {item['away']}",
            f"   Competition: {item['league']} | Kick-off: {item['kickoff_utc']}",
            f"   Market: {item['selection']} | Bookmaker: {item['bookmaker']}",
            f"   American odds: {item['american_odds']} | Decimal odds: {item['decimal_odds']:.3f}",
            f"   Model estimate: {item['model_probability_pct']:.2f}% | Minimum: {item['minimum_probability'] * 100:.0f}%",
            f"   Raw odds-implied probability: {item['implied_probability_pct']:.2f}%",
            f"   Expected value: {item['expected_value_pct']:.2f}%",
            f"   Provisional expected goals: home {item['home_expected_goals']:.2f}, away {item['away_expected_goals']:.2f}",
            "",
        ])
    if summary.get("unmapped_competitions"):
        lines.extend([
            "COMPETITIONS NOT MAPPED TO A HISTORICAL STATISTICS LEAGUE",
            ", ".join(summary["unmapped_competitions"]),
            "",
        ])
    if settlement_summary:
        lines.extend([
            "HISTORICAL SETTLEMENT",
            f"Result lookups: {settlement_summary.get('lookups', 0)}",
            f"Newly settled records: {settlement_summary.get('settled', 0)}",
            "",
        ])
    lines.extend([
        "MODEL AND RISK NOTICE",
        "Model probabilities are provisional independent-Poisson estimates based on recent team scoring and conceding averages.",
        "They are NOT calibrated probabilities. Positive expected value is experimental and must be paper-tested and backtested.",
        "Raw implied probabilities include bookmaker margin. Odds and markets may change before kick-off.",
        "This report is for analysis and does not guarantee outcomes.",
    ])
    return "\n".join(lines)

def send_integrated_email(report_text):
    username = os.getenv("MAIL_USERNAME")
    password = os.getenv("MAIL_PASSWORD")
    recipient = os.getenv("MAIL_TO")
    if not username or not password or not recipient:
        print("Email skipped: MAIL_USERNAME, MAIL_PASSWORD or MAIL_TO is missing.")
        return False
    message = EmailMessage()
    message["Subject"] = f"DrawOracle Value Report - {_utc_now():%d %b %Y}"
    message["From"] = username
    message["To"] = recipient
    message.set_content(report_text)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(username, password)
        server.send_message(message)
    print("DrawOracle integrated report email sent.")
    return True

def run_integrated_engine():
    opportunities, summary, new_history_rows = scan_value_opportunities()
    history = _history_read()
    lookups, settled = settle_value_history(history)
    added, updated = _upsert_value_history(history, new_history_rows)
    _history_write(history)

    settlement_summary = {"lookups": lookups, "settled": settled}
    report_text = format_integrated_report(opportunities, summary, settlement_summary)

    print("\n" + report_text)
    print("\nVALUE HISTORY")
    print(f"File: {os.path.abspath(VALUE_HISTORY_FILE)}")
    unchanged = max(0, len(new_history_rows) - added - updated)
    print(f"New records: {added} | Refreshed pending records: {updated}")
    print(f"Existing prediction snapshots retained: {unchanged}")
    print(f"History rows: {len(history)}")

    if os.getenv("DRAWORACLE_SEND_EMAIL", "false").strip().casefold() == "true":
        send_integrated_email(report_text)
    else:
        print("Email not sent. Set DRAWORACLE_SEND_EMAIL=true to enable email delivery.")

    print("\nIMPORTANT: This is a paper-testing engine until probabilities are calibrated and validated.")
    return opportunities, summary

if __name__ == "__main__":
    run_integrated_engine()
