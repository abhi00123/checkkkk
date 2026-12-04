"""Extract fields from each detected ad block.

Rules:
- Only text visible in the ad block is used. Nothing is guessed.
- A field that cannot be found is None ("NULL" in the report).
- If the advertiser name is not shown, the domain is used and the record says
  advertiser_name_source = "Derived from domain".
- The landing page URL is read from link attributes only. Links are never opened.
"""
from __future__ import annotations

import copy
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, Declaration, Doctype, NavigableString, ProcessingInstruction, Tag

from crawler.ad_detector import (
    LABEL_TEXTS,
    AdBlock,
    detect_ads,
    find_heading_links,
    find_label_elements,
    is_inside,
    parse_html,
)
from crawler.logging_setup import get_logger
from crawler.models import EXTRACT_FAILED, EXTRACT_PARTIAL, EXTRACT_SUCCESS, Ad
from crawler.utils import clean_text, is_google_url, registered_domain

log = get_logger("extractor")

_BLOCK_TAGS = {
    "div", "p", "li", "ul", "ol", "td", "th", "tr", "table", "tbody", "section",
    "article", "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr",
    "dl", "dt", "dd", "nav", "aside", "form", "fieldset",
}
_UI_SELECTOR = (
    "button, svg, g-popup, g-menu, g-dropdown-menu, [role=button], [role=menu], "
    "[role=menuitem], [role=dialog], [aria-haspopup]"
)
_ABOUT_AD_TEXTS = {
    "why this ad?", "why this ad", "about this ad", "about this advertiser", "my ad center",
    "more options", "more", "options", "hide", "report this ad", "hide sponsored results",
    "show sponsored results",
}
_ABOUT_AD_HREF_MARKERS = ("adssettings", "aboutthisad", "myadcenter", "/ads/preferences", "support.google")
_SEPARATORS = {"·", "•", "|", "-", "–", "—", "›", "⋮", "…", "...", ":"}

DISPLAY_URL_RE = re.compile(
    r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?(/[^\s›]*)?(\s*›\s*[^›]{1,80})*$",
    re.IGNORECASE,
)
_HEADLINE_SPLIT_RE = re.compile(r"\s+[|\-–—]\s+")
_CALLOUT_SPLIT_RE = re.compile(r"\s*[·•]\s*")
_PHONE_RE = re.compile(
    r"^(call( us)?:?\s*)?(\+?91[\s-]?)?(\(?0?\d{2,4}\)?[\s-]?\d{3,4}[\s-]?\d{3,4}|1800[\s-]?\d{2,4}[\s-]?\d{3,4}|[6-9]\d{4}[\s-]?\d{5})$",
    re.IGNORECASE,
)
_RATING_RE = re.compile(r"(\b[1-5](\.\d)?\s*(★|stars?|/\s*5)|rating\s*[:\-]?\s*[1-5](\.\d)?|★{2,}|\(\d[\d,]*\s*reviews?\))", re.IGNORECASE)
_STRUCTURED_SNIPPET_RE = re.compile(r"^[A-Z][A-Za-z &/'-]{2,30}:\s*\S[^:]*,[^:]*$")
_MIN_DESCRIPTION_CHARS = 25
_MAX_CALLOUT_CHARS = 40


# --------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------
def _is_block(tag: Tag) -> bool:
    return tag.name in _BLOCK_TAGS or tag.name.startswith("g-")


def _visible_strings(root: Tag):
    for string in root.find_all(string=True):
        if isinstance(string, (Comment, Declaration, Doctype, ProcessingInstruction)):
            continue
        if isinstance(string, NavigableString):
            yield string


def text_blocks(root: Tag) -> list[str]:
    """Visible text grouped by its nearest block-level element, in page order."""
    groups: dict[int, list[str]] = {}
    order: list[int] = []
    for string in _visible_strings(root):
        node = string.parent
        while node is not None and node is not root and not _is_block(node):
            node = node.parent
        key = id(node if node is not None else root)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(str(string))
    blocks: list[str] = []
    for key in order:
        text = clean_text(" ".join(groups[key]))
        if text:
            blocks.append(text)
    return blocks


def _is_noise(text: str) -> bool:
    if text.casefold() in LABEL_TEXTS or text in _SEPARATORS:
        return True
    return not any(ch.isalnum() for ch in text)


def looks_like_display_url(text: str | None) -> bool:
    return bool(text) and len(text) <= 160 and bool(DISPLAY_URL_RE.match(text))


# --------------------------------------------------------------------------
# URLs
# --------------------------------------------------------------------------
def _is_http(url: str | None) -> bool:
    return bool(url) and url.lower().startswith(("http://", "https://"))


