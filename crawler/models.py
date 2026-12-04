"""Data records produced by the crawler.

Missing values are stored as None (written as null in JSON and "NULL" in Excel).
Nothing is ever filled in by guessing.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Keyword crawl statuses
STATUS_SUCCESS = "Success"
STATUS_NO_ADS = "No Sponsored Ads Found"
STATUS_NO_RESULTS = "No Search Results"
STATUS_FAILED = "Failed"
STATUS_BLOCKED = "Blocked"
STATUS_PENDING = "Pending"

# A keyword with one of these statuses is not searched again on resume.
COMPLETE_STATUSES = {STATUS_SUCCESS, STATUS_NO_ADS, STATUS_NO_RESULTS}

# Per-ad extraction statuses
EXTRACT_SUCCESS = "Success"
EXTRACT_PARTIAL = "Partial"
EXTRACT_FAILED = "Failed"

POSITION_TOP = "Top"
POSITION_MIDDLE = "Middle"
POSITION_BOTTOM = "Bottom"


@dataclass
class Sitelink:
    text: str
    url: str | None = None
    description: str | None = None


@dataclass
class Ad:
    keyword: str
    search_date: str
    search_time: str
    advertiser_name: str | None = None
    advertiser_name_source: str | None = None   # "Displayed" / "Derived from domain"
    headline: str | None = None
    headline_variations: list[str] = field(default_factory=list)
    description: str | None = None
    display_url: str | None = None
    landing_page_url: str | None = None
    landing_domain: str | None = None
    ad_position: str | None = None              # Top / Middle / Bottom
    position_rank: int | None = None            # rank within its block (1 = first)
    page_rank: int | None = None                # order among all ads on the page
    sitelinks: list[dict[str, Any]] = field(default_factory=list)
    callouts: list[str] = field(default_factory=list)
    other_extensions: list[str] = field(default_factory=list)
    sponsored_label: str | None = None
    detection_signals: list[str] = field(default_factory=list)
    screenshot: str | None = None               # full-page screenshot (relative path)
    ad_screenshot: str | None = None            # cropped image of this ad
    extraction_status: str = EXTRACT_FAILED
    missing_fields: list[str] = field(default_factory=list)
    raw_text: str | None = None
    ad_id: str | None = None
    creative_id: str | None = None
    is_duplicate: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class KeywordResult:
    keyword: str
    folder_index: int
    status: str = STATUS_PENDING
    search_date: str | None = None
    search_time: str | None = None
    ads_found: int = 0
    screenshot: str | None = None
    html_snapshot: str | None = None
    attempts: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
