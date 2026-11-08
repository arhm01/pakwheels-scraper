"""Parse a PakWheels *search results* page.

Used in two places:
- by the fetcher, to discover which listing URLs to download next;
- by the parse stage, to recover per-listing context that only exists on the
  search page (which seller filter found it, the relative "Updated X ago").

Each result is an <li class="classified-listing" data-listing-id="..."> card.
See docs/recon_report.md for the markup we rely on.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scraper.cleaning import clean_whitespace

BASE_URL = "https://www.pakwheels.com"


@dataclass
class SearchCard:
    listing_id: str
    url: str
    title: str | None
    price_raw: str | None
    city: str | None
    year_raw: str | None
    mileage_raw: str | None
    fuel_raw: str | None
    engine_raw: str | None
    transmission_raw: str | None
    updated_raw: str | None       # e.g. "Updated 5 minutes ago"
    is_featured: bool
    is_managed: bool
    image_count: int | None


@dataclass
class SearchPage:
    cards: list[SearchCard] = field(default_factory=list)
    # {"private": 8550, "dealer": 808}. Only present on UNFILTERED pages: once
    # you filter by seller type the sidebar stops showing the other count.
    seller_counts: dict[str, int | None] = field(default_factory=dict)
    next_page_url: str | None = None


def listing_id_from_url(url: str) -> str | None:
    """'/used-cars/toyota-corolla-2018-for-sale-in-karachi-12219231' -> '12219231'."""
    m = re.search(r"-(\d+)/?(?:[?#].*)?$", url)
    return m.group(1) if m else None


def _sidebar_count(soup: BeautifulSoup, filter_segment: str) -> int | None:
    """Read e.g. 'Individuals 8,550' from the filter sidebar link for seller_1."""
    link = soup.select_one(f'a[href$="/{filter_segment}/"]')
    if not link:
        return None
    count = link.select_one("span.count")
    if not count:
        return None
    digits = re.sub(r"\D", "", count.get_text())
    return int(digits) if digits else None


def _classify_spec(value: str, card: dict) -> None:
    """The little spec list under a card ("2018 / 130,000 km / Petrol / 1600 cc /
    Automatic") has no labels, and an item can be missing. So instead of trusting
    positions, we recognise each value by its shape."""
    v = value.strip()
    if re.fullmatch(r"(19|20)\d{2}", v):
        card["year_raw"] = v
    elif re.search(r"\bkm\b", v, re.I):
        card["mileage_raw"] = v
    elif re.search(r"\bcc\b", v, re.I):
        card["engine_raw"] = v
    elif v.lower() in {"automatic", "manual"}:
        card["transmission_raw"] = v
    else:
        card["fuel_raw"] = v                 # Petrol / Diesel / Hybrid / CNG / ...


def parse_search_page(html: str | bytes, base_url: str = BASE_URL) -> SearchPage:
    soup = BeautifulSoup(html, "lxml")
    page = SearchPage()

    for li in soup.select("li.classified-listing[data-listing-id]"):
        link = li.select_one("a.car-name")
        if link is None or not link.get("href"):
            continue  # not a real ad card
        classes = li.get("class", [])

        card = dict.fromkeys(["year_raw", "mileage_raw", "fuel_raw", "engine_raw", "transmission_raw"])
        for spec in li.select("ul.search-vehicle-info-2 li"):
            _classify_spec(spec.get_text(" ", strip=True), card)

        # The image gallery is stored as JSON in an HTML attribute.
        # BeautifulSoup already decodes the &quot; entities for us.
        image_count = None
        gallery = li.select_one("[data-galleryinfo]")
        if gallery:
            try:
                image_count = len(json.loads(gallery["data-galleryinfo"]))
            except (ValueError, TypeError):
                image_count = None

        price = li.select_one(".price-details")
        city = li.select_one("ul.search-vehicle-info li")
        dated = li.select_one(".dated")

        page.cards.append(SearchCard(
            listing_id=li["data-listing-id"],
            # Absolute URL, without any ?query, so the same ad always has the same key.
            url=urljoin(base_url, link["href"]).split("?")[0],
            title=clean_whitespace(link.get("title")),
            price_raw=clean_whitespace(price.get_text(" ")) if price else None,
            city=clean_whitespace(city.get_text()) if city else None,
            updated_raw=clean_whitespace(dated.get_text(" ")) if dated else None,
            is_featured="featured-listing" in classes,
            is_managed="managed-pw" in classes,
            image_count=image_count,
            **card,
        ))

    counts = {"private": _sidebar_count(soup, "seller_1"), "dealer": _sidebar_count(soup, "seller_2")}
    if any(v is not None for v in counts.values()):
        page.seller_counts = counts

    nxt = soup.select_one("li.next_page a[rel=next]")
    if nxt and nxt.get("href"):
        page.next_page_url = urljoin(base_url, nxt["href"])

    return page
