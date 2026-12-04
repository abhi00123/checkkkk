from crawler.analysis import analyse_ad


ALPHA = {
    "headline": "₹1 Cr Term Plan @ ₹449/month | Tax Benefits u/s 80C",
    "description": "Get 99.4% claims settled. Cover till 99 years. Calculate premium online in 2 minutes.",
    "callouts": ["Tax Benefits", "No Medical Tests", "Instant Policy"],
    "sitelinks": [{"text": "Premium Calculator", "description": "Check your premium in 2 mins"}],
    "other_extensions": [],
}


def test_tags_come_from_ad_text():
    tags = analyse_ad(ALPHA)
    assert "Calculate Premium" in tags.cta
    assert "Price per period" in tags.offers
    for benefit in ("Tax benefits", "Claim settlement ratio", "Long cover term", "High sum assured", "No medical tests"):
        assert benefit in tags.benefits, benefit
    assert "Price-led" in tags.positioning
    assert tags.main_message is not None
    evidence = tags.evidence()
    assert 'CTA "Calculate Premium"' in evidence
    assert "449/month" in evidence


def test_no_match_means_no_tags():
    tags = analyse_ad({"headline": "Welcome", "description": "Hello there."})
    assert not tags.cta and not tags.offers and not tags.benefits and not tags.positioning
    assert tags.main_message is None
    assert tags.evidence() is None


def test_rupee_pattern_does_not_fire_inside_words():
    tags = analyse_ad({"headline": "Support hours 24 7 days", "description": "Open all hours 9 a week"})
    assert "Price per period" not in tags.offers
