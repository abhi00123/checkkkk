"""Crawl orchestration.

One or more workers (threads) take keywords from a shared queue. Each worker
has its own isolated Chromium and still gets a fresh context per keyword.
Results are saved after every keyword under a lock. If any worker hits a
CAPTCHA / block page, a shared stop signal ends the whole run: no worker
starts another search.
"""
from __future__ import annotations

import itertools
import random
import threading
from dataclasses import dataclass, field
from queue import Empty, Queue

from playwright.sync_api import Error as PlaywrightError

import config
from crawler import screenshots
from crawler.ad_extractor import extract_ads_from_html
from crawler.browser import BrowserManager
from crawler.errors import (
    AccessBlockedError,
    AccessDeniedError,
    CaptchaDetectedError,
    NavigationError,
    UnrecognisedPageError,
)
from crawler.logging_setup import get_logger
from crawler.models import (
    STATUS_BLOCKED,
    STATUS_FAILED,
    STATUS_NO_ADS,
    STATUS_NO_RESULTS,
    STATUS_SUCCESS,
    Ad,
    KeywordResult,
)
from crawler.page_state import PageState
from crawler.search import load_results_page
from crawler.storage import ResultStore
from crawler.utils import now_local, split_datetime

log = get_logger("pipeline")


@dataclass
class RunOutcome:
    processed: list[str] = field(default_factory=list)
    workers: int = 1
    blocked_keyword: str | None = None
    blocked_reason: str | None = None
    interrupted: bool = False


def _search_once(
    browser: BrowserManager, keyword: str, folder_index: int, show_headers: bool
) -> tuple[KeywordResult, list[Ad]]:
    """One attempt: load, classify, screenshot, extract. Raises on navigation/block."""
    with browser.new_context() as context:
        page = context.new_page()
        started = now_local()
        loaded = load_results_page(page, keyword, show_headers=show_headers)
        search_date, search_time = split_datetime(started)
        result = KeywordResult(keyword=keyword, folder_index=folder_index, attempts=1,
                               search_date=search_date, search_time=search_time)

        if loaded.state in (PageState.CAPTCHA, PageState.ACCESS_DENIED):
            shot = screenshots.capture_blocked_page(page, folder_index)
            error_cls = CaptchaDetectedError if loaded.state == PageState.CAPTCHA else AccessDeniedError
            raise error_cls(f"{error_cls.reason} (HTTP {loaded.status}); screenshot: {shot}")
        if loaded.state == PageState.CONSENT:
            raise NavigationError("Google's consent screen could not be dismissed")
        if loaded.state == PageState.UNKNOWN:
            raise UnrecognisedPageError("Page loaded but is not a recognisable Google results page")

        html = loaded.html
        result.screenshot = screenshots.capture_full_page(page, folder_index)
        result.html_snapshot = screenshots.save_html(html, folder_index)

        if loaded.state == PageState.NO_RESULTS:
            result.status = STATUS_NO_RESULTS
            return result, []

        blocks, ads = extract_ads_from_html(html, keyword, search_date, search_time)
        crops = screenshots.capture_ad_crops(page, blocks, folder_index)
        for ad in ads:
            ad.screenshot = result.screenshot
            ad.ad_screenshot = crops.get(ad.page_rank)

        result.ads_found = len(ads)
        result.status = STATUS_SUCCESS if ads else STATUS_NO_ADS
        return result, ads


def process_keyword(
    browser: BrowserManager,
    store: ResultStore,
    keyword: str,
    show_headers: bool = False,
    lock: threading.Lock | None = None,
    stop: threading.Event | None = None,
) -> tuple[KeywordResult, list[Ad]]:
    lock = lock or threading.Lock()
    stop = stop or threading.Event()
    with lock:
        folder_index = store.folder_index_for(keyword)
    last_error: str | None = None
    attempts = 0
    for attempt in range(1, config.MAX_RETRIES + 2):
        attempts = attempt
        try:
            result, ads = _search_once(browser, keyword, folder_index, show_headers and attempt == 1)
            result.attempts = attempt
            return result, ads
        except AccessBlockedError:
            raise
        except (NavigationError, UnrecognisedPageError, PlaywrightError) as exc:
            last_error = f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}"
            if attempt <= config.MAX_RETRIES and not stop.is_set():
                wait = random.uniform(*config.RETRY_BACKOFF_SECONDS)
                log.warning("Attempt %d for '%s' failed (%s). Retrying in %.0f s", attempt, keyword, last_error, wait)
                if stop.wait(wait):
                    break
            else:
                log.error("Giving up on '%s' after %d attempt(s): %s", keyword, attempt, last_error)
                break
        except Exception as exc:  # unexpected bug: do not retry, record and move on
            log.exception("Unexpected error for '%s'", keyword)
            last_error = f"{type(exc).__name__}: {exc}"
            break

    date, time_ = split_datetime(now_local())
    return KeywordResult(keyword=keyword, folder_index=folder_index, status=STATUS_FAILED,
                         search_date=date, search_time=time_, attempts=attempts, error=last_error), []


