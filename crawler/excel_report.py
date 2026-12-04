"""Build Term_Insurance_Google_Ads_Research.xlsx.

Sheets: All Ads, Keyword Summary, Advertiser Analysis, Ad Content Analysis, Read Me.
Blue headers = extracted directly from the page. Orange "[Auto]" headers =
rule-based interpretation from crawler/analysis.py.
"""
from __future__ import annotations

import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import config
from crawler.analysis import analyse_ad, join_tags
from crawler.logging_setup import get_logger
from crawler.models import (
    COMPLETE_STATUSES,
    POSITION_BOTTOM,
    POSITION_MIDDLE,
    POSITION_TOP,
    STATUS_BLOCKED,
    STATUS_FAILED,
    STATUS_NO_ADS,
    STATUS_NO_RESULTS,
    STATUS_PENDING,
    STATUS_SUCCESS,
)
from crawler.storage import ResultStore, search_settings
from crawler.utils import normalise_key, now_local

log = get_logger("excel")

NULL = "NULL"
_MAX_CELL = 32_000
_EXTRACTED_FILL = PatternFill("solid", fgColor="1F4E78")
_AUTO_FILL = PatternFill("solid", fgColor="C65911")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_LINK_FONT = Font(color="0563C1", underline="single")
_WRAP = Alignment(wrap_text=True, vertical="top")
_LINK_COLUMNS = {"Screenshot", "Ad Screenshot"}
_WIDTHS = {
    "Keyword": 32, "Advertiser Name": 24, "Advertiser": 24, "Ad Headline": 45, "Headline": 45,
    "Headline Variations": 34, "Ad Description": 60, "Description": 60, "Display URL": 34,
    "Landing Page URL": 45, "Sitelinks": 45, "Callouts": 34, "Other Extensions": 34,
    "Raw Ad Text": 60, "Screenshot": 40, "Ad Screenshot": 40, "Advertiser Names": 40,
    "Keywords Targeted": 45, "Most Frequent Headlines": 55, "Common Callouts": 45,
    "[Auto] Main Marketing Message": 50, "[Auto] Evidence": 70, "[Auto] Benefits Promoted": 40,
    "[Auto] Offers & Discounts": 35, "[Auto] CTA": 25, "[Auto] Product Positioning": 30,
    "[Auto] Common Offer Themes": 35, "[Auto] Common Positioning": 35, "Notes": 40, "Detail": 100,
    "Item": 34, "Detection Signals": 30, "Missing Fields": 24,
}


# --------------------------------------------------------------------------
# Value helpers
# --------------------------------------------------------------------------
def _cell(value: Any) -> Any:
    if value is None or value == "" or value == []:
        return NULL
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(v) for v in value if v not in (None, "")) or NULL
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        if len(value) > _MAX_CELL:
            value = value[:_MAX_CELL] + " …[truncated]"
    return value


def _top_counts(values, n: int) -> list[str]:
    counts = Counter(v for v in values if v)
    return [f"{value} ({count})" for value, count in counts.most_common(n)]


def _sitelinks_text(sitelinks: list[dict]) -> list[str]:
    lines = []
    for s in sitelinks or []:
        line = s.get("text") or ""
        if s.get("description"):
            line += f" — {s['description']}"
        if s.get("url"):
            line += f" ({s['url']})"
        lines.append(line)
    return lines


def _advertiser_key(ad: dict) -> str:
    return normalise_key(ad.get("advertiser_name") or ad.get("landing_domain")) or "unidentified"


def _counted(ads: list[dict]) -> list[dict]:
    """Ads used in counts: repeated copies on the same page are excluded."""
    return [a for a in ads if not a.get("is_duplicate")]


# --------------------------------------------------------------------------
# Sheet builders
# --------------------------------------------------------------------------
_ALL_ADS_COLUMNS: list[tuple[str, Callable[[dict], Any]]] = [
    ("Keyword", lambda a: a.get("keyword")),
    ("Search Date", lambda a: a.get("search_date")),
    ("Search Time (IST)", lambda a: a.get("search_time")),
    ("Advertiser Name", lambda a: a.get("advertiser_name")),
    ("Advertiser Name Source", lambda a: a.get("advertiser_name_source")),
    ("Ad Headline", lambda a: a.get("headline")),
    ("Headline Variations", lambda a: a.get("headline_variations")),
    ("Ad Description", lambda a: a.get("description")),
    ("Display URL", lambda a: a.get("display_url")),
    ("Landing Page URL", lambda a: a.get("landing_page_url")),
    ("Landing Domain", lambda a: a.get("landing_domain")),
    ("Ad Position", lambda a: a.get("ad_position")),
    ("Position Rank", lambda a: f"{a['ad_position']}-{a['position_rank']}" if a.get("ad_position") else None),
    ("Page Rank", lambda a: a.get("page_rank")),
    ("Sitelinks", lambda a: _sitelinks_text(a.get("sitelinks"))),
    ("Callouts", lambda a: a.get("callouts")),
    ("Other Extensions", lambda a: a.get("other_extensions")),
    ("Sponsored Label", lambda a: a.get("sponsored_label")),
    ("Screenshot", lambda a: a.get("screenshot")),
    ("Ad Screenshot", lambda a: a.get("ad_screenshot")),
    ("Extraction Status", lambda a: a.get("extraction_status")),
    ("Missing Fields", lambda a: a.get("missing_fields")),
    ("Duplicate", lambda a: a.get("is_duplicate")),
    ("Ad ID", lambda a: a.get("ad_id")),
    ("Creative ID", lambda a: a.get("creative_id")),
    ("Detection Signals", lambda a: a.get("detection_signals")),
    ("Raw Ad Text", lambda a: a.get("raw_text")),
]


