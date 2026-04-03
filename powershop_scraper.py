#!/usr/bin/env python3
"""
Powershop AU Usage Scraper for Home Assistant
Parses 30-min interval data from the usage_report page HTML and writes
JSON files for the Lovelace dashboard card.

Output:
  /config/www/powershop_weekly.json  — 7-day totals + per-day intervals
  /config/www/powershop_daily.json   — yesterday summary (kept for compat)
"""

import requests
import json
import os
import re
import sys
from datetime import datetime, timedelta, date
from urllib.parse import unquote
from zoneinfo import ZoneInfo

# ─────────────────────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────────────────────
PROPERTY_ID    = "1114268"
BASE_URL       = "https://secure.powershop.com.au"
HA_WWW_PATH    = "/config/www"
TZ             = ZoneInfo("Australia/Sydney")

# Token is read from Home Assistant input_text.powershop_token helper.
# To update: Settings → Helpers → Powershop Token → paste new cookie value.
HA_API_URL     = "http://localhost:8123"
HA_TOKEN_ENTITY = "input_text.powershop_token"
# ─────────────────────────────────────────────────────────────


def get_token_from_ha():
    """Read the remember_user_token from the HA input_text helper via REST API."""
    import os
    # HA provides a long-lived token to shell_command via env var
    ha_token = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HA_TOKEN")

    if ha_token:
        headers = {
            "Authorization": f"Bearer {ha_token}",
            "Content-Type": "application/json",
        }
        try:
            resp = requests.get(
                f"{HA_API_URL}/api/states/{HA_TOKEN_ENTITY}",
                headers=headers,
                timeout=10,
            )
            if resp.status_code == 200:
                token = resp.json().get("state", "").strip()
                if token and token not in ("unknown", "unavailable", ""):
                    print(f"Token loaded from HA helper ({len(token)} chars)")
                    return token
        except Exception as e:
            print(f"WARNING: Could not read token from HA API: {e}", file=sys.stderr)

    # Fallback: read from /config/powershop_token.txt if it exists
    token_file = "/config/powershop_token.txt"
    if os.path.exists(token_file):
        with open(token_file) as f:
            token = f.read().strip()
        if token:
            print(f"Token loaded from file ({len(token)} chars)")
            return token

    print("ERROR: No token found. Update input_text.powershop_token in HA Helpers.", file=sys.stderr)
    sys.exit(1)

WEEKLY_OUTPUT = os.path.join(HA_WWW_PATH, "powershop_weekly.json")
DAILY_OUTPUT  = os.path.join(HA_WWW_PATH, "powershop_daily.json")


def make_session():
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-AU,en;q=0.9",
    })
    token = get_token_from_ha()
    session.cookies.set(
        "remember_user_token", unquote(token),
        domain="secure.powershop.com.au", path="/"
    )
    return session


def fetch_page(session):
    url = f"{BASE_URL}/properties/{PROPERTY_ID}/usage_report"
    resp = session.get(url, timeout=30)
    if resp.status_code != 200:
        print(f"ERROR: HTTP {resp.status_code}", file=sys.stderr)
        return None
    if "sign_in" in resp.url or "login" in resp.url.lower():
        print("ERROR: Redirected to login — token expired. Go to Settings → Helpers → Powershop Token and paste a new value.", file=sys.stderr)
        return None
    return resp.text


