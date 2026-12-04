"""Phrase rules for the automated [Auto] columns in the Ad Content Analysis sheet.

Each tag maps to a list of regular expressions (case-insensitive). A tag is
applied only when one of its patterns matches the ad's own text, and the
matched phrase is shown in the [Auto] Evidence column. Edit freely: add a
pattern, rename a tag, or remove one. No code changes are needed elsewhere.
"""

RUPEE = r"(?:₹|\brs\.?|\binr)\s?"

CTA_RULES: dict[str, list[str]] = {
    "Buy Now": [r"\bbuy (?:now|online|today)\b", r"\bbuy (?:a |your )?term (?:plan|insurance|cover)\b"],
    "Get Quote": [r"\bget (?:a |your |free |instant )?quotes?\b", r"\bfree quotes?\b", r"\binstant quotes?\b"],
    "Calculate Premium": [r"\bcalculate (?:your |the )?premiums?\b", r"\bpremium calculator\b",
                          r"\bcheck (?:your |the )?premiums?\b", r"\bknow your premium\b"],
    "Compare Plans": [r"\bcompare\b"],
    "Apply Now": [r"\bapply (?:now|online|today)\b"],
    "Get Started": [r"\bget started\b", r"\bstart (?:now|today)\b"],
    "Check / View Plans": [r"\b(?:check|view|explore|see|browse) (?:all |our |the )?(?:plans|options|policies)\b"],
    "Talk to an Advisor": [r"\b(?:talk|speak|chat) (?:to|with) (?:an? |our )?(?:expert|advisor|adviser|advisors|experts)\b",
                           r"\bcall (?:now|us|today)\b", r"\bfree (?:consultation|advice)\b"],
    "Request Call Back": [r"\b(?:request|get|book) (?:a |free )?call ?back\b"],
    "Learn More": [r"\b(?:learn|know|read|find out) more\b"],
    "Secure / Protect Now": [r"\b(?:secure|protect) (?:your )?(?:family|loved ones|future) (?:now|today)\b"],
}

OFFER_RULES: dict[str, list[str]] = {
    "Percentage discount": [r"\b(?:up ?to |upto )?\d{1,2}(?:\.\d)?\s?% (?:off|discount|online discount|savings?)\b",
                            r"\b(?:discount|off) of (?:up ?to )?\d{1,2}(?:\.\d)?\s?%"],
    "Price per period": [RUPEE + r"\d[\d,]*(?:\.\d+)?\s?(?:/|per|a|p\.?)\s?(?:month|mo|day|year|yr|annum|m)\b"],
    "Starting price": [r"\b(?:starting|starts|start|from|just|only|@)\s?(?:at\s)?" + RUPEE + r"\d[\d,]*"],
    "Return of premium / zero cost": [r"\bzero[- ]cost\b", r"\bno[- ]cost\b", r"\breturn of premiums?\b",
                                      r"\bpremiums? (?:back|returned|refund(?:ed)?)\b", r"\brefundable\b",
                                      r"\b100% (?:of )?premiums? (?:back|returned)\b", r"\bget (?:all )?(?:your )?premiums? back\b"],
    "Cashback": [r"\bcash ?back\b"],
    "Free add-on": [r"\bfree (?:health check-?up|medical (?:check-?up|tests?)|rider|cover|add-?on)s?\b"],
    "Limited-time offer": [r"\blimited (?:time|period)\b", r"\boffer (?:ends|valid)\b", r"\btoday only\b", r"\bhurry\b"],
    "Savings claim": [r"\bsave (?:up ?to |upto )?" + RUPEE + r"?\d", r"\blowest premiums?\b", r"\blow(?:er)? premiums?\b"],
}

