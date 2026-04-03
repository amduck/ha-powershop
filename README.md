# ha-powershop

A Home Assistant integration that scrapes electricity usage data from [Powershop Australia](https://secure.powershop.com.au) and displays it as an interactive Lovelace dashboard card.

<img width="421" height="444" alt="image" src="https://github.com/user-attachments/assets/d99520a7-e1d6-4cc4-87fe-cc1d782f1886" />

## Features

- 📊 7-day bar chart of daily kWh usage
- ⚡ Click any day to see 30-minute interval breakdown
- 📈 Summary strip: yesterday, 7-day average, 7-day total
- 🔔 Persistent notification when auth token expires
- 🔑 Token stored in HA helper — no file editing needed to refresh

## How it works

The integration scrapes the Powershop usage report page (`/properties/{id}/usage_report`) which embeds 30-minute interval data as HTML `data-*` attributes. A Python script parses these and writes two JSON files to `/config/www/` which the Lovelace card reads directly.

```
powershop_scraper.py  →  /config/www/powershop_weekly.json
                      →  /config/www/powershop_daily.json
                                ↓
                      powershop_card.html (Lovelace iframe)
```

## Requirements

- Home Assistant OS (tested on 2026.3.4)
- Python 3.x (included in HAOS)
- `requests` Python package (included in HAOS)
- Powershop Australia account

## Installation

### 1. Copy files to Home Assistant

Using the File Editor add-on:

| File | Destination |
|------|-------------|
| `powershop_scraper.py` | `/homeassistant/powershop_scraper.py` |
| `powershop_card.html` | `/homeassistant/www/powershop_card.html` |

> Note: The File Editor shows `/homeassistant/` but the shell sees this as `/config/`. Both refer to the same directory.

### 2. Get your Powershop auth token

1. Open [secure.powershop.com.au](https://secure.powershop.com.au) in Chrome/Firefox
2. Log in with **"Remember me"** ticked
3. Open DevTools → Application → Cookies → `secure.powershop.com.au`
4. Copy the value of `remember_user_token`

### 3. Create the token helper in Home Assistant

Go to **Settings → Helpers → + Create Helper → Text**:
- Name: `Powershop Token`
- Icon: `mdi:lightning-bolt`
- Max length: 255

Then set the value to your `remember_user_token` cookie value.

Alternatively this helper is created automatically if you use the MCP setup method.

### 4. Update configuration.yaml

Add the following to `/homeassistant/configuration.yaml`:

```yaml
shell_command:
  powershop_scrape: "python3 /config/powershop_scraper.py"
  powershop_debug: "cat /config/www/powershop_weekly.json"
```

Restart Home Assistant or reload shell commands.

### 5. Add the automation

Go to **Settings → Automations → + Create Automation → Edit as YAML** and paste the contents of `powershop_automation.yaml`.

This runs the scraper at 00:15, 06:15, 12:15, 18:15 daily and on startup.

### 6. Run the scraper for the first time

**Developer Tools → Actions → `shell_command.powershop_scrape` → Perform Action**

Verify output shows:
```
Login verified OK
Parsed 336 intervals ...
Written: /config/www/powershop_weekly.json
Written: /config/www/powershop_daily.json
Done.
```

### 7. Add the Lovelace card

Edit your dashboard and add a **Webpage** card:

```yaml
type: webpage
url: /local/powershop_card.html?v=1
aspect_ratio: 100%
title: Electricity Usage
```

## Token refresh

The `remember_user_token` cookie expires after approximately 6 weeks. When it expires:

1. You'll receive a HA persistent notification
2. Log in to Powershop again with "Remember me" ticked
3. Copy the new `remember_user_token` value from DevTools
4. Go to **Settings → Helpers → Powershop Token** and paste the new value
5. The scraper will use the new token on its next run automatically

No file editing required.

## Files

| File | Purpose |
|------|---------|
| `powershop_scraper.py` | Python script — fetches and parses Powershop usage data |
| `powershop_card.html` | Lovelace card — interactive bar chart with drill-down |
| `powershop_automation.yaml` | HA automation — schedules the scraper every 6 hours |
| `configuration_snippet.yaml` | Snippet to add to `configuration.yaml` |

## Changelog

### v1.0.0
- Initial release
- 7-day bar chart with 30-minute interval drill-down for any day
- Token stored in HA `input_text` helper (no hardcoded credentials)
- Persistent notification on token expiry with refresh instructions
- Scraper runs every 6 hours via automation
