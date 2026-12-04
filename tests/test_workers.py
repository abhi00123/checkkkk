"""Worker orchestration tests with a fake browser (no network, no Chromium)."""
import threading
import time

import config
from crawler import pipeline
from crawler.errors import CaptchaDetectedError
from crawler.models import STATUS_BLOCKED, STATUS_NO_ADS, STATUS_PENDING, KeywordResult
from crawler.storage import ResultStore


class FakeBrowser:
    instances = 0
    _lock = threading.Lock()

    def __init__(self, headless=None):
        with FakeBrowser._lock:
            FakeBrowser.instances += 1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _setup(monkeypatch, tmp_path, fake_process):
    FakeBrowser.instances = 0
    monkeypatch.setattr(pipeline, "BrowserManager", FakeBrowser)
    monkeypatch.setattr(pipeline, "process_keyword", fake_process)
    monkeypatch.setattr(config, "DELAY_BETWEEN_SEARCHES", (0, 0))
    return ResultStore(tmp_path / "ads.json", tmp_path / "progress.json")


def test_four_workers_process_every_keyword_once(monkeypatch, tmp_path):
    seen, seen_lock = [], threading.Lock()

    def fake_process(browser, store, keyword, show_headers=False, lock=None, stop=None):
        with lock:
            index = store.folder_index_for(keyword)
        with seen_lock:
            seen.append(keyword)
        time.sleep(0.01)
        return KeywordResult(keyword, index, STATUS_NO_ADS, "d", "t", attempts=1), []

    store = _setup(monkeypatch, tmp_path, fake_process)
    keywords = [f"keyword {i}" for i in range(12)]
    outcome = pipeline.crawl(keywords, store, workers=4)

    assert outcome.workers == 4
    assert FakeBrowser.instances == 4                      # one isolated browser per worker
    assert sorted(seen) == sorted(keywords)                 # each keyword searched exactly once
    assert all(store.is_complete(k) for k in keywords)
    indices = sorted(store.progress[k]["folder_index"] for k in keywords)
    assert indices == list(range(1, 13))                    # no folder collisions


def test_block_in_one_worker_stops_all(monkeypatch, tmp_path):
    def fake_process(browser, store, keyword, show_headers=False, lock=None, stop=None):
        with lock:
            index = store.folder_index_for(keyword)
        if keyword == "keyword 2":
            raise CaptchaDetectedError("CAPTCHA / unusual-traffic page (HTTP 200)")
        time.sleep(0.05)
        return KeywordResult(keyword, index, STATUS_NO_ADS, "d", "t", attempts=1), []

    store = _setup(monkeypatch, tmp_path, fake_process)
    keywords = [f"keyword {i}" for i in range(20)]
    outcome = pipeline.crawl(keywords, store, workers=3)

    assert outcome.blocked_keyword == "keyword 2"
    assert store.status_of("keyword 2") == STATUS_BLOCKED
    pending = [k for k in keywords if store.status_of(k) == STATUS_PENDING]
    assert len(pending) >= 15                               # the rest were never searched


def test_workers_capped_by_keyword_count_and_max(monkeypatch, tmp_path):
    def fake_process(browser, store, keyword, show_headers=False, lock=None, stop=None):
        with lock:
            index = store.folder_index_for(keyword)
        return KeywordResult(keyword, index, STATUS_NO_ADS, "d", "t", attempts=1), []

    store = _setup(monkeypatch, tmp_path, fake_process)
    assert pipeline.crawl(["a", "b"], store, workers=4).workers == 2
    store2 = ResultStore(tmp_path / "ads2.json", tmp_path / "progress2.json")
    assert pipeline.crawl([f"k{i}" for i in range(9)], store2, workers=9).workers == config.MAX_WORKERS
