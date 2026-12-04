"""Rule-based tagging of ad copy for the [Auto] columns.

This is automated interpretation, kept separate from extracted data:
- It reads only the ad's own extracted text (headline, description, callouts,
  sitelinks, other extensions).
- A tag is applied only when a phrase from analysis_rules.py matches, and the
  matched phrase is returned as evidence.
- No match -> None ("NULL" in the report). Nothing is inferred beyond the rules.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from crawler import analysis_rules as rules


def _compile(table: dict[str, list[str]]) -> dict[str, list[re.Pattern]]:
    return {tag: [re.compile(p, re.IGNORECASE) for p in patterns] for tag, patterns in table.items()}


_CTA = _compile(rules.CTA_RULES)
_OFFERS = _compile(rules.OFFER_RULES)
_BENEFITS = _compile(rules.BENEFIT_RULES)
_POSITIONING = _compile(rules.POSITIONING_RULES)


@dataclass
class ContentTags:
    cta: dict[str, str] = field(default_factory=dict)            # tag -> first matched phrase
    offers: dict[str, str] = field(default_factory=dict)
    benefits: dict[str, str] = field(default_factory=dict)
    positioning: dict[str, list[str]] = field(default_factory=dict)  # tag -> all matched phrases
    main_message: str | None = None

    def evidence(self) -> str | None:
        parts = []
        for label, table in (("CTA", self.cta), ("Offer", self.offers), ("Benefit", self.benefits)):
            parts += [f'{label} "{tag}" <- "{phrase}"' for tag, phrase in table.items()]
        parts += [f'Positioning "{tag}" <- "{", ".join(phrases)}"' for tag, phrases in self.positioning.items()]
        return "; ".join(parts) or None


def ad_text(ad: dict[str, Any]) -> str:
    pieces: list[str] = [ad.get("headline") or "", ad.get("description") or ""]
    pieces += ad.get("callouts") or []
    pieces += [s.get("text", "") + " " + (s.get("description") or "") for s in ad.get("sitelinks") or []]
    pieces += ad.get("other_extensions") or []
    return " \n ".join(p for p in pieces if p)


def _first_matches(text: str, table: dict[str, list[re.Pattern]]) -> dict[str, str]:
    found: dict[str, str] = {}
    for tag, patterns in table.items():
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                found[tag] = match.group(0).strip()
                break
    return found


def _all_matches(text: str, table: dict[str, list[re.Pattern]]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for tag, patterns in table.items():
        phrases: list[str] = []
        for pattern in patterns:
            for match in pattern.finditer(text):
                phrase = match.group(0).strip()
                if phrase.casefold() not in {p.casefold() for p in phrases}:
                    phrases.append(phrase)
        if phrases:
            found[tag] = phrases
    return found


def _sentence_around(text: str, phrase: str, limit: int = 110) -> str:
    """The headline/description fragment containing the phrase, for context."""
    for fragment in re.split(r"(?<=[.!?|])\s+|\s+[|·•]\s+|\n", text):
        if phrase.casefold() in fragment.casefold():
            fragment = fragment.strip(" |·•")
            return fragment if len(fragment) <= limit else fragment[: limit - 1].rstrip() + "…"
    return phrase


def analyse_ad(ad: dict[str, Any]) -> ContentTags:
    text = ad_text(ad)
    tags = ContentTags()
    if not text.strip():
        return tags
    tags.cta = _first_matches(text, _CTA)
    tags.offers = _first_matches(text, _OFFERS)
    tags.benefits = _first_matches(text, _BENEFITS)
    tags.positioning = _all_matches(text, _POSITIONING)

    if tags.positioning:
        priority = {name: i for i, name in enumerate(rules.POSITIONING_PRIORITY)}
        best = sorted(tags.positioning.items(), key=lambda kv: (-len(kv[1]), priority.get(kv[0], 99)))[0]
        tag, phrases = best
        tags.main_message = f'{tag}: "{_sentence_around(text, phrases[0])}"'
    return tags


def join_tags(values) -> str | None:
    values = list(values)
    return ", ".join(values) if values else None
