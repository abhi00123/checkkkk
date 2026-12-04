"""Isolated browser setup.

Privacy guarantees enforced here:
- Playwright's bundled Chromium is launched with launch(), never
  launch_persistent_context(). It uses a temporary profile that is deleted when
  the browser closes, so your installed Chrome, its history, cookies, saved
  passwords and autofill are never opened.
- Each keyword gets a brand-new browser context (no cookies or storage carried
  over), which is closed afterwards.
- No geolocation permission is granted, so the device location is never shared.
- Requests to Google's ad-click endpoints are aborted, so an ad click can never
  be registered even by accident.
- No user-agent spoofing or automation hiding is applied.
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Iterator

from playwright.sync_api import Browser, BrowserContext, Playwright, Route, sync_playwright

import config
from crawler.logging_setup import get_logger

log = get_logger("browser")

AD_CLICK_URL_RE = re.compile(
    r"^https?://[^/]*("
    r"googleadservices\.com/pagead/(aclk|conversion)"
    r"|google\.[a-z.]+/aclk\b"
    r"|doubleclick\.net/[^?]*(clk|click)"
    r")",
    re.IGNORECASE,
)


class BrowserManager:
    """Owns one Chromium process; hands out a fresh context per keyword."""

    def __init__(self, headless: bool | None = None) -> None:
        self.headless = config.HEADLESS if headless is None else headless
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None

    def __enter__(self) -> "BrowserManager":
        self.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def start(self) -> None:
        if config.BROWSER != "chromium":
            raise ValueError("Only Playwright's bundled Chromium is supported (config.BROWSER = 'chromium').")
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self.headless)
        log.info("Started isolated Chromium (%s, %s mode)", self._browser.version,
                 "headless" if self.headless else "headed")

    def close(self) -> None:
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:  # browser may already be gone
                pass
            self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None

    @contextmanager
    def new_context(self) -> Iterator[BrowserContext]:
        if self._browser is None:
            raise RuntimeError("Browser not started")
        context = self._browser.new_context(
            viewport=config.VIEWPORT,
            locale=config.LOCALE,
            timezone_id=config.TIMEZONE,
            accept_downloads=False,
            service_workers="block",
        )
        context.set_default_timeout(config.PAGE_LOAD_TIMEOUT_MS)
        context.route(AD_CLICK_URL_RE, _block_ad_click)
        try:
            yield context
        finally:
            try:
                context.close()
            except Exception:
                pass


def _block_ad_click(route: Route) -> None:
    log.warning("Blocked a request to an ad-click URL (no click was registered)")
    route.abort()
