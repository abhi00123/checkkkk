"""Screenshots and HTML copies, one folder per keyword.

output/screenshots/keyword_001/
    serp_full.png      full-page screenshot of the results page
    ad_01.png ...      cropped image of each ad (page order)
    page.html          copy of the page HTML, used by --reparse
    blocked_page.png   only if Google showed a CAPTCHA / block page
"""
from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

import config
from crawler.ad_detector import AdBlock
from crawler.logging_setup import get_logger
from crawler.utils import relative_path

log = get_logger("screenshots")

# Google's footer shows the location it derived from the network's IP address.
FOOTER_SELECTORS = ("#footcnt", "#fbar", ".fbar", "footer", '[role="contentinfo"]')
_HIDE_FOOTER_CSS = ", ".join(FOOTER_SELECTORS) + " { visibility: hidden !important; }"


def keyword_dir(folder_index: int) -> Path:
    path = config.SCREENSHOT_DIR / f"keyword_{folder_index:03d}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def hide_location_footer(page: Page) -> None:
    if not config.HIDE_LOCATION_FOOTER:
        return
    try:
        page.add_style_tag(content=_HIDE_FOOTER_CSS)
    except PlaywrightError as exc:
        log.debug("Could not hide footer: %s", exc)


def capture_full_page(page: Page, folder_index: int) -> str | None:
    if not config.SCREENSHOT_ENABLED:
        return None
    target = keyword_dir(folder_index) / "serp_full.png"
    try:
        hide_location_footer(page)
        page.screenshot(path=str(target), full_page=True)
        return relative_path(target)
    except PlaywrightError as exc:
        log.warning("Full-page screenshot failed: %s", exc)
        return None


_MASK_IP_JS = r"""
() => {
  const ipv4 = /\b\d{1,3}(?:\.\d{1,3}){3}\b/g;
  const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  let masked = 0;
  for (const node of nodes) {
    let text = node.nodeValue;
    if (/ip address/i.test(text)) {
      text = text.replace(/(ip address\s*:?)\s*\S+/i, "$1 [hidden by crawler]");
    }
    text = text.replace(ipv4, "[hidden by crawler]");
    if (text !== node.nodeValue) { node.nodeValue = text; masked++; }
  }
  return masked;
}
"""


def mask_ip_addresses(page: Page) -> int:
    """Hide IP addresses that Google prints on its block page, before any screenshot."""
    return int(page.evaluate(_MASK_IP_JS) or 0)


def capture_blocked_page(page: Page, folder_index: int) -> str | None:
    """Screenshot of the CAPTCHA / block page with the IP address hidden."""
    target = keyword_dir(folder_index) / "blocked_page.png"
    try:
        mask_ip_addresses(page)
    except PlaywrightError as exc:
        log.warning("Could not hide the IP address on the block page, so no screenshot was saved: %s", exc)
        return None
    try:
        page.screenshot(path=str(target), full_page=False)
        return relative_path(target)
    except PlaywrightError as exc:
        log.warning("Could not screenshot the block page: %s", exc)
        return None


def capture_ad_crops(page: Page, blocks: list[AdBlock], folder_index: int) -> dict[int, str]:
    """Crop each ad by its CSS path. Best effort: a failed crop is skipped."""
    crops: dict[int, str] = {}
    if not (config.SCREENSHOT_ENABLED and config.SAVE_AD_CROPS):
        return crops
    folder = keyword_dir(folder_index)
    for block in blocks:
        if not block.css_path:
            continue
        target = folder / f"ad_{block.page_rank:02d}.png"
        try:
            locator = page.locator(block.css_path).first
            locator.screenshot(path=str(target), timeout=5_000)
            crops[block.page_rank] = relative_path(target)
        except PlaywrightError as exc:
            log.debug("Could not crop ad %d: %s", block.page_rank, exc)
    return crops


def redact_html(html: str) -> str:
    """Copy of the page without scripts, hidden form values and the location footer."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "noscript"]):
        tag.extract()
    for hidden in soup.select('input[type="hidden"]'):
        hidden.extract()
    if config.HIDE_LOCATION_FOOTER:
        for el in soup.select(", ".join(FOOTER_SELECTORS)):
            el.extract()
    return str(soup)


def save_html(html: str, folder_index: int) -> str | None:
    if not config.SAVE_RAW_HTML:
        return None
    target = keyword_dir(folder_index) / "page.html"
    target.write_text(redact_html(html), encoding="utf-8")
    return relative_path(target)


def existing_crop(folder_index: int, page_rank: int) -> str | None:
    target = config.SCREENSHOT_DIR / f"keyword_{folder_index:03d}" / f"ad_{page_rank:02d}.png"
    return relative_path(target) if target.exists() else None