def _ordered_keywords(store: ResultStore, keywords: list[str]) -> list[str]:
    extra = [k for k in store.results if k not in set(keywords)]
    return list(keywords) + extra


def _ads_by_keyword(store: ResultStore) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for ad in store.ads:
        grouped[ad.get("keyword")].append(ad)
    for ads in grouped.values():
        ads.sort(key=lambda a: a.get("page_rank") or 0)
    return grouped


def build_all_ads(store: ResultStore, keywords: list[str]) -> pd.DataFrame:
    grouped = _ads_by_keyword(store)
    rows = []
    for keyword in _ordered_keywords(store, keywords):
        result = store.result_for(keyword) or {}
        ads = grouped.get(keyword, [])
        if ads:
            rows += [{col: _cell(fn(ad)) for col, fn in _ALL_ADS_COLUMNS} for ad in ads]
        elif result.get("status") in (STATUS_NO_ADS, STATUS_NO_RESULTS):
            row = {col: NULL for col, _ in _ALL_ADS_COLUMNS}
            row.update({
                "Keyword": keyword,
                "Search Date": _cell(result.get("search_date")),
                "Search Time (IST)": _cell(result.get("search_time")),
                "Screenshot": _cell(result.get("screenshot")),
                "Extraction Status": STATUS_NO_ADS,
                "Duplicate": "No",
            })
            rows.append(row)
    return pd.DataFrame(rows, columns=[c for c, _ in _ALL_ADS_COLUMNS])


def build_keyword_summary(store: ResultStore, keywords: list[str]) -> pd.DataFrame:
    grouped = _ads_by_keyword(store)
    rows = []
    for keyword in _ordered_keywords(store, keywords):
        result = store.result_for(keyword) or {}
        status = store.status_of(keyword)
        all_ads = grouped.get(keyword, [])
        ads = _counted(all_ads)
        advertisers = []
        for ad in ads:
            name = ad.get("advertiser_name")
            if name and normalise_key(name) not in {normalise_key(a) for a in advertisers}:
                advertisers.append(name)
        positions = Counter(a.get("ad_position") for a in ads)
        notes = []
        if result.get("error"):
            notes.append(result["error"])
        repeated = len(all_ads) - len(ads)
        if repeated:
            notes.append(f"{repeated} repeated ad(s) on the same page not counted")
        partial = sum(1 for a in ads if a.get("extraction_status") != "Success")
        if partial:
            notes.append(f"{partial} ad(s) with partial/failed extraction")
        in_list = keyword in keywords
        rows.append({
            "Keyword": keyword,
            "Crawl Status": status if in_list else f"{status} (no longer in keywords.txt)",
            "Total Ads Found": len(ads) if status in COMPLETE_STATUSES else NULL,
            "Top Ads": positions.get(POSITION_TOP, 0) if status in COMPLETE_STATUSES else NULL,
            "Middle Ads": positions.get(POSITION_MIDDLE, 0) if status in COMPLETE_STATUSES else NULL,
            "Bottom Ads": positions.get(POSITION_BOTTOM, 0) if status in COMPLETE_STATUSES else NULL,
            "Number of Unique Advertisers": len(advertisers) if status in COMPLETE_STATUSES else NULL,
            "Advertiser Names": _cell(advertisers),
            "Search Date": _cell(result.get("search_date")),
            "Search Time (IST)": _cell(result.get("search_time")),
            "Attempts": (store.progress.get(keyword) or {}).get("attempts", 0),
            "Screenshot": _cell(result.get("screenshot")),
            "Notes": _cell(notes),
        })
    return pd.DataFrame(rows)


