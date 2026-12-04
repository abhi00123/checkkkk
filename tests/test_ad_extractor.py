from crawler.ad_detector import detect_ads, parse_html
from crawler.ad_extractor import extract_ads_from_html, resolve_landing_url
from crawler.models import EXTRACT_PARTIAL, EXTRACT_SUCCESS
from crawler.storage import assign_ids
from bs4 import BeautifulSoup


def _ads(html):
    _, ads = extract_ads_from_html(html, "term plan insurance", "2026-12-04", "10:00:00")
    return ads


def test_detects_top_middle_bottom_and_skips_organic(serp_html):
    blocks = detect_ads(parse_html(serp_html))
    assert [b.position for b in blocks] == ["Top", "Top", "Middle", "Bottom", "Bottom"]
    assert [b.page_rank for b in blocks] == [1, 2, 3, 4, 5]
    assert [b.position_rank for b in blocks] == [1, 2, 1, 1, 2]
    texts = " ".join(b.element.get_text(" ") for b in blocks)
    assert "What is Term Insurance" not in texts      # organic result
    assert "just the word Ad" not in texts            # organic result titled "Ad"


def test_full_ad_fields(serp_html):
    ad = _ads(serp_html)[0]
    assert ad.advertiser_name == "Alpha Life Insurance"
    assert ad.advertiser_name_source == "Displayed"
    assert ad.headline == "₹1 Cr Term Plan @ ₹449/month | Tax Benefits u/s 80C"
    assert ad.headline_variations == ["₹1 Cr Term Plan @ ₹449/month", "Tax Benefits u/s 80C"]
    assert ad.description == "Get 99.4% claims settled. Cover till 99 years. Calculate premium online in 2 minutes."
    assert ad.display_url == "https://www.alphalife.example › term-plan"
    assert ad.landing_page_url.startswith("https://www.alphalife.example/term-plan")
    assert ad.landing_domain == "alphalife.example"
    assert ad.callouts == ["Tax Benefits", "No Medical Tests", "Instant Policy"]
    assert ad.other_extensions == ["Structured snippet: Plans: Term Plan, Return of Premium, Women Term Plan"]
    assert ad.sitelinks == [
        {"text": "Premium Calculator", "url": "https://www.alphalife.example/calculator",
         "description": "Check your premium in 2 mins"},
        {"text": "NRI Term Plan", "url": "https://www.alphalife.example/nri", "description": None},
    ]
    assert ad.sponsored_label == "Sponsored"
    assert ad.extraction_status == EXTRACT_SUCCESS
    assert "Why this ad" not in (ad.raw_text or "")


def test_redirect_landing_and_domain_derived_name(serp_html):
    ad = _ads(serp_html)[1]
    assert ad.landing_page_url == "https://compare.example/term"
    assert ad.advertiser_name == "compare.example"
    assert ad.advertiser_name_source == "Derived from domain"
    assert ad.display_url == "compare.example"
    assert ad.description.startswith("Compare plans from top insurers")
    assert ad.extraction_status == EXTRACT_SUCCESS


def test_middle_label_only_ad_is_partial(serp_html):
    ad = _ads(serp_html)[2]
    assert ad.ad_position == "Middle"
    assert ad.headline == "Beta Life Term Insurance"
    assert ad.display_url is None
    assert ad.extraction_status == EXTRACT_PARTIAL
    assert "display_url" in ad.missing_fields


def test_missing_description_is_null_not_guessed(serp_html):
    ad = _ads(serp_html)[4]
    assert ad.headline == "Gamma Term Plans"
    assert ad.description is None
    assert ad.extraction_status == EXTRACT_PARTIAL
    assert ad.missing_fields[0] == "description"


def test_repeat_on_same_page_flagged_duplicate(serp_html):
    ads = _ads(serp_html)
    assign_ids(ads)
    assert ads[0].ad_id == ads[3].ad_id
    assert ads[0].is_duplicate is False
    assert ads[3].is_duplicate is True
    assert sum(a.is_duplicate for a in ads) == 1


def test_no_ads_page():
    html = "<html><body><div id='search'><div id='rso'><div class='g'><a href='https://x.example'><h3>Organic</h3></a></div></div></div></body></html>"
    assert _ads(html) == []


def test_landing_url_never_returns_google_url():
    link = BeautifulSoup('<a href="https://www.googleadservices.com/pagead/aclk?sa=L&adurl=">x</a>', "lxml").a
    assert resolve_landing_url(link) is None
