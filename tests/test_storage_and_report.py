import json
import zipfile

from openpyxl import load_workbook

import config
import privacy_check
from crawler.ad_extractor import extract_ads_from_html
from crawler.excel_report import build_report
from crawler.models import STATUS_NO_ADS, STATUS_PENDING, STATUS_SUCCESS, KeywordResult
from crawler.storage import ResultStore, assign_ids


def _store(tmp_path):
    return ResultStore(tmp_path / "ads_data.json", tmp_path / "progress.json")


def _record_sample(store, serp_html):
    _, ads = extract_ads_from_html(serp_html, "term plan insurance", "2026-12-04", "10:00:00")
    for ad in ads:
        ad.screenshot = "output/screenshots/keyword_001/serp_full.png"
    idx = store.folder_index_for("term plan insurance")
    store.record(KeywordResult("term plan insurance", idx, STATUS_SUCCESS, "2026-12-04", "10:00:00",
                               len(ads), "output/screenshots/keyword_001/serp_full.png", None, 1), ads)
    idx2 = store.folder_index_for("term policies")
    store.record(KeywordResult("term policies", idx2, STATUS_NO_ADS, "2026-12-04", "10:01:00", attempts=1))
    return ads


def test_ids_ignore_tracking_params():
    from crawler.models import Ad
    a = Ad("k", "d", "t", advertiser_name="A", headline="H", description="D",
           landing_page_url="https://x.example/p?utm_source=g&gclid=1")
    b = Ad("k", "d", "t", advertiser_name="a", headline="h ", description="D",
           landing_page_url="https://x.example/p")
    c = Ad("other keyword", "d", "t", advertiser_name="A", headline="H", description="D",
           landing_page_url="https://x.example/p")
    assign_ids([a, b])
    assign_ids([c])
    assert a.ad_id == b.ad_id and b.is_duplicate
    assert c.creative_id == a.creative_id and c.ad_id != a.ad_id


def test_resume_state_and_replace_semantics(tmp_path, serp_html):
    store = _store(tmp_path)
    _record_sample(store, serp_html)
    reloaded = _store(tmp_path)
    assert reloaded.is_complete("term plan insurance")
    assert reloaded.is_complete("term policies")
    assert reloaded.status_of("best term plans") == STATUS_PENDING
    assert reloaded.folder_index_for("term plan insurance") == 1
    assert reloaded.folder_index_for("brand new keyword") == 3
    # Re-recording a keyword replaces its ads instead of appending.
    _record_sample(reloaded, serp_html)
    data = json.loads((tmp_path / "ads_data.json").read_text(encoding="utf-8"))
    assert len(data["ads"]) == 5
    assert data["ads"][0]["landing_page_url"].startswith("https://www.alphalife.example")


def test_excel_report(tmp_path, serp_html):
    store = _store(tmp_path)
    _record_sample(store, serp_html)
    keywords = ["term plan insurance", "term policies", "not searched yet"]
    path = build_report(store, keywords, tmp_path / "report.xlsx")

    wb = load_workbook(path)
    assert wb.sheetnames == ["All Ads", "Keyword Summary", "Advertiser Analysis", "Ad Content Analysis", "Read Me"]
    assert wb.properties.creator == config.REPORT_AUTHOR

    all_ads = wb["All Ads"]
    headers = [c.value for c in all_ads[1]]
    rows = [dict(zip(headers, [c.value for c in r])) for r in all_ads.iter_rows(min_row=2)]
    assert len(rows) == 6  # 5 ads + 1 "No Sponsored Ads Found" row
    assert rows[-1]["Extraction Status"] == STATUS_NO_ADS
    gamma = next(r for r in rows if r["Ad Headline"] == "Gamma Term Plans")
    assert gamma["Ad Description"] == "NULL"

    summary = wb["Keyword Summary"]
    sh = [c.value for c in summary[1]]
    srows = {r[0].value: dict(zip(sh, [c.value for c in r])) for r in summary.iter_rows(min_row=2)}
    assert srows["term plan insurance"]["Total Ads Found"] == 4      # repeat excluded
    assert srows["term plan insurance"]["Number of Unique Advertisers"] == 4
    assert srows["not searched yet"]["Crawl Status"] == STATUS_PENDING

    content = wb["Ad Content Analysis"]
    auto_headers = [c for c in content[1] if str(c.value).startswith("[Auto]")]
    assert auto_headers and all(c.fill.fgColor.rgb.endswith("C65911") for c in auto_headers)

    # No absolute paths (which contain the Windows username) inside the workbook.
    with zipfile.ZipFile(path) as archive:
        blob = "".join(archive.read(n).decode("utf-8", "ignore") for n in archive.namelist())
    assert str(config.BASE_DIR) not in blob
    assert str(config.BASE_DIR).replace("\\", "/") not in blob


def test_privacy_check_finds_planted_term(tmp_path):
    out = tmp_path / "output"
    out.mkdir()
    (out / "clean.json").write_text('{"a": 1}', encoding="utf-8")
    (out / "leaky.log").write_text("path C:/Users/someone.private/x", encoding="utf-8")
    hits = privacy_check.scan(out, ["someone.private"])
    assert hits == [("output/leaky.log", "someone.private", 1)]
