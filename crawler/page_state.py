"""Classify a loaded page: normal results, CAPTCHA, access denied, consent, or no results.

These checks run on the page URL, HTTP status and HTML, so they can be unit-tested
without a browser.
"""
from __future__ import annotations

import re
from enum import Enum

from bs4 import BeautifulSoup


class PageState(str, Enum):
    RESULTS = "results"
    NO_RESULTS = "no_results"
    CAPTCHA = "captcha"
    ACCESS_DENIED = "access_denied"
    CONSENT = "consent"
    UNKNOWN = "unknown"


_CAPTCHA_TEXT = (
    "unusual traffic from your computer network",
    "our systems have detected unusual traffic",
    "to continue, please type the characters",
)
_NO_RESULTS_RE = re.compile(
    r"did not match any documents|no results found for|it looks like there aren.t many great matches",
    re.IGNORECASE,
)


def classify_page(url: str, status: int | None, html: str) -> PageState:
    lowered_url = (url or "").lower()
    lowered_html = (html or "").lower()

    # CAPTCHA / unusual-traffic interstitial
    if "/sorry/" in lowered_url or "google.com/sorry" in lowered_url:
        return PageState.CAPTCHA
    if 'id="captcha-form"' in lowered_html or "g-recaptcha" in lowered_html or "recaptcha/api" in lowered_html:
        return PageState.CAPTCHA
    if any(marker in lowered_html for marker in _CAPTCHA_TEXT):
        return PageState.CAPTCHA

    if status in (403, 429):
        return PageState.ACCESS_DENIED

    if "consent.google." in lowered_url:
        return PageState.CONSENT

    soup = BeautifulSoup(html or "", "lxml")
    has_ads = bool(soup.select_one("#tads, #tadsb, #bottomads, [data-text-ad]"))
    has_results = bool(soup.select_one("#search, #rso"))

    if has_ads:
        return PageState.RESULTS
    if _NO_RESULTS_RE.search(soup.get_text(" ", strip=True)[:20000]):
        return PageState.NO_RESULTS
    if has_results:
        rso = soup.select_one("#rso")
        if rso is not None and not rso.get_text(strip=True):
            return PageState.NO_RESULTS
        return PageState.RESULTS
    if soup.select_one('form[action*="consent.google"]'):
        return PageState.CONSENT
    return PageState.UNKNOWN
