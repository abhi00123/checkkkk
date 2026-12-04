"""Crawler settings.

Everything you might want to change lives here. No other file needs editing
to adjust the browser, the search region, pacing or output locations.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# --------------------------------------------------------------------------
# Browser
# --------------------------------------------------------------------------
# True  = no browser window. Headless Chromium identifies itself to Google as
#         "HeadlessChrome", so Google may show fewer ads or a CAPTCHA sooner.
# False = a visible Chromium window opens during the run (recommended: on
#         2026-12-04 headless mode was CAPTCHA'd on the very first search).
HEADLESS = False

# Playwright's own bundled Chromium. Your installed Google Chrome and its
# profile (history, cookies, passwords, autofill) are never used.
BROWSER = "chromium"

VIEWPORT = {"width": 1366, "height": 900}
LOCALE = "en-IN"                 # Accept-Language sent by the browser
TIMEZONE = "Asia/Kolkata"        # Browser timezone (not read from your PC)

# --------------------------------------------------------------------------
# Google search
# --------------------------------------------------------------------------
GOOGLE_DOMAIN = "www.google.co.in"
LANGUAGE = "en"                  # Google "hl" parameter
REGION = "in"                    # Google "gl" parameter (country)

# Optional city-level location hint sent to Google as its "uule" parameter,
# e.g. "Mumbai,Maharashtra,India". None = India-wide (Google uses gl=in plus
# the network's IP location).
SEARCH_LOCATION: str | None = None

# Adds pws=0, asking Google for non-personalised results.
DISABLE_PERSONALISATION = True

# --------------------------------------------------------------------------
# Pacing and reliability
# --------------------------------------------------------------------------
MAX_RETRIES = 2                          # retries for timeouts / network errors
DELAY_BETWEEN_SEARCHES = (45, 75)        # seconds each worker waits between its searches

# Parallel workers. Each runs its own isolated browser; all share one IP, so
# N workers send roughly N times as many searches per minute to Google.
# The command-line flag --workers overrides this.
WORKERS = 1
MAX_WORKERS = 4
RETRY_BACKOFF_SECONDS = (20, 40)         # wait before a retry
PAGE_LOAD_TIMEOUT_MS = 30_000
SETTLE_TIME_MS = 2_500                   # extra wait after the page loads

# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
SCREENSHOT_ENABLED = True
SAVE_AD_CROPS = True                     # one cropped image per ad
SAVE_RAW_HTML = True                     # enables --reparse without new searches

# Hide Google's page footer before screenshots and remove it from saved HTML.
# The footer shows the location Google derived from your IP address.
HIDE_LOCATION_FOOTER = True

# Timestamps in the report use India Standard Time.
TIMESTAMP_UTC_OFFSET = timedelta(hours=5, minutes=30)
TIMESTAMP_LABEL = "IST"

# Name written into the Excel file's author fields (never your username).
REPORT_AUTHOR = "Ads Research Crawler"

KEYWORDS_FILE = BASE_DIR / "keywords.txt"
OUTPUT_DIR = BASE_DIR / "output"
SCREENSHOT_DIR = OUTPUT_DIR / "screenshots"
EXCEL_DIR = OUTPUT_DIR / "excel"
JSON_DIR = OUTPUT_DIR / "json"
LOG_DIR = OUTPUT_DIR / "logs"

EXCEL_FILENAME = "Term_Insurance_Google_Ads_Research.xlsx"
EXCEL_PATH = EXCEL_DIR / EXCEL_FILENAME
ADS_JSON_PATH = JSON_DIR / "ads_data.json"
PROGRESS_JSON_PATH = JSON_DIR / "progress.json"
LOG_FILE = LOG_DIR / "crawler.log"
