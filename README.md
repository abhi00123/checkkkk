# Google Sponsored Ads Intelligence Crawler: Term Insurance

Searches each keyword in `keywords.txt` on Google India and records every
sponsored ad it can see: advertiser, headline, description, display URL,
landing page URL (read from the link, never clicked), position, sitelinks,
callouts and other extensions. It also saves a screenshot. Results go to an
Excel workbook and a JSON file.

## Quick start

```
pip install -r requirements.txt
playwright install chromium
python main.py
```

Python 3.10 or later.

| Command | What it does |
|---|---|
| `python main.py` | Search all pending keywords, then build the report |
| `python main.py --limit 3` | Search at most 3 pending keywords (good for a test) |
| `python main.py --workers 4` | Run up to 4 parallel workers. Each has its own isolated browser, and any CAPTCHA stops all of them. |
| `python main.py --headless` | Hide the browser window for this run (default is a visible window) |
| `python main.py --show-headers` | Print the request headers sent to Google for the first search (screen only, never saved) |
| `python main.py --reparse` | Re-read the saved pages and rebuild the report, with **no** Google requests |
| `python main.py --report-only` | Rebuild the Excel file from `ads_data.json` |
| `python main.py --fresh` | Move the old `output/` to `output_archive/` and start over |
| `python privacy_check.py [--term "text"]` | Scan every output file for your username, computer name, home folder and any extra terms |
| `python -m pytest` | Run the offline tests |

Exit codes: `0` finished, `2` stopped because Google showed a CAPTCHA or block
page, `130` interrupted with Ctrl+C. Progress is saved after every keyword, so
running `python main.py` again resumes where it stopped.

## Output

```
output/
  screenshots/keyword_001/   serp_full.png, ad_01.png ..., page.html
  excel/Term_Insurance_Google_Ads_Research.xlsx
  json/ads_data.json         all keyword results and extracted ads
  json/progress.json         resume state
  logs/crawler.log
```

Excel sheets:

- **All Ads**: one row per ad appearance. A keyword with no ads gets one `No Sponsored Ads Found` row.
- **Keyword Summary**: per keyword: status, ads found, unique advertisers, advertiser names, screenshot.
- **Advertiser Analysis**: appearances, keywords targeted, top-position share, most frequent headlines, common callouts.
- **Ad Content Analysis**: one row per unique ad. It has CTA, offers, benefits, positioning and main message.
- **Read Me**: column guide, settings used, caveats.

Blue headers are extracted from the page. Orange `[Auto]` headers come from the
phrase rules in `crawler/analysis_rules.py`, and the `[Auto] Evidence` column
shows the exact phrase behind each tag. `NULL` means not visible or not
extractable. Values are never guessed.

## Changing things

- **Keywords**: edit `keywords.txt` (one per line, `#` for comments).
- **Settings**: edit `config.py`. It covers headless mode, Google domain, language and region, an optional city (`SEARCH_LOCATION`), retries, the delay between searches (default 45–75 s) and screenshots.
- **Analysis tags**: edit the phrase lists in `crawler/analysis_rules.py`, then run `python main.py --report-only`.

## How sponsored ads are detected

Google's CSS class names change often, so detection uses markers that have stayed stable:

1. Ad containers `#tads` (Top) and `#tadsb` / `#bottomads` (Bottom)
2. The `data-text-ad` attribute on each text ad
3. Regions labelled `aria-label="Ads"` / `"Sponsored"`
4. An element whose *entire* text is exactly "Sponsored", "Ad", "Ads" or "Sponsored results". A heading that just says "Ad" (an organic page title) is ignored.

Ads found outside the top and bottom containers are reported as **Middle**. The
`Detection Signals` column shows which markers matched each ad.

Each ad's **Extraction Status** is set as follows:

- **Success**: advertiser, headline, description and display URL were all found.
- **Partial**: the ad was found but at least one of those fields is missing.
- **Failed**: the ad was found but it has no headline, or it couldn't be parsed.

If the parser ever misses fields because Google changed its markup, fix the
parser and run `python main.py --reparse`. That re-reads the saved pages
without searching Google again.

## Privacy

What the code guarantees:

- **Isolated browser.** It uses Playwright's bundled Chromium with a temporary profile that is deleted on exit. Your installed Chrome, its history, cookies, saved passwords and autofill are never opened.
- **Fresh session per keyword.** Each keyword gets a new browser context with no cookies, and `pws=0` asks for non-personalised results.
- **No accounts, forms or advertiser sites.** There is no Google login, no form filling and no visit to any advertiser site. The only click it can ever make is "Reject all" on Google's cookie banner.
- **No ad clicks.** Ads are never clicked, and requests to Google's ad-click endpoints are blocked as a safety net.
- **No device location.** Browser location permission is never granted.
- **IP and location hidden in saved files.** Google's location footer is hidden in screenshots and removed from saved HTML. IP addresses on Google's block page are hidden before it is screenshotted.
- **Scrubbed HTML copies.** Saved HTML has scripts and hidden form values removed.
- **No username in output.** Paths are stored relative to the project, so your Windows username never appears. The Excel author is set to "Ads Research Crawler".
- **No stored cookies or headers.** Cookies, browser storage and request headers are never saved.

What the code cannot control:

- **Your public IP address.** Google sees it on every request and uses it to choose ads. On an office network this is the shared company IP. If Google flags it, colleagues on the same network may see CAPTCHAs for a while.
- **A corporate web proxy.** If your office uses one, it can see and log the traffic.

## Google's restrictions

Google's Terms of Service do not allow automated searches. This tool keeps the
load low (one search every 45–75 s), never spoofs its identity, never solves or
bypasses CAPTCHAs, and **stops at the first block page**.

Workers share one IP address, so `--workers 4` sends about 4 times as many
searches per minute: roughly one every 15 s instead of one every 60 s. That
makes a block more likely.

When a block page appears:

1. The keyword is marked `Blocked`, and an IP-masked screenshot is saved as `blocked_page.png`.
2. All data collected so far is saved and the report is rebuilt.
3. Wait a few hours before running again.

**Browser window.** The default is a visible window (`HEADLESS = False`),
which is a normal browser. Headless mode (`--headless` or `HEADLESS = True`)
announces itself to Google as "HeadlessChrome" and is often blocked
immediately. In testing on 2026-12-04 it was blocked on the first search.
Google may still block the visible window too.

Ads change with time of day, budgets and auctions. A logged-out automated
browser may also see fewer ads than real users do. Treat the results as a
snapshot.

Sources of the same information that need no crawling: the Google Ads
Transparency Center (adstransparency.google.com) and Auction Insights in your
own Google Ads account.

## Project layout

```
main.py                 entry point and command-line flags
config.py               all settings
keywords.txt            keyword list
privacy_check.py        scans output/ for personal identifiers
crawler/
  browser.py            isolated Chromium, fresh context per keyword, ad-click guard
  search.py             search URL, page load, consent banner
  page_state.py         CAPTCHA / access-denied / no-results detection
  ad_detector.py        finds sponsored blocks, Top/Middle/Bottom
  ad_extractor.py       fields per ad
  screenshots.py        full-page and per-ad images, HTML copies, IP/footer masking
  storage.py            incremental JSON, resume, ad IDs and duplicates
  analysis.py           rule-based tagging for [Auto] columns
  analysis_rules.py     editable phrase rules
  excel_report.py       the workbook
  models.py, errors.py, utils.py, keywords.py, logging_setup.py
tests/                  offline tests (synthetic Google page in tests/fixtures/)
```
