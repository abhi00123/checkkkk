"""Browser tests that run entirely offline (page content is set locally)."""
import threading

import pytest

from crawler.browser import BrowserManager
from crawler.screenshots import mask_ip_addresses

playwright_api = pytest.importorskip("playwright.sync_api")

SORRY_PAGE = """
<html><body>
<div>Our systems have detected unusual traffic from your computer network.</div>
<div>IP address: 203.0.113.42<br>Time: 2026-12-04T09:30:14Z<br>URL: https://www.google.co.in/search?q=x</div>
<p>Also seen: 198.51.100.7</p>
</body></html>
"""


def test_ip_addresses_hidden_before_block_screenshot():
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(SORRY_PAGE)
            assert mask_ip_addresses(page) == 2
            text = page.inner_text("body")
        finally:
            browser.close()
    assert "203.0.113.42" not in text
    assert "198.51.100.7" not in text
    assert "IP address: [hidden by crawler]" in text
    assert "2026-12-04T09:30:14Z" in text  # timestamps untouched


def test_isolated_browsers_run_in_parallel_threads():
    """Each worker thread owns its own Playwright + Chromium (offline content only)."""
    results, errors = {}, []

    def worker(i):
        try:
            with BrowserManager(headless=True) as browser:
                with browser.new_context() as context:
                    page = context.new_page()
                    page.set_content(f"<html><body><h1>worker {i}</h1></body></html>")
                    results[i] = (page.inner_text("h1"), context.cookies())
        except Exception as exc:  # surface thread errors to the test
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert not errors, errors
    assert results == {0: ("worker 0", []), 1: ("worker 1", [])}
