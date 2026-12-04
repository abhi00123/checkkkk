"""Small shared helpers: text cleanup, URLs, paths and timestamps."""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import config

_WS_RE = re.compile(r"\s+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?%)\]])")
_SPACE_AFTER_OPEN_RE = re.compile(r"([(\[])\s+")

_GOOGLE_HOST_RE = re.compile(
    r"(^|\.)(google\.[a-z.]+|googleadservices\.com|doubleclick\.net|googlesyndication\.com|gstatic\.com)$",
    re.IGNORECASE,
)

_TRACKING_PARAM_PREFIXES = ("utm_",)
_TRACKING_PARAMS = {
    "gclid", "gclsrc", "dclid", "gbraid", "wbraid", "gad_source", "gad_campaignid",
    "fbclid", "msclkid", "_ga", "_gl", "mc_cid", "mc_eid", "srsltid",
}


def clean_text(text: str | None) -> str | None:
    """Collapse whitespace and tidy spacing around punctuation. Empty -> None."""
    if text is None:
        return None
    text = _WS_RE.sub(" ", text.replace(" ", " ")).strip()
    text = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)
    text = _SPACE_AFTER_OPEN_RE.sub(r"\1", text)
    return text or None


def normalise_key(text: str | None) -> str:
    """Lower-case, whitespace-collapsed form used for grouping and hashing."""
    return (clean_text(text) or "").casefold()


def hostname(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    return host.lower() if host else None


def is_google_url(url: str | None) -> bool:
    host = hostname(url)
    return bool(host and _GOOGLE_HOST_RE.search(host))


def registered_domain(url_or_host: str | None) -> str | None:
    """Host without a leading 'www.' (e.g. 'www.example.co.in' -> 'example.co.in')."""
    if not url_or_host:
        return None
    host = hostname(url_or_host) if "/" in url_or_host or ":" in url_or_host else url_or_host.lower()
    if not host:
        return None
    return host[4:] if host.startswith("www.") else host


def strip_tracking_params(url: str | None) -> str | None:
    """Remove click-tracking parameters and fragments (used for ad IDs only)."""
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith(_TRACKING_PARAM_PREFIXES)
    ]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))


def relative_path(path: Path | str | None) -> str | None:
    """Project-relative POSIX path, so stored paths never contain your username."""
    if path is None:
        return None
    path = Path(path)
    try:
        return path.resolve().relative_to(config.BASE_DIR).as_posix()
    except ValueError:
        pass
    try:
        return os.path.relpath(path, config.BASE_DIR).replace("\\", "/")
    except ValueError:  # different drive on Windows
        return path.name


def now_local() -> datetime:
    """Current time in the report timezone (IST by default)."""
    return datetime.now(timezone(config.TIMESTAMP_UTC_OFFSET))


def split_datetime(dt: datetime) -> tuple[str, str]:
    return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S")