BENEFIT_RULES: dict[str, list[str]] = {
    "Tax benefits": [r"\btax (?:benefits?|savings?|free|deductions?|exempt\w*)\b", r"\b80 ?c\b", r"\b80 ?d\b",
                     r"\b10 ?\(\s?10 ?d\s?\)", r"\bsave (?:on )?tax(?:es)?\b"],
    "Claim settlement ratio": [r"\bclaims? settle(?:ment|d)\b", r"\bcsr\b", r"\b9\d(?:\.\d+)?\s?% (?:of )?claims?\b",
                               r"\bclaim (?:paid|settlement) ratio\b"],
    "Long cover term": [r"\b(?:cover|coverage|protection|life cover) (?:till|upto|up to|until) (?:age )?\d{2,3}\b",
                        r"\bwhole life\b", r"\btill (?:age )?(?:99|100)\b"],
    "High sum assured": [RUPEE + r"\d+(?:\.\d+)?\s?(?:cr|crore|crores|lakh|lac|l)\b",
                         r"\b\d+(?:\.\d+)?\s?(?:cr|crore) (?:cover|life cover|sum assured)\b"],
    "Critical illness cover": [r"\bcritical illness(?:es)?\b", r"\bcancer\b", r"\bheart (?:attack|disease)\b"],
    "Accidental death benefit": [r"\baccident(?:al)? (?:death|cover|benefit|disability)\b"],
    "Waiver of premium": [r"\bwaiver of premiums?\b", r"\bpremium waiver\b"],
    "Terminal illness cover": [r"\bterminal illness\b"],
    "Quick / easy claims": [r"\b(?:instant|quick|fast|easy|hassle[- ]free|same[- ]day|smooth) claims?\b",
                            r"\bclaims? (?:in|within) \d+ (?:hours?|hrs?|days?)\b"],
    "No medical tests": [r"\bno (?:medical|medicals|health check-?ups?|medical tests?)\b", r"\bwithout (?:a )?medical"],
    "Online / instant issuance": [r"\b(?:instant|online|quick) (?:policy|issuance|purchase|approval)\b",
                                  r"\bin (?:\d+|few|a few) (?:minutes|mins|clicks|steps)\b", r"\bpaperless\b",
                                  r"\b100% online\b"],
    "Flexible payout": [r"\b(?:monthly|regular) (?:income|payouts?)\b", r"\blump ?sum\b",
                        r"\bflexible (?:payouts?|premiums?|payment|payment terms?)\b"],
    "Riders / add-ons": [r"\briders?\b", r"\badd-?ons?\b"],
    "Family protection": [r"\b(?:family|families|loved ones|spouse|children)\b"],
    "Women-specific": [r"\bwomen\b", r"\bfemale\b", r"\bhousewi(?:fe|ves)\b"],
    "NRI cover": [r"\bnris?\b", r"\bnon[- ]resident\b"],
    "Senior / age-specific": [r"\bseniors?\b", r"\bsenior citizens?\b", r"\b(?:age|aged|over|above) (?:45|50|55|60|65)\b"],
}

POSITIONING_RULES: dict[str, list[str]] = {
    "Price-led": [r"\bcheap(?:est)?\b", r"\blowest\b", r"\baffordable\b", r"\blow(?:er)? premiums?\b",
                  RUPEE + r"\d[\d,]*\s?(?:/|per)\s?(?:month|mo|day)\b", r"\bzero[- ]cost\b", r"\bdiscount\b",
                  r"\bbudget\b"],
    "Trust / claims-led": [r"\bclaims? settle", r"\btrusted\b", r"\b(?:irdai|irda)\b", r"\bsince (?:19|20)\d\d\b",
                           r"\b\d+(?:\.\d+)?\s?(?:lakh|crore|million|cr|mn)\+? (?:customers|families|policies|lives|users)\b",
                           r"\baward(?:s|ed)?\b", r"\b\d+\+? years? of (?:trust|experience|service|excellence)\b",
                           r"\bno\.? ?1\b", r"\bleading\b"],
    "Feature-led": [r"\briders?\b", r"\bcritical illness\b", r"\breturn of premiums?\b", r"\bwhole life\b",
                    r"\b(?:cover|coverage) (?:till|upto|up to) (?:age )?\d{2,3}\b", r"\bwaiver of premium\b",
                    r"\bflexible\b"],
    "Comparison / aggregator": [r"\bcompare\b", r"\b\d+\+? (?:insurers|insurance companies|companies|plans)\b",
                                r"\btop \d+ (?:plans|insurers|term plans)\b", r"\bplans from\b", r"\bbest plans\b"],
    "Convenience-led": [r"\b100% online\b", r"\binstant\b", r"\bpaperless\b", r"\bno medical\b",
                        r"\bin (?:\d+|few|a few) (?:minutes|mins|clicks)\b", r"\beasy\b", r"\bhassle[- ]free\b"],
    "Segment-targeted": [r"\bnris?\b", r"\bwomen\b", r"\bseniors?\b", r"\bsenior citizens?\b", r"\bhousewi(?:fe|ves)\b",
                         r"\bself[- ]employed\b", r"\b(?:age|aged|over|above) (?:45|50|55|60|65)\b"],
}

# When several positioning tags tie on number of matches, this order decides
# which one is reported as the main marketing message.
POSITIONING_PRIORITY = [
    "Price-led",
    "Trust / claims-led",
    "Comparison / aggregator",
    "Feature-led",
    "Segment-targeted",
    "Convenience-led",
]
