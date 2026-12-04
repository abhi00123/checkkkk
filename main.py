"""Google Sponsored Ads Intelligence Crawler - term insurance keywords.

Usage:
    python main.py                 search pending keywords, then build the report
    python main.py --limit 3       search at most 3 pending keywords
    python main.py --workers 4     run 4 parallel browser workers (default 1)
    python main.py --headless      hide the browser window for this run (default: visible)
    python main.py --show-headers  print the request headers sent to Google (screen only)
    python main.py --reparse       re-read saved pages (no Google requests), rebuild report
    python main.py --report-only   rebuild the Excel report from saved JSON
    python main.py --fresh         move previous output to output_archive/ and start over
"""
from __future__ import annotations

import argparse
import shutil
import sys

import config
from crawler.excel_report import build_report
from crawler.keywords import load_keywords
from crawler.logging_setup import setup_logging
from crawler.models import (
    COMPLETE_STATUSES,
    STATUS_BLOCKED,
    STATUS_FAILED,
    STATUS_NO_ADS,
    STATUS_NO_RESULTS,
    STATUS_PENDING,
)
from crawler.pipeline import RunOutcome, crawl, reparse
from crawler.storage import ResultStore
from crawler.utils import normalise_key, now_local, relative_path

EXIT_OK, EXIT_ERROR, EXIT_BLOCKED, EXIT_INTERRUPTED = 0, 1, 2, 130


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect sponsored Google ads for the keywords in keywords.txt.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reparse", action="store_true", help="re-extract ads from saved HTML; no Google requests")
    mode.add_argument("--report-only", action="store_true", help="rebuild the Excel report from saved JSON")
    parser.add_argument("--limit", type=int, default=None, help="search at most N pending keywords this run")
    parser.add_argument("--workers", type=int, default=config.WORKERS,
                        help=f"parallel browser workers, 1-{config.MAX_WORKERS} (default {config.WORKERS})")
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--headed", action="store_true", help="show the browser window (overrides config.HEADLESS)")
    window.add_argument("--headless", action="store_true", help="hide the browser window (overrides config.HEADLESS)")
    parser.add_argument("--show-headers", action="store_true",
                        help="print the request headers sent to Google for the first search (not saved)")
    parser.add_argument("--fresh", action="store_true", help="archive previous output and start a new crawl")
    parser.add_argument("--verbose", action="store_true", help="show debug messages on screen")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if not 1 <= args.workers <= config.MAX_WORKERS:
        parser.error(f"--workers must be between 1 and {config.MAX_WORKERS}")
    return args


def archive_output() -> str | None:
    if not config.OUTPUT_DIR.exists() or not any(config.OUTPUT_DIR.iterdir()):
        return None
    target = config.BASE_DIR / "output_archive" / f"output_{now_local():%Y%m%d_%H%M%S}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(config.OUTPUT_DIR), str(target))
    return relative_path(target)


def safe_build_report(store: ResultStore, keywords: list[str], logger) -> str | None:
    try:
        return relative_path(build_report(store, keywords))
    except Exception:
        logger.exception("Could not build the Excel report (data is still saved in %s)",
                         relative_path(config.ADS_JSON_PATH))
        return None


def print_summary(store: ResultStore, keywords: list[str], outcome: RunOutcome | None, excel: str | None) -> None:
    statuses = {k: store.status_of(k) for k in keywords}
    counted = [a for a in store.ads if not a.get("is_duplicate") and a.get("keyword") in statuses]
    advertisers = {normalise_key(a.get("advertiser_name") or a.get("landing_domain")) for a in counted}
    advertisers.discard("")
    no_ads = [k for k, s in statuses.items() if s in (STATUS_NO_ADS, STATUS_NO_RESULTS)]
    failed = [k for k, s in statuses.items() if s == STATUS_FAILED]
    blocked = [k for k, s in statuses.items() if s == STATUS_BLOCKED]
    pending = [k for k, s in statuses.items() if s == STATUS_PENDING]
    completed = [k for k, s in statuses.items() if s in COMPLETE_STATUSES]

    line = "=" * 66
    print(f"\n{line}\n CRAWL SUMMARY\n{line}")
    print(f" Keywords in keywords.txt        : {len(keywords)}")
    if outcome is not None:
        print(f" Workers used this run           : {outcome.workers}")
        print(f" Keywords processed this run     : {len(outcome.processed)}")
    print(f" Keywords completed (all runs)   : {len(completed)}")
    print(f" Sponsored ads identified        : {len(counted)}")
    print(f" Unique advertisers              : {len(advertisers)}")
    print(f" Keywords with no ads            : {len(no_ads)}")
    for k in no_ads:
        print(f"     - {k}")
    print(f" Failed keywords                 : {len(failed)}")
    for k in failed:
        print(f"     - {k}")
    print(f" Blocked keywords                : {len(blocked)}")
    for k in blocked:
        print(f"     - {k}")
    print(f" Pending keywords                : {len(pending)}")
    print(f" Excel report                    : {excel or 'not written (see log)'}")
    print(f" Log file                        : {relative_path(config.LOG_FILE)}")
    print(line)
    if outcome is not None and outcome.blocked_keyword:
        print(" Google showed a CAPTCHA / block page, so the crawl stopped.")
        print(" Nothing was bypassed. Wait a few hours, then run `python main.py` to resume.")
        print(line)
    elif outcome is not None and outcome.interrupted:
        print(" Run interrupted. Progress is saved; run `python main.py` to resume.")
        print(line)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    args = parse_args(argv)
    archived = archive_output() if args.fresh else None
    if args.headed:
        config.HEADLESS = False
    elif args.headless:
        config.HEADLESS = True
    logger = setup_logging(config.LOG_FILE, verbose=args.verbose)
    if archived:
        logger.info("Previous output moved to %s", archived)

    try:
        keywords = load_keywords(config.KEYWORDS_FILE)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return EXIT_ERROR
    logger.info("Loaded %d keywords from %s", len(keywords), config.KEYWORDS_FILE.name)

    store = ResultStore()
    outcome: RunOutcome | None = None

    if args.report_only:
        pass
    elif args.reparse:
        count = reparse(keywords, store)
        logger.info("Re-parsed %d saved page(s)", count)
    else:
        outcome = crawl(
            keywords,
            store,
            headless=config.HEADLESS,
            limit=args.limit,
            show_headers=args.show_headers,
            on_progress=lambda: safe_build_report(store, keywords, logger),
            workers=args.workers,
        )

    excel = safe_build_report(store, keywords, logger)
    print_summary(store, keywords, outcome, excel)

    if outcome is not None and outcome.blocked_keyword:
        return EXIT_BLOCKED
    if outcome is not None and outcome.interrupted:
        return EXIT_INTERRUPTED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