def _adurl_from_redirect(url: str | None) -> str | None:
    if not url:
        return None
    absolute = urljoin("https://www.google.com", url)
    if not is_google_url(absolute):
        return None
    query = parse_qs(urlsplit(absolute).query)
    for key in ("adurl", "url", "q"):
        for value in query.get(key, []):
            if _is_http(value) and not is_google_url(value):
                return value
    return None


def resolve_landing_url(link: Tag | None) -> str | None:
    """Destination URL from the link's attributes, without following any link."""
    if link is None:
        return None
    href = (link.get("href") or "").strip()
    if _is_http(href) and not is_google_url(href):
        return href
    for candidate in re.split(r",(?=https?://)", (link.get("data-pcu") or "").strip()):
        candidate = candidate.strip()
        if _is_http(candidate) and not is_google_url(candidate):
            return candidate
    for attr in ("href", "data-rw"):
        resolved = _adurl_from_redirect(link.get(attr))
        if resolved:
            return resolved
    return None


# --------------------------------------------------------------------------
# Field extraction
# --------------------------------------------------------------------------
def _find_display_url(scope: Tag) -> tuple[str | None, Tag | None]:
    best_text: str | None = None
    best_el: Tag | None = None
    for el in scope.find_all(True):
        text = clean_text(el.get_text(" ", strip=True))
        if looks_like_display_url(text) and (best_text is None or len(text) > len(best_text)):
            best_text, best_el = text, el
    return best_text, best_el


def _candidate_names(strings, excluded: list[Tag], stop_at: Tag | None = None):
    for string in strings:
        if stop_at is not None and is_inside(string, stop_at):
            return
        if any(is_inside(string, ex) for ex in excluded if ex is not None):
            continue
        text = clean_text(str(string))
        if not text or _is_noise(text) or len(text) > 80:
            continue
        if text.startswith("›") or looks_like_display_url(text):
            continue
        yield text


def _find_advertiser(unit: Tag, main_link: Tag | None, heading: Tag | None, display_el: Tag | None) -> str | None:
    excluded = [heading, display_el] + find_label_elements(unit)
    if main_link is not None:
        for name in _candidate_names(_visible_strings(main_link), excluded):
            return name
        # Name shown above the link, outside it.
        for name in _candidate_names(_visible_strings(unit), excluded, stop_at=main_link):
            return name
    return None


def _split_headline(headline: str | None) -> list[str]:
    if not headline:
        return []
    parts = [p.strip() for p in _HEADLINE_SPLIT_RE.split(headline) if p.strip()]
    return parts if len(parts) > 1 else []


def _sitelinks(unit: Tag, main_link: Tag | None) -> tuple[list[dict], list[Tag], list[str]]:
    sitelinks: list[dict] = []
    consumed: list[Tag] = []
    phones: list[str] = []
    seen_texts: set[str] = set()
    for link in unit.find_all("a", href=True):
        if main_link is not None and (link is main_link or is_inside(link, main_link)):
            continue
        href = link.get("href", "")
        text = clean_text(link.get_text(" ", strip=True))
        if href.lower().startswith("tel:"):
            phones.append(text or href[4:])
            consumed.append(link)
            continue
        if not text or text.casefold() in _ABOUT_AD_TEXTS or text.casefold() in LABEL_TEXTS:
            consumed.append(link)
            continue
        if any(marker in href.lower() for marker in _ABOUT_AD_HREF_MARKERS):
            consumed.append(link)
            continue
        if looks_like_display_url(text):
            consumed.append(link)
            continue
        cell = link.find_parent(["td", "li"])
        if cell is not None and (
            not is_inside(cell, unit)
            or (main_link is not None and is_inside(main_link, cell))
            or len(cell.find_all("a", href=True)) != 1
        ):
            cell = None
        description = None
        if cell is not None:
            cell_text = clean_text(cell.get_text(" ", strip=True)) or ""
            remainder = clean_text(cell_text.replace(text, "", 1))
            if remainder and len(remainder) >= 8 and not _is_noise(remainder):
                description = remainder
        key = text.casefold()
        if key in seen_texts:
            consumed.append(cell or link)
            continue
        seen_texts.add(key)
        sitelinks.append({"text": text, "url": resolve_landing_url(link), "description": description})
        consumed.append(cell or link)
    return sitelinks, consumed, phones


