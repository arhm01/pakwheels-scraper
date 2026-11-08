"""Parse a PakWheels *new-car pricelist* page: /new-cars/pricelist/<make>.

Why this exists: to measure depreciation you need a reference price, and
the best one available is today's ex-factory price for each variant that is
still sold new. One page per brand lists every current model and variant:

    <h2>Toyota Corolla 2026 Prices</h2>
    <table class="orp-event-pricelist">
      <td class="version-name"><a href="/new-cars/toyota/corolla/altis-x-manual-1-6/">Toyota Corolla Altis X Manual 1.6</a></td>
      <td class="version-price">PKR 6,099,000 ... <div class="price-updated-at">Last Updated: 15-10-2026</div></td>

Models that are no longer sold are not in these tables, so "on the
pricelist" = "can be bought new today" (the definition used to pick the 30
models, see docs/model_selection.md).
"""

from __future__ import annotations

import re
from datetime import date, datetime

from bs4 import BeautifulSoup

from scraper.cleaning import clean_whitespace, parse_price_pkr

_HEADING = re.compile(r"^(?P<name>.+?)\s+(?P<year>(?:19|20)\d\d)\s+Prices$", re.I)
_HREF = re.compile(r"^/new-cars/(?P<make>[^/]+)/(?P<model>[^/]+)/(?P<version>[^/]+)/?")
_PRICE = re.compile(r"PKR\s*[\d,]+", re.I)


def parse_updated_date(text: str | None) -> date | None:
    """'Last Updated: 15-10-2026' -> date(2026, 10, 15). Day comes first."""
    m = re.search(r"(\d{1,2})-(\d{1,2})-(\d{4})", text or "")
    if not m:
        return None
    try:
        return datetime(int(m[3]), int(m[2]), int(m[1])).date()
    except ValueError:  # e.g. 31-02-2026: don't guess
        return None


def parse_pricelist_page(html: str | bytes) -> list[dict]:
    """One dict per variant on the page. Missing pieces are None, never guessed."""
    soup = BeautifulSoup(html, "lxml")
    rows: list[dict] = []
    for table in soup.select("table.orp-event-pricelist"):
        heading_el = table.find_previous("h2")
        heading = clean_whitespace(heading_el.get_text(" ")) if heading_el else None
        hm = _HEADING.match(heading or "")
        model_name = hm["name"] if hm else None          # "Toyota Corolla", "Mercedes Benz C Class"

        for name_td in table.select("td.version-name"):
            link = name_td.find("a")
            href = _HREF.match(link.get("href", "")) if link else None
            if not href:
                continue
            version_name = clean_whitespace(link.get_text(" "))
            # Variant = version name without the "Make Model " prefix, so it
            # looks like the `variant` column of the used listings.
            variant = version_name
            if model_name and version_name and version_name.lower().startswith(model_name.lower() + " "):
                variant = version_name[len(model_name) + 1:]

            price_td = name_td.find_next_sibling("td", class_="version-price")
            pm = _PRICE.search(price_td.get_text(" ")) if price_td else None
            price_raw = clean_whitespace(pm.group(0)) if pm else None
            updated_el = price_td.select_one(".price-updated-at") if price_td else None
            updated_raw = clean_whitespace(updated_el.get_text(" ")) if updated_el else None

            rows.append({
                "make_slug": href["make"],
                "model_slug": href["model"],
                "version_slug": href["version"],
                "model_name": model_name,
                "pricelist_year": int(hm["year"]) if hm else None,
                "version_name": version_name,
                "variant": variant,
                "price_raw": price_raw,
                "price_pkr": parse_price_pkr(price_raw),
                "price_updated_raw": updated_raw,
                "price_updated_date": parse_updated_date(updated_raw),
                "url": "https://www.pakwheels.com" + link["href"],
            })
    return rows
