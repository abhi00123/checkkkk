"""Incremental storage, resume state and duplicate identification.

- output/json/ads_data.json : every keyword result and every extracted ad
- output/json/progress.json : per-keyword status and folder number (resume state)

Both files are written atomically (temp file + rename) after every keyword, so
a crash loses at most the keyword in progress.

IDs:
- ad_id       = hash(keyword, advertiser, headline, description, landing URL)
                identifies one appearance of an ad for one keyword.
- creative_id = the same hash without the keyword; links the same ad across
                keywords. Every keyword appearance is kept as its own row.
If the same ad_id appears twice in one search (e.g. top and bottom), the second
copy is kept but flagged is_duplicate = True.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import config
from crawler.logging_setup import get_logger
from crawler.models import COMPLETE_STATUSES, STATUS_PENDING, Ad, KeywordResult
from crawler.utils import normalise_key, now_local, strip_tracking_params

log = get_logger("storage")


def _hash(parts: list[str | None]) -> str:
    joined = "\x1f".join(normalise_key(p) for p in parts)
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:12]


def assign_ids(ads: list[Ad]) -> None:
    seen: set[str] = set()
    for ad in ads:
        landing = strip_tracking_params(ad.landing_page_url)
        ad.creative_id = _hash([ad.advertiser_name, ad.headline, ad.description, landing])
        ad.ad_id = _hash([ad.keyword, ad.advertiser_name, ad.headline, ad.description, landing])
        ad.is_duplicate = ad.ad_id in seen
        seen.add(ad.ad_id)


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.stem + "_", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        backup = path.with_suffix(".corrupt.json")
        log.error("Could not read %s (%s); moved it to %s and starting empty", path.name, exc, backup.name)
        os.replace(path, backup)
        return default


class ResultStore:
    def __init__(self, ads_path: Path = config.ADS_JSON_PATH, progress_path: Path = config.PROGRESS_JSON_PATH):
        self.ads_path = ads_path
        self.progress_path = progress_path
        data = _read_json(ads_path, {})
        self.ads: list[dict[str, Any]] = data.get("ads", [])
        self.results: dict[str, dict[str, Any]] = {r["keyword"]: r for r in data.get("keywords", [])}
        self.progress: dict[str, dict[str, Any]] = _read_json(progress_path, {})

    # ---------------------------------------------------------------- resume
    def folder_index_for(self, keyword: str) -> int:
        """Folder numbers are assigned once and kept, so editing keywords.txt
        never makes one keyword overwrite another's screenshots."""
        entry = self.progress.get(keyword)
        if entry and entry.get("folder_index"):
            return int(entry["folder_index"])
        used = [int(e.get("folder_index") or 0) for e in self.progress.values()]
        index = max(used, default=0) + 1
        self.progress[keyword] = {"folder_index": index, "status": STATUS_PENDING, "attempts": 0}
        self._save_progress()
        return index

    def status_of(self, keyword: str) -> str:
        return (self.progress.get(keyword) or {}).get("status", STATUS_PENDING)

    def is_complete(self, keyword: str) -> bool:
        return self.status_of(keyword) in COMPLETE_STATUSES

    def result_for(self, keyword: str) -> dict[str, Any] | None:
        return self.results.get(keyword)

    # ---------------------------------------------------------------- writes
    def record(self, result: KeywordResult, ads: list[Ad] | None = None) -> None:
        """Save one keyword's outcome. Ads replace any earlier ads for that keyword."""
        if ads is not None:
            assign_ids(ads)
            self.ads = [a for a in self.ads if a.get("keyword") != result.keyword]
            self.ads.extend(ad.to_dict() for ad in ads)
        self.results[result.keyword] = result.to_dict()
        entry = self.progress.setdefault(result.keyword, {"folder_index": result.folder_index})
        entry.update(
            folder_index=result.folder_index,
            status=result.status,
            attempts=int(entry.get("attempts", 0)) + result.attempts,
            last_attempt=f"{result.search_date or ''} {result.search_time or ''}".strip() or None,
            error=result.error,
        )
        self.save()

    def save(self) -> None:
        payload = {
            "generated_at": now_local().isoformat(timespec="seconds"),
            "search_settings": search_settings(),
            "keywords": list(self.results.values()),
            "ads": self.ads,
        }
        atomic_write_json(self.ads_path, payload)
        self._save_progress()

    def _save_progress(self) -> None:
        atomic_write_json(self.progress_path, self.progress)


def search_settings() -> dict[str, Any]:
    """Non-personal description of how searches were made (for the report)."""
    return {
        "google_domain": config.GOOGLE_DOMAIN,
        "language_hl": config.LANGUAGE,
        "region_gl": config.REGION,
        "location": config.SEARCH_LOCATION or "India-wide (gl=in + network IP location)",
        "personalisation_disabled": config.DISABLE_PERSONALISATION,
        "device": "Desktop",
        "browser": "Playwright Chromium (fresh context per keyword)",
        "headless": config.HEADLESS,
        "viewport": f"{config.VIEWPORT['width']}x{config.VIEWPORT['height']}",
        "timestamps": config.TIMESTAMP_LABEL,
    }
