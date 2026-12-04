"""Load the keyword list from keywords.txt."""
from __future__ import annotations

from pathlib import Path

from crawler.logging_setup import get_logger

log = get_logger("keywords")


def load_keywords(path: Path) -> list[str]:
    """Read one keyword per line; skip blanks, '#' comments and duplicates."""
    if not path.exists():
        raise FileNotFoundError(f"Keyword file not found: {path.name}")

    keywords: list[str] = []
    seen: set[str] = set()
    for line_no, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        keyword = " ".join(raw.split())
        if not keyword or keyword.startswith("#"):
            continue
        key = keyword.casefold()
        if key in seen:
            log.warning("Skipping duplicate keyword on line %d: %s", line_no, keyword)
            continue
        seen.add(key)
        keywords.append(keyword)

    if not keywords:
        raise ValueError(f"No keywords found in {path.name}")
    return keywords