def _classify_blocks(blocks: list[str], skip: set[str]) -> tuple[list[str], list[str], list[str]]:
    description_parts: list[str] = []
    callouts: list[str] = []
    others: list[str] = []
    for text in blocks:
        if _is_noise(text) or text.casefold() in skip:
            continue
        if _PHONE_RE.match(text):
            others.append(f"Phone: {text}")
            continue
        if _RATING_RE.search(text) and len(text) <= 80:
            others.append(f"Rating: {text}")
            continue
        if _STRUCTURED_SNIPPET_RE.match(text) and len(text) <= 200:
            others.append(f"Structured snippet: {text}")
            continue
        segments = [s for s in _CALLOUT_SPLIT_RE.split(text) if s and not _is_noise(s)]
        if len(segments) >= 2 and all(len(s) <= _MAX_CALLOUT_CHARS and not s.endswith(".") for s in segments):
            callouts.extend(segments)
            continue
        if len(text) >= _MIN_DESCRIPTION_CHARS:
            if text not in description_parts:
                description_parts.append(text)
            continue
        others.append(text)
    return description_parts, callouts, others


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for item in items:
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def extract_ad(block: AdBlock, keyword: str, search_date: str, search_time: str) -> Ad:
    ad = Ad(
        keyword=keyword,
        search_date=search_date,
        search_time=search_time,
        ad_position=block.position,
        position_rank=block.position_rank,
        page_rank=block.page_rank,
        sponsored_label=block.label,
        detection_signals=list(block.signals),
    )
    unit = copy.copy(block.element)
    for ui in unit.select(_UI_SELECTOR):
        ui.extract()
    ad.raw_text = "\n".join(text_blocks(unit)) or None

    try:
        pairs = find_heading_links(unit)
        heading, main_link = pairs[0] if pairs else (None, None)
        if main_link is None:
            main_link = next((a for a in unit.find_all("a", href=True) if clean_text(a.get_text(" ", strip=True))), None)

        ad.headline = clean_text(heading.get_text(" ", strip=True)) if heading is not None else None
        ad.headline_variations = _split_headline(ad.headline)

        display_text, display_el = _find_display_url(main_link) if main_link is not None else (None, None)
        if display_text is None:
            display_text, display_el = _find_display_url(unit)
        ad.display_url = display_text

        ad.landing_page_url = resolve_landing_url(main_link)
        ad.landing_domain = registered_domain(ad.landing_page_url)

        name = _find_advertiser(unit, main_link, heading, display_el)
        if name:
            ad.advertiser_name, ad.advertiser_name_source = name, "Displayed"
        else:
            domain = ad.landing_domain or _domain_from_display(ad.display_url)
            if domain:
                ad.advertiser_name, ad.advertiser_name_source = domain, "Derived from domain"

        ad.sitelinks, consumed, phones = _sitelinks(unit, main_link)

        # Remaining text = description, callouts, other extensions.
        body = unit
        for el in [main_link, display_el] + consumed + find_label_elements(body):
            # extract() (not decompose) keeps nested elements intact, so the
            # is_inside() check stays valid for elements removed with a parent.
            if el is not None and el is not body and is_inside(el, body):
                el.extract()
        skip = {t.casefold() for t in (ad.headline, ad.advertiser_name, ad.display_url) if t}
        description_parts, callouts, others = _classify_blocks(text_blocks(body), skip)
        ad.description = clean_text(" ".join(description_parts))
        ad.callouts = _dedupe(callouts)
        ad.other_extensions = _dedupe([f"Phone: {p}" for p in phones] + others)
    except Exception as exc:  # one bad ad must not lose the others
        log.exception("Could not parse ad %s for '%s': %s", block.page_rank, keyword, exc)
        ad.extraction_status = EXTRACT_FAILED
        ad.missing_fields = ["parse error"]
        return ad

    core = {
        "advertiser_name": ad.advertiser_name,
        "headline": ad.headline,
        "description": ad.description,
        "display_url": ad.display_url,
    }
    ad.missing_fields = [name for name, value in core.items() if not value]
    if not ad.landing_page_url:
        ad.missing_fields.append("landing_page_url")
    if not ad.headline:
        ad.extraction_status = EXTRACT_FAILED
    elif any(not value for value in core.values()):
        ad.extraction_status = EXTRACT_PARTIAL
    else:
        ad.extraction_status = EXTRACT_SUCCESS
    return ad


def _domain_from_display(display_url: str | None) -> str | None:
    if not display_url:
        return None
    first = display_url.split("›")[0].strip()
    if not first.lower().startswith(("http://", "https://")):
        first = "https://" + first
    return registered_domain(first)


def extract_ads_from_html(
    html: str, keyword: str, search_date: str, search_time: str
) -> tuple[list[AdBlock], list[Ad]]:
    soup: BeautifulSoup = parse_html(html)
    blocks = detect_ads(soup)
    ads = [extract_ad(block, keyword, search_date, search_time) for block in blocks]
    return blocks, ads
