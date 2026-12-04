import config
from crawler.browser import AD_CLICK_URL_RE
from crawler.page_state import PageState, classify_page
from crawler.screenshots import redact_html
from crawler.search import build_search_url


def test_results_page(serp_html):
    assert classify_page("https://www.google.co.in/search?q=x", 200, serp_html) == PageState.RESULTS


def test_captcha_by_url_and_form():
    assert classify_page("https://www.google.com/sorry/index?continue=x", 429, "") == PageState.CAPTCHA
    html = '<html><body><form id="captcha-form"></form></body></html>'
    assert classify_page("https://www.google.co.in/search?q=x", 200, html) == PageState.CAPTCHA
    text = "<p>Our systems have detected unusual traffic from your computer network.</p>"
    assert classify_page("https://www.google.co.in/search?q=x", 200, text) == PageState.CAPTCHA


def test_access_denied():
    assert classify_page("https://www.google.co.in/search?q=x", 403, "<html></html>") == PageState.ACCESS_DENIED


def test_no_results():
    html = "<div id='search'><div id='rso'></div></div><p>Your search - zzz - did not match any documents.</p>"
    assert classify_page("https://www.google.co.in/search?q=zzz", 200, html) == PageState.NO_RESULTS


def test_unknown_page():
    assert classify_page("https://example.com", 200, "<html><body>hello</body></html>") == PageState.UNKNOWN


def test_search_url_exact_keyword():
    url = build_search_url("term plan insurance")
    assert url.startswith("https://www.google.co.in/search?")
    assert "q=term%20plan%20insurance" in url
    assert "hl=en" in url and "gl=in" in url and "pws=0" in url
    assert "uule" not in url


def test_search_url_with_location(monkeypatch):
    monkeypatch.setattr(config, "SEARCH_LOCATION", "Mumbai,Maharashtra,India")
    url = build_search_url("term plans")
    assert "&uule=w+CAIQICI" in url
    tail = url.split("&uule=w+CAIQICI", 1)[1]
    assert "+" not in tail and "/" not in tail


def test_ad_click_guard():
    assert AD_CLICK_URL_RE.search("https://www.googleadservices.com/pagead/aclk?sa=L&ai=1")
    assert AD_CLICK_URL_RE.search("https://www.google.co.in/aclk?sa=l&ai=1")
    assert AD_CLICK_URL_RE.search("https://ad.doubleclick.net/ddm/clk/123")
    assert not AD_CLICK_URL_RE.search("https://www.google.co.in/search?q=term+plan")
    assert not AD_CLICK_URL_RE.search("https://www.alphalife.example/term-plan")


def test_redacted_html_drops_location_scripts_and_hidden_inputs(serp_html):
    redacted = redact_html(serp_html)
    assert "From your IP address" not in redacted
    assert "SESSIONTOKEN123" not in redacted
    assert "<script" not in redacted
    assert "Alpha Life Insurance" in redacted