def build_advertiser_analysis(store: ResultStore) -> pd.DataFrame:
    groups: dict[str, list[dict]] = defaultdict(list)
    for ad in _counted(store.ads):
        groups[_advertiser_key(ad)].append(ad)

    rows = []
    for ads in groups.values():
        name = Counter(a.get("advertiser_name") or a.get("landing_domain") or "Unidentified" for a in ads).most_common(1)[0][0]
        sources = sorted({a.get("advertiser_name_source") or "Unknown" for a in ads})
        keywords = sorted({a["keyword"] for a in ads})
        tags = [analyse_ad(a) for a in ads]
        top_share = sum(1 for a in ads if a.get("ad_position") == POSITION_TOP) / len(ads)
        ranks = [a["page_rank"] for a in ads if a.get("page_rank")]
        rows.append({
            "Advertiser": name,
            "Advertiser Name Source": ", ".join(sources),
            "Total Ad Appearances": len(ads),
            "Unique Ad Creatives": len({a.get("creative_id") for a in ads}),
            "Keywords Targeted (count)": len(keywords),
            "Keywords Targeted": _cell(keywords),
            "Top Position Share": f"{top_share:.0%}",
            "Average Page Rank": round(sum(ranks) / len(ranks), 1) if ranks else NULL,
            "Most Frequent Headlines": _cell(_top_counts((a.get("headline") for a in ads), 3)),
            "Common Callouts": _cell(_top_counts((c for a in ads for c in a.get("callouts") or []), 5)),
            "Landing Domains": _cell(sorted({a["landing_domain"] for a in ads if a.get("landing_domain")})),
            "[Auto] Common Offer Themes": _cell(_top_counts((t for tg in tags for t in tg.offers), 5)),
            "[Auto] Common Positioning": _cell(_top_counts((t for tg in tags for t in tg.positioning), 3)),
        })
    rows.sort(key=lambda r: (-r["Total Ad Appearances"], str(r["Advertiser"]).casefold()))
    columns = [
        "Advertiser", "Advertiser Name Source", "Total Ad Appearances", "Unique Ad Creatives",
        "Keywords Targeted (count)", "Keywords Targeted", "Top Position Share", "Average Page Rank",
        "Most Frequent Headlines", "Common Callouts", "Landing Domains",
        "[Auto] Common Offer Themes", "[Auto] Common Positioning",
    ]
    return pd.DataFrame(rows, columns=columns)


def build_content_analysis(store: ResultStore) -> pd.DataFrame:
    creatives: dict[str, dict] = {}
    keyword_sets: dict[str, set[str]] = defaultdict(set)
    for ad in _counted(store.ads):
        cid = ad.get("creative_id") or ad.get("ad_id")
        creatives.setdefault(cid, ad)
        keyword_sets[cid].add(ad["keyword"])

    rows = []
    for cid, ad in creatives.items():
        tags = analyse_ad(ad)
        rows.append({
            "Advertiser": _cell(ad.get("advertiser_name")),
            "Headline": _cell(ad.get("headline")),
            "Description": _cell(ad.get("description")),
            "Callouts": _cell(ad.get("callouts")),
            "Seen On Keywords (count)": len(keyword_sets[cid]),
            "Creative ID": _cell(cid),
            "[Auto] Main Marketing Message": _cell(tags.main_message),
            "[Auto] Benefits Promoted": _cell(join_tags(tags.benefits)),
            "[Auto] CTA": _cell(join_tags(tags.cta)),
            "[Auto] Offers & Discounts": _cell(join_tags(tags.offers)),
            "[Auto] Product Positioning": _cell(join_tags(tags.positioning)),
            "[Auto] Evidence": _cell(tags.evidence()),
        })
    rows.sort(key=lambda r: (str(r["Advertiser"]).casefold(), -r["Seen On Keywords (count)"]))
    columns = [
        "Advertiser", "Headline", "Description", "Callouts", "Seen On Keywords (count)", "Creative ID",
        "[Auto] Main Marketing Message", "[Auto] Benefits Promoted", "[Auto] CTA",
        "[Auto] Offers & Discounts", "[Auto] Product Positioning", "[Auto] Evidence",
    ]
    return pd.DataFrame(rows, columns=columns)