def crawl(
    keywords: list[str],
    store: ResultStore,
    headless: bool | None = None,
    limit: int | None = None,
    show_headers: bool = False,
    on_progress=None,
    workers: int = 1,
) -> RunOutcome:
    outcome = RunOutcome()
    pending = [k for k in keywords if not store.is_complete(k)]
    if limit is not None:
        pending = pending[:limit]
    if not pending:
        log.info("All keywords are already complete. Use --fresh to start a new crawl.")
        return outcome

    workers = max(1, min(int(workers), config.MAX_WORKERS, len(pending)))
    outcome.workers = workers
    log.info("%d keyword(s) to search this run (%d already complete), %d worker(s)",
             len(pending), sum(1 for k in keywords if store.is_complete(k)), workers)

    queue: Queue[str] = Queue()
    for keyword in pending:
        queue.put(keyword)
    stop = threading.Event()
    lock = threading.Lock()
    counter = itertools.count(1)
    total = len(pending)
    # Spread worker start times across one delay window so searches don't fire together.
    stagger_step = (sum(config.DELAY_BETWEEN_SEARCHES) / 2) / workers

    def run_worker(worker_id: int) -> None:
        name = f"W{worker_id}"
        if worker_id > 1 and stop.wait((worker_id - 1) * stagger_step):
            return
        try:
            with BrowserManager(headless=headless) as browser:
                while not stop.is_set():
                    try:
                        keyword = queue.get_nowait()
                    except Empty:
                        return
                    with lock:
                        number = next(counter)
                    log.info("[%s %d/%d] Searching: %s", name, number, total, keyword)
                    try:
                        result, ads = process_keyword(browser, store, keyword,
                                                      show_headers=show_headers and number == 1,
                                                      lock=lock, stop=stop)
                    except AccessBlockedError as exc:
                        with lock:
                            folder_index = store.folder_index_for(keyword)
                            date, time_ = split_datetime(now_local())
                            store.record(KeywordResult(keyword=keyword, folder_index=folder_index,
                                                       status=STATUS_BLOCKED, search_date=date, search_time=time_,
                                                       attempts=1, error=str(exc)))
                            if outcome.blocked_keyword is None:
                                outcome.blocked_keyword, outcome.blocked_reason = keyword, str(exc)
                            stop.set()
                        log.error("[%s] Google blocked the search for '%s': %s", name, keyword, exc)
                        log.error("Stopping all workers. Nothing was bypassed. Re-run later to resume.")
                        return

                    with lock:
                        store.record(result, ads)
                        outcome.processed.append(keyword)
                        if on_progress is not None:
                            on_progress()
                    _log_result(name, result, ads)

                    if not queue.empty() and not stop.is_set():
                        wait = random.uniform(*config.DELAY_BETWEEN_SEARCHES)
                        log.info("[%s] Waiting %.0f s before its next search", name, wait)
                        if stop.wait(wait):
                            return
        except Exception:
            log.exception("[%s] Worker stopped unexpectedly; its unfinished keyword stays pending", name)

    threads = [threading.Thread(target=run_worker, args=(i,), name=f"worker-{i}", daemon=True)
               for i in range(1, workers + 1)]
    for thread in threads:
        thread.start()
    try:
        while any(t.is_alive() for t in threads):
            for thread in threads:
                thread.join(timeout=0.5)
    except KeyboardInterrupt:
        outcome.interrupted = True
        stop.set()
        log.warning("Interrupted by user. Waiting for workers to finish their current search...")
        for thread in threads:
            thread.join(timeout=60)
        log.warning("Progress is saved; run again to resume.")
    return outcome


def _log_result(worker: str, result: KeywordResult, ads: list[Ad]) -> None:
    if result.status == STATUS_SUCCESS:
        advertisers = sorted({a.advertiser_name for a in ads if a.advertiser_name})
        partial = sum(1 for a in ads if a.extraction_status != "Success")
        log.info("  [%s] '%s' -> %d ad(s) from %d advertiser(s): %s%s", worker, result.keyword, len(ads),
                 len(advertisers), ", ".join(advertisers), f" ({partial} partial)" if partial else "")
    elif result.status == STATUS_FAILED:
        log.info("  [%s] '%s' -> Failed: %s", worker, result.keyword, result.error)
    else:
        log.info("  [%s] '%s' -> %s", worker, result.keyword, result.status)


def reparse(keywords: list[str], store: ResultStore) -> int:
    """Re-extract ads from saved page.html files. Sends no requests to Google."""
    count = 0
    for keyword in keywords:
        result_dict = store.result_for(keyword)
        if not result_dict or not result_dict.get("html_snapshot"):
            continue
        html_path = config.BASE_DIR / result_dict["html_snapshot"]
        if not html_path.exists():
            log.warning("Saved HTML missing for '%s' (%s)", keyword, result_dict["html_snapshot"])
            continue
        result = KeywordResult(**result_dict)
        _, ads = extract_ads_from_html(html_path.read_text(encoding="utf-8"), keyword,
                                       result.search_date or "", result.search_time or "")
        for ad in ads:
            ad.screenshot = result.screenshot
            ad.ad_screenshot = screenshots.existing_crop(result.folder_index, ad.page_rank)
        if result.status in (STATUS_SUCCESS, STATUS_NO_ADS):
            result.status = STATUS_SUCCESS if ads else STATUS_NO_ADS
        result.ads_found = len(ads)
        result.attempts = 0  # re-parsing is not a new search attempt
        store.record(result, ads)
        count += 1
        log.info("Re-parsed '%s': %d ad(s)", keyword, len(ads))
    return count
