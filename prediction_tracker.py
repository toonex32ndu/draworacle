        else:
            added += 1
            rows.append(row)
            by_id[prediction_id] = row

    return added, updated


def _fetch_event(event_id):
    global _last_request_at
    elapsed = time.time() - _last_request_at
    if elapsed < REQUEST_DELAY:
        time.sleep(REQUEST_DELAY - elapsed)
    url = f"{BASE_URL}/{API_KEY}/lookupevent.php"
    try:
        response = _session.get(url, params={"id": event_id}, timeout=REQUEST_TIMEOUT)
        _last_request_at = time.time()
        response.raise_for_status()
        payload = response.json()
        events = payload.get("events") or []
        return events[0] if isinstance(events, list) and events and isinstance(events[0], dict) else None
    except (requests.RequestException, ValueError) as error:
        print(f"Tracker: result lookup failed for event {event_id}: {error}")
        return None


def _settle_row(row, event):
    status = str(event.get("strStatus") or "").strip().casefold()
    if status not in FINAL_STATUSES:
        row["settlement_note"] = f"Event status is not final yet ({event.get('strStatus') or 'unknown'})."
        return False

    try:
        home_goals = int(event.get("intHomeScore"))
        away_goals = int(event.get("intAwayScore"))
    except (TypeError, ValueError):
        row["settlement_note"] = "The event is marked final, but its scores are unavailable."
        return False

    if home_goals < 0 or away_goals < 0:
        row["settlement_note"] = "Invalid negative score returned by provider."
        return False

    category = row.get("category")
    if category == "draw":
        outcome = "draw" if home_goals == away_goals else "not_draw"
        hit = home_goals == away_goals
    elif category == "non_draw":
        outcome = "non_draw" if home_goals != away_goals else "draw"
        hit = home_goals != away_goals
    elif category == "btts":