def build_read_me(store: ResultStore, keywords: list[str]) -> pd.DataFrame:
    statuses = Counter(store.status_of(k) for k in keywords)
    counted = _counted(store.ads)
    rows = [
        ("Report generated", f"{now_local():%Y-%m-%d %H:%M:%S} {config.TIMESTAMP_LABEL}"),
        ("Keywords in keywords.txt", len(keywords)),
        ("Keywords completed", sum(statuses[s] for s in COMPLETE_STATUSES)),
        ("  with sponsored ads", statuses[STATUS_SUCCESS]),
        ("  with no sponsored ads", statuses[STATUS_NO_ADS] + statuses[STATUS_NO_RESULTS]),
        ("Keywords failed", statuses[STATUS_FAILED]),
        ("Keywords blocked (CAPTCHA / access denied)", statuses[STATUS_BLOCKED]),
        ("Keywords pending", statuses[STATUS_PENDING]),
        ("Sponsored ads identified", len(counted)),
        ("Unique advertisers", len({_advertiser_key(a) for a in counted})),
        ("", ""),
        ("COLUMN GUIDE", ""),
        ("Blue headers", "Extracted directly from the Google results page."),
        ("Orange [Auto] headers", "Automated, rule-based interpretation (crawler/analysis_rules.py). A tag appears only "
                                  "when a listed phrase matches the ad's own text; [Auto] Evidence shows the phrase."),
        ("NULL", "The field was not visible in the ad or could not be extracted. Values are never guessed."),
        ("Advertiser Name Source", "Displayed = name shown in the ad. Derived from domain = no name was shown, so the "
                                   "ad's domain is used instead."),
        ("Landing Page URL", "Read from the ad link's attributes. No ad was clicked and no advertiser site was opened."),
        ("Duplicate", "Yes = the same ad appeared again on the same results page. Repeated copies are excluded from "
                      "all counts."),
        ("Ad ID / Creative ID", "Ad ID identifies one ad on one keyword. Creative ID identifies the same ad across "
                                "keywords."),
        ("Ad Position", "Top = above the organic results, Bottom = below them, Middle = elsewhere on the page."),
        ("", ""),
        ("SEARCH SETTINGS", ""),
    ]
    rows += [(key.replace("_", " ").capitalize(), str(value)) for key, value in search_settings().items()]
    rows += [
        ("", ""),
        ("CAVEATS", ""),
        ("Snapshot", "Ads vary by time of day, location, budget and auction. This shows what Google displayed to a "
                     "fresh, logged-out automated browser at the time listed for each keyword."),
        ("Privacy", "Google's location footer is hidden in screenshots and removed from saved HTML. No Google account, "
                    "personal browser profile or cookies were used."),
    ]
    return pd.DataFrame(rows, columns=["Item", "Detail"])


# --------------------------------------------------------------------------
# Formatting and saving
# --------------------------------------------------------------------------
def _format_sheet(worksheet, df: pd.DataFrame) -> None:
    for col_idx, column in enumerate(df.columns, start=1):
        header = worksheet.cell(row=1, column=col_idx)
        header.fill = _AUTO_FILL if str(column).startswith("[Auto]") else _EXTRACTED_FILL
        header.font = _HEADER_FONT
        header.alignment = Alignment(wrap_text=True, vertical="center")
        worksheet.column_dimensions[get_column_letter(col_idx)].width = _WIDTHS.get(str(column), 18)

    link_cols = [i for i, c in enumerate(df.columns, start=1) if c in _LINK_COLUMNS]
    for row in worksheet.iter_rows(min_row=2, max_row=worksheet.max_row):
        for cell in row:
            cell.alignment = _WRAP
    for col_idx in link_cols:
        for row_idx in range(2, worksheet.max_row + 1):
            cell = worksheet.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, str) and cell.value not in (NULL, ""):
                target = os.path.relpath(config.BASE_DIR / cell.value, config.EXCEL_DIR).replace("\\", "/")
                cell.hyperlink = target
                cell.font = _LINK_FONT

    worksheet.freeze_panes = "B2"
    if worksheet.max_row > 1:
        worksheet.auto_filter.ref = worksheet.dimensions
    worksheet.row_dimensions[1].height = 32


def build_report(store: ResultStore, keywords: list[str], path: Path = config.EXCEL_PATH) -> Path:
    sheets = {
        "All Ads": build_all_ads(store, keywords),
        "Keyword Summary": build_keyword_summary(store, keywords),
        "Advertiser Analysis": build_advertiser_analysis(store),
        "Ad Content Analysis": build_content_analysis(store),
        "Read Me": build_read_me(store, keywords),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="report_", suffix=".xlsx", dir=path.parent)
    os.close(fd)
    try:
        with pd.ExcelWriter(tmp_name, engine="openpyxl") as writer:
            for name, df in sheets.items():
                df.to_excel(writer, sheet_name=name, index=False)
                _format_sheet(writer.sheets[name], df)
            props = writer.book.properties
            props.creator = config.REPORT_AUTHOR
            props.lastModifiedBy = config.REPORT_AUTHOR
            props.title = "Term Insurance Google Ads Research"
        try:
            os.replace(tmp_name, path)
            return path
        except PermissionError:
            fallback = path.with_name(f"{path.stem}_{now_local():%Y%m%d_%H%M%S}{path.suffix}")
            os.replace(tmp_name, fallback)
            log.warning("%s is open in another program; saved the report as %s instead. "
                        "Close Excel to update the main file next time.", path.name, fallback.name)
            return fallback
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
