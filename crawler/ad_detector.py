"""Find sponsored ad blocks on a Google results page.

Google's CSS class names are obfuscated and change often, so detection relies on
markers that have been stable for years:

1. Ad containers: #tads (Top) and #tadsb / #bottomads (Bottom).
2. The data-text-ad attribute Google puts on each text ad.
3. Regions labelled aria-label="Ads" / "Sponsored".
4. An element whose entire text is exactly a sponsored label
   ("Sponsored", "Ad", "Ads", "Sponsored results"). Never a substring match.

A block is an ad if it sits in an ad container, carries data-text-ad, or sits
in a labelled region / under an exact label. Ads outside the top and bottom
containers are reported as Middle. Organic results never carry these markers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

from crawler.models import POSITION_BOTTOM, POSITION_MIDDLE, POSITION_TOP
from crawler.utils import clean_text

LABEL_TEXTS = {"sponsored", "ad", "ads", "sponsored results", "sponsored result", "sponsored ads"}
TOP_CONTAINER_IDS = ("tads",)
BOTTOM_CONTAINER_IDS = ("tadsb", "bottomads")
LABELLED_REGION_SELECTOR = '[aria-label="Ads"], [aria-label="Sponsored"], [aria-label="Sponsored results"]'
HEADING_TAGS = ("h1", "h2", "h3", "h4")
NON_CONTENT_TAGS = ("script", "style", "noscript", "template")

# A labelled group bigger than this is not treated as an ad group (safety net
# so a stray label can never pull organic results into the ad list).
MAX_ADS_PER_LABELLED_GROUP = 4
MAX_LABEL_CLIMB = 8
_CLIMB_STOP_IDS = {"rso", "search", "center_col", "main", "rcnt"}


@dataclass
class AdBlock:
    element: Tag
    position: str
    position_rank: int = 0
    page_rank: int = 0
    label: str | None = None
    signals: list[str] = field(default_factory=list)
    css_path: str | None = None


def parse_html(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html or "", "lxml")
    for tag in soup(list(NON_CONTENT_TAGS)):
        tag.extract()
    return soup


# --------------------------------------------------------------------------
# Tree helpers (identity-based; bs4's == compares structure, not identity)
# --------------------------------------------------------------------------
def is_inside(node: Tag, ancestor: Tag) -> bool:
    parent = node.parent
    while parent is not None:
        if parent is ancestor:
            return True
        parent = parent.parent
    return False


def _overlaps(node: Tag, others: list[Tag]) -> bool:
    return any(node is o or is_inside(node, o) or is_inside(o, node) for o in others)


def is_label_element(tag: Tag) -> bool:
    text = clean_text(tag.get_text(" ", strip=True))
    return bool(text) and text.casefold() in LABEL_TEXTS


def find_label_elements(root: Tag) -> list[Tag]:
    """Smallest elements whose whole text is exactly a sponsored label."""
    labels: list[Tag] = []
    for string in root.find_all(string=True):
        text = clean_text(str(string))
        if not text or text.casefold() not in LABEL_TEXTS:
            continue
        parent = string.parent
        if isinstance(parent, Tag) and is_label_element(parent):
            if not any(parent is seen for seen in labels):
                labels.append(parent)
    return labels


def _is_heading(tag: Tag) -> bool:
    return tag.name in HEADING_TAGS or tag.get("role") == "heading"


def find_heading_links(root: Tag) -> list[tuple[Tag, Tag]]:
    """(heading, link) pairs: a heading inside a link or a link inside a heading."""
    pairs: list[tuple[Tag, Tag]] = []
    for heading in root.find_all(_is_heading):
        if is_label_element(heading):
            continue
        link = heading.find_parent("a", href=True)
        if link is not None and not (link is root or is_inside(link, root)):
            link = None
        if link is None:
            link = heading.find("a", href=True)
        if link is None:
            continue
        if any(link is existing for _, existing in pairs):
            continue
        pairs.append((heading, link))
    return pairs


# --------------------------------------------------------------------------
# Splitting a container into individual ad units
# --------------------------------------------------------------------------
def find_units(container: Tag) -> list[Tag]:
    marked = [el for el in container.find_all(attrs={"data-text-ad": True})]
    marked = [el for el in marked if not any(is_inside(el, other) for other in marked if other is not el)]
    if marked:
        return marked

    pairs = find_heading_links(container)
    if not pairs:
        return []
    if len(pairs) == 1:
        return [container]

    links = [link for _, link in pairs]
    units: list[Tag] = []
    for link in links:
        unit = link
        while unit.parent is not None and unit.parent is not container:
            parent = unit.parent
            if sum(1 for other in links if other is not link and is_inside(other, parent)) > 0:
                break
            unit = parent
        if not _overlaps(unit, units):
            units.append(unit)
    return units


def _group_for_label(label: Tag) -> Tag | None:
    node = label.parent
    for _ in range(MAX_LABEL_CLIMB):
        if node is None or node.name in ("body", "html", "[document]"):
            return None
        if node.get("id") in _CLIMB_STOP_IDS:
            return None
        if find_heading_links(node):
            return node
        node = node.parent
    return None


def _unit_label(unit: Tag, container: Tag | None) -> str | None:
    for scope in (unit, container):
        if scope is None:
            continue
        labels = find_label_elements(scope)
        if labels:
            return clean_text(labels[0].get_text(" ", strip=True))
        aria = scope.get("aria-label")
        if aria and aria.casefold() in LABEL_TEXTS:
            return aria
    return None


# --------------------------------------------------------------------------
# CSS path, so the screenshot step can crop the same element in the browser
# --------------------------------------------------------------------------
def css_path(element: Tag, id_counts: dict[str, int]) -> str:
    parts: list[str] = []
    node: Tag | None = element
    while node is not None and isinstance(node, Tag) and node.name not in ("[document]",):
        if node.name == "html":
            parts.append("html")
            break
        node_id = node.get("id")
        if node_id and id_counts.get(node_id) == 1:
            escaped = node_id.replace("\\", "\\\\").replace('"', '\\"')
            parts.append(f'[id="{escaped}"]')
            break
        index = 1
        for sibling in node.previous_siblings:
            if isinstance(sibling, Tag) and sibling.name == node.name:
                index += 1
        parts.append(f"{node.name}:nth-of-type({index})")
        node = node.parent
    return " > ".join(reversed(parts))


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
def detect_ads(soup: BeautifulSoup) -> list[AdBlock]:
    blocks: list[AdBlock] = []
    claimed_units: list[Tag] = []
    claimed_containers: list[Tag] = []

    def add_container(container: Tag, position: str, signal: str) -> None:
        claimed_containers.append(container)
        for unit in find_units(container):
            if _overlaps(unit, claimed_units):
                continue
            signals = [signal]
            if unit.has_attr("data-text-ad"):
                signals.append("data-text-ad")
            label = _unit_label(unit, container)
            if label:
                signals.append(f"label:{label}")
            blocks.append(AdBlock(unit, position, label=label, signals=signals))
            claimed_units.append(unit)

    for cid in TOP_CONTAINER_IDS:
        container = soup.find(id=cid)
        if isinstance(container, Tag):
            add_container(container, POSITION_TOP, f"container:#{cid}")
    for cid in BOTTOM_CONTAINER_IDS:
        container = soup.find(id=cid)
        if isinstance(container, Tag) and not _overlaps(container, claimed_containers):
            add_container(container, POSITION_BOTTOM, f"container:#{cid}")

    # Labelled ad regions elsewhere on the page.
    for region in soup.select(LABELLED_REGION_SELECTOR):
        if _overlaps(region, claimed_containers):
            continue
        add_container(region, POSITION_MIDDLE, f"region:{region.get('aria-label')}")

    # Individually marked ads outside the containers.
    for unit in soup.find_all(attrs={"data-text-ad": True}):
        if _overlaps(unit, claimed_units) or _overlaps(unit, claimed_containers):
            continue
        label = _unit_label(unit, None)
        signals = ["data-text-ad"] + ([f"label:{label}"] if label else [])
        blocks.append(AdBlock(unit, POSITION_MIDDLE, label=label, signals=signals))
        claimed_units.append(unit)

    # Exact "Sponsored"/"Ad" labels anywhere else.
    for label_el in find_label_elements(soup):
        if _overlaps(label_el, claimed_units) or _overlaps(label_el, claimed_containers):
            continue
        # A heading whose text is "Ad" is a page title, not a sponsored label.
        if _is_heading(label_el) or label_el.find_parent(_is_heading) is not None:
            continue
        group = _group_for_label(label_el)
        if group is None or _overlaps(group, claimed_units):
            continue
        units = find_units(group)
        if not units or len(units) > MAX_ADS_PER_LABELLED_GROUP:
            continue
        label = clean_text(label_el.get_text(" ", strip=True))
        for unit in units:
            if _overlaps(unit, claimed_units):
                continue
            blocks.append(AdBlock(unit, POSITION_MIDDLE, label=label, signals=[f"label:{label}"]))
            claimed_units.append(unit)

    # Page order, ranks and CSS paths.
    order = {id(el): i for i, el in enumerate(soup.find_all(True))}
    id_counts: dict[str, int] = {}
    for el in soup.find_all(id=True):
        id_counts[el["id"]] = id_counts.get(el["id"], 0) + 1

    blocks.sort(key=lambda b: order.get(id(b.element), 0))
    per_position: dict[str, int] = {}
    for page_rank, block in enumerate(blocks, start=1):
        per_position[block.position] = per_position.get(block.position, 0) + 1
        block.position_rank = per_position[block.position]
        block.page_rank = page_rank
        block.css_path = css_path(block.element, id_counts)
    return blocks