def parse_html_intervals(html, date_from_str, date_to_str):
    """
    Parse all <td class="interval" data-date="..." data-time="..." data-usage="... kWh">
    elements within the given date range.
    Returns list of {date, start_time, kwh}.
    """
    date_from_dt = datetime.strptime(date_from_str, "%Y-%m-%d").date()
    date_to_dt   = datetime.strptime(date_to_str,   "%Y-%m-%d").date()
    current_year = datetime.now().year

    cell_pattern = re.compile(r'<td\b([^>]*class="[^"]*interval[^"]*"[^>]*)>', re.IGNORECASE)
    cells = cell_pattern.findall(html)

    records = []
    for attrs in cells:
        date_m  = re.search(r'data-date="([^"]+)"',  attrs, re.I)
        time_m  = re.search(r'data-time="([^"]+)"',  attrs, re.I)
        usage_m = re.search(r'data-usage="([^"]+)"', attrs, re.I)
        if not (date_m and usage_m):
            continue

        raw_date  = date_m.group(1).strip()
        raw_time  = time_m.group(1).strip() if time_m else ""
        raw_usage = usage_m.group(1).strip()

        # Parse date — try current year then previous
        parsed_date = None
        for year in [current_year, current_year - 1]:
            try:
                parsed_date = datetime.strptime(f"{raw_date} {year}", "%b %d %Y").date()
                break
            except ValueError:
                continue
        if not parsed_date:
            continue
        if not (date_from_dt <= parsed_date <= date_to_dt):
            continue

        kwh_match = re.search(r'([\d.]+)', raw_usage)
        kwh = float(kwh_match.group(1)) if kwh_match else 0.0

        # Parse start time to HH:MM 24h
        start_time = ""
        if raw_time:
            try:
                start_time = datetime.strptime(
                    raw_time.split("-")[0].strip(), "%I:%M %p"
                ).strftime("%H:%M")
            except ValueError:
                start_time = raw_time.split("-")[0].strip()

        records.append({
            "date":       parsed_date.strftime("%Y-%m-%d"),
            "start_time": start_time,
            "kwh":        kwh,
        })

    print(f"  Parsed {len(records)} intervals ({date_from_str} to {date_to_str})")
    return records


def build_weekly_data(html):
    """
    Build 7-day summary. Each day includes:
    - date, day_label, kwh total, is_yesterday
    - intervals: sorted list of {time, kwh} for that day
    """
    today     = date.today()
    date_to   = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    date_from = (today - timedelta(days=7)).strftime("%Y-%m-%d")

    records = parse_html_intervals(html, date_from, date_to)

    # Group by date
    by_date = {}
    for r in records:
        by_date.setdefault(r["date"], []).append(r)

    result = []
    for i in range(6, -1, -1):
        d     = today - timedelta(days=i + 1)
        d_str = d.strftime("%Y-%m-%d")

        day_records = sorted(by_date.get(d_str, []), key=lambda x: x["start_time"])
        total_kwh   = round(sum(r["kwh"] for r in day_records), 3)

        # Build interval list for this day
        intervals = [
            {"time": r["start_time"], "kwh": round(r["kwh"], 4)}
            for r in day_records
        ]

        result.append({
            "date":         d_str,
            "day_label":    d.strftime("%a %-d %b"),
            "kwh":          total_kwh,
            "is_yesterday": i == 0,
            "intervals":    intervals,
        })

    return result


def build_daily_data(html):
    """Yesterday's summary (kept for backwards compatibility)."""
    yesterday_str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    records       = parse_html_intervals(html, yesterday_str, yesterday_str)
    intervals     = sorted(records, key=lambda x: x.get("start_time", ""))
    result        = [{"time": r["start_time"], "kwh": round(r["kwh"], 4)} for r in intervals]
    return {
        "date":      yesterday_str,
        "total_kwh": round(sum(r["kwh"] for r in intervals), 3),
        "intervals": result,
    }


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"  Written: {path}")


def main():
    print(f"Powershop scraper starting — {datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S %Z')}")
    session = make_session()
    html = fetch_page(session)
    if not html:
        sys.exit(1)
    print("Login verified OK")

    try:
        days = build_weekly_data(html)
        write_json(WEEKLY_OUTPUT, {
            "last_updated": datetime.now(TZ).isoformat(),
            "days": days,
        })
    except Exception as e:
        print(f"ERROR weekly: {e}", file=sys.stderr)
        import traceback; traceback.print_exc()

    try:
        write_json(DAILY_OUTPUT, {
            "last_updated": datetime.now(TZ).isoformat(),
            "yesterday":    build_daily_data(html),
        })
    except Exception as e:
        print(f"ERROR daily: {e}", file=sys.stderr)

    print("Done.")


if __name__ == "__main__":
    main()
