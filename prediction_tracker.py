"""DrawOracle historical prediction recording, settlement and validation.

This module records each category separately, settles completed fixtures using
TheSportsDB event IDs, and produces transparent accuracy summaries. Scores are
ranking scores, not calibrated probabilities.
"""

import csv
import os
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

import requests

BASE_URL = "https://www.thesportsdb.com/api/v1/json"
DEFAULT_API_KEY = "123"
HISTORY_FILE = os.getenv("DRAWORACLE_HISTORY_FILE", "prediction_history.csv")
REQUEST_TIMEOUT = 20
REQUEST_DELAY = 1.0
MAX_SETTLEMENT_LOOKUPS = 15

CATEGORIES = ("draw", "non_draw", "btts")
CATEGORY_MAP = {
    "draws": "draw",
    "non_draws": "non_draw",
    "btts": "btts",
}

FIELDS = [
    "prediction_id", "event_id", "category", "league", "match",
    "home", "away", "match_date", "predicted_at_utc", "score",
    "home_latest_match", "away_latest_match", "home_source", "away_source",
    "status", "actual_home_goals", "actual_away_goals", "outcome",
    "hit", "settled_at_utc", "settlement_source", "settlement_note",
]

FINAL_STATUSES = {
    "ft", "full time", "match finished", "finished", "after extra time",
