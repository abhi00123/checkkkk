"""Open the Google results page for a keyword and check what came back.

The keyword goes into the search URL exactly as written (the same as typing it
into the search box). The only element ever clicked is "Reject all" on Google's
cookie-consent screen, if that screen appears.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import config
from crawler.errors import NavigationError
from crawler.logging_setup import get_logger
from crawler.page_state import PageState, classify_page

log = get_logger("search")

_REJECT_ALL_RE = re.compile(r"^\s*reject all\s*$", re.IGNORECASE)
_RESULTS_READY_SELECTOR = "#search, #rso, #tads, #botstuff, #captcha-form, form[action*='sorry']"
_UULE_KEY = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


@dataclass
class LoadedPage:
    page: Page
    state: PageState
    html: str
    status: int | None
    url: str


def encode_uule(location: str) -> str:
    """Google's location hint parameter for a canonical place name (URL-ready)."""
    raw = location.encode("utf-8")
    encoded = _UULE_KEY[len(raw) % len(_UULE_KEY)] + base64.b64encode(raw).decode("ascii")
    return "w+CAIQICI" + quote(encoded, safe="")


def build_search_url(keyword: str) -> str:
    params = {"q": keyword, "hl": config.LANGUAGE, "gl": config.REGION}
    if config.DISABLE_PERSONALISATION:
        params["pws"] = "0"
    url = f"https://{config.GOOGLE_DOMAIN}/search?{urlencode(params, quote_via=quote)}"
    if config.SEARCH_LOCATION:
        url += "&uule=" + encode_uule(config.SEARCH_LOCATION)
    return url


def _dismiss_consent(page: Page) -> bool:
    """Click 'Reject all' on Google's consent screen if present."""
    button = page.get_by_role("button", name=_REJECT_ALL_RE)
    try:
        if button.count() == 0:
            return False
        button.first.click(timeout=5_000)
        page.wait_for_load_state("domcontentloaded", timeout=config.PAGE_LOAD_TIMEOUT_MS)
        log.info("Dismissed Google's consent screen with 'Reject all'")
        return True
    except PlaywrightError as exc:
        raise NavigationError(f"Consent screen shown but 'Reject all' could not be clicked: {exc}") from exc


def _print_request_headers(response) -> None:
    """Show (on screen only, never saved) exactly what was sent to Google."""
    request = response.request
    chain = []
    while request is not None:
        chain.append(request)
        request = request.redirected_from
    for req in reversed(chain):
        print("\n--- Request headers sent to Google (shown once, not saved) ---")
        print(f"GET {req.url}")
        for name, value in sorted(req.all_headers().items()):
            print(f"  {name}: {value}")
    print("-------------------------------------------------------------\n")


def load_results_page(page: Page, keyword: str, show_headers: bool = False) -> LoadedPage:
    url = build_search_url(keyword)
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=config.PAGE_LOAD_TIMEOUT_MS)
    except PlaywrightTimeoutError as exc:
        raise NavigationError(f"Timed out loading results page: {exc}") from exc
    except PlaywrightError as exc:
        raise NavigationError(f"Could not load results page: {exc}") from exc

    status = response.status if response is not None else None
    if show_headers and response is not None:
        _print_request_headers(response)

    if "consent.google." in page.url or classify_page(page.url, status, page.content()) == PageState.CONSENT:
        if _dismiss_consent(page):
            status = None

    try:
        page.wait_for_selector(_RESULTS_READY_SELECTOR, state="attached", timeout=config.PAGE_LOAD_TIMEOUT_MS)
    except PlaywrightTimeoutError:
        log.debug("Results container did not appear for '%s'; classifying page as-is", keyword)
    try:
        page.wait_for_load_state("load", timeout=10_000)
    except PlaywrightTimeoutError:
        pass
    page.wait_for_timeout(config.SETTLE_TIME_MS)

    html = page.content()
    state = classify_page(page.url, status, html)
    return LoadedPage(page=page, state=state, html=html, status=status, url=page.url)
