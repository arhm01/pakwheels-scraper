"""Parse a PakWheels *listing detail* page into a flat dict.

Source priority for each field (decided in Phase 0 recon):
  1. JSON-LD (schema.org/Product) - structured, typed, least likely to change
  2. data-* attributes            - e.g. variant, "managed by PakWheels" flag
  3. visible HTML                 - spec table, features, location line

Fallback (found in the Phase 2 run): "Call for price" ads have NO Product
JSON-LD at all (PakWheels emits an empty {} where it would be). For those,
make/model come from data-item-category2/3 and year/mileage/fuel/transmission
from the spec strip under the title. `jsonld_found` still records honestly
whether the structured block existed.

This module only *extracts and lightly cleans*. Things that need run-level
context (scraped_at, seller type from the search page, quality thresholds)
are combined later in scraper/pipeline.py.
"""

from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup, Tag

from scraper.cleaning import (
    clean_whitespace,
    none_if_na,
    normalize_registered_city,
    parse_engine_cc,
    parse_inspection_score,
    parse_mileage_km,
    parse_price_pkr,
    strip_contact_info,
)
from scraper.parse_search import listing_id_from_url

# Used to split "Lahore Punjab" into city + province in the location line.
PROVINCES = [
    "Islamabad", "Punjab", "Sindh", "KPK", "Khyber Pakhtunkhwa", "Balochistan",
    "Azad Kashmir", "Gilgit-Baltistan", "Gilgit Baltistan",
    "Federally Administered Tribal Areas",
]


def _iter_jsonld(soup: BeautifulSoup):
    """Yield every JSON object found in <script type="application/ld+json"> tags.
    A broken block is skipped rather than crashing the whole page."""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            # strict=False tolerates raw newlines inside strings (seller text).
            data = json.loads(script.string or "", strict=False)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                yield item


def _is_product(item: dict) -> bool:
    t = item.get("@type")
    return t == "Product" or (isinstance(t, list) and "Product" in t)


def find_product_jsonld(soup: BeautifulSoup, listing_id: str | None) -> dict | None:
    """Return the Product JSON-LD block for THIS listing.

    Gotcha from recon: the page also holds Product blocks for ~5 "similar ads".
    The right one is the block whose offers.url ends with our listing id.
    """
    products = [i for i in _iter_jsonld(soup) if _is_product(i)]
    if listing_id is None:
        return products[0] if products else None
    for p in products:
        offer_url = (p.get("offers") or {}).get("url", "")
        if listing_id_from_url(offer_url) == listing_id:
            return p
    return None  # no block matches -> better no data than another car's data


def _spec_table(soup: BeautifulSoup) -> dict[str, str]:
    """The 'Car Details' table is a flat list: label, value, label, value...
    <li class="ad-data">Color</li><li>Silver</li> ...
    Returns {'registered in': 'Karachi', 'color': 'Silver', ...}."""
    specs: dict[str, str] = {}
    table = soup.select_one("ul#scroll_car_detail")
    if not table:
        return specs
    for label in table.select("li.ad-data"):
        value = label.find_next_sibling("li")
        if value is not None:
            key = label.get_text(strip=True).rstrip(":").strip().lower()
            specs[key] = clean_whitespace(value.get_text(" ")) or ""
    return specs


def _split_location(text: str | None) -> tuple[str | None, str | None]:
    """'Cantt, Lahore Punjab' -> ('Cantt', 'Punjab') ; 'Karachi Sindh' -> (None, 'Sindh').
    The city itself we take from a cleaner data-city attribute instead."""
    if not text:
        return None, None
    area = None
    if "," in text:
        area, text = text.rsplit(",", 1)
        area = clean_whitespace(area)
    province = next((p for p in PROVINCES if text.strip().endswith(p)), None)
    return area, province


def _attr(soup: BeautifulSoup, attr: str) -> str | None:
    el = soup.find(attrs={attr: True})
    return clean_whitespace(el[attr]) if el else None


def _spec_strip(soup: BeautifulSoup) -> dict[str, str]:
    """The 4-cell strip under the title: "2017 | 80,000 km | Petrol | Automatic".

    Cells are classified by their SHAPE, not position, so a missing cell
    can't shift every value into the wrong field.
    """
    out: dict[str, str] = {}
    for td in soup.select("table.table-engine-detail td"):
        text = clean_whitespace(td.get_text(" "))
        if not text:
            continue
        if re.fullmatch(r"(19|20)\d\d", text):
            out["year"] = text
        elif text.lower().endswith("km"):
            out["mileage"] = text
        elif text.lower() in {"automatic", "manual"}:
            out["transmission"] = text
        else:
            out.setdefault("fuel", text)
    return out


def _description(soup: BeautifulSoup) -> str | None:
    """Seller's Comments: the <div> right after <h2 id="scroll_seller_comments">."""
    heading = soup.select_one("#scroll_seller_comments")
    block = heading.find_next_sibling("div") if heading else None
    if not isinstance(block, Tag):
        return None
    for tip in block.select("label.detail-tip"):   # "Mention PakWheels.com when calling..."
        tip.decompose()
    for br in block.find_all("br"):
        br.replace_with("\n")
    lines = [clean_whitespace(line) for line in block.get_text().split("\n")]
    text = "\n".join(line for line in lines if line)
    return text or None


def _image_count(soup: BeautifulSoup) -> int | None:
    """Count unique picture ids inside the main slideshow only (the similar-ads
    section has its own pictures). None if the page has no slideshow at all,
    e.g. expired ads, because 'unknown' is not the same as 'zero photos'."""
    slideshow = soup.select_one(".js-used-slide-show")
    if slideshow is None:
        return None
    ids = set(re.findall(r"ad_pictures/\d+/[^\"'\s]*?(\d{6,})\.(?:webp|jpe?g|png)", str(slideshow)))
    return len(ids)


def parse_listing_page(html: str | bytes, listing_id: str | None = None) -> dict:
    soup = BeautifulSoup(html, "lxml")
    specs = _spec_table(soup)
    strip = _spec_strip(soup)

    # Work out the listing id if the caller didn't give one.
    if listing_id is None:
        listing_id = specs.get("ad ref #") or None
    if listing_id is None:
        og = soup.find("meta", property="og:url")
        listing_id = listing_id_from_url(og["content"]) if og else None

    ld = find_product_jsonld(soup, listing_id) or {}
    offer = ld.get("offers") or {}
    engine_ld = (ld.get("vehicleEngine") or {}).get("engineDisplacement")
    brand = ld.get("brand")
    brand = brand.get("name") if isinstance(brand, dict) else brand

    title_el = soup.select_one("#scroll_car_info h1") or soup.h1
    price_el = soup.select_one(".price-box strong")
    location_el = soup.select_one("p.detail-sub-heading a")
    area, province = _split_location(location_el.get_text(" ", strip=True) if location_el else None)

    # Features grouped as Exterior / Interior / ...; we keep a flat sorted list.
    features = sorted({
        clean_whitespace(li.get_text(" ")) for li in soup.select("ul.car-feature-list li")
    } - {None})

    # Gotcha: the id #scroll_carsure_report is ALSO used by a "Schedule an
    # inspection" sales pitch on uninspected ads. Only the summary widget class
    # means a real report exists.
    inspection = soup.select_one(".inspection-summary-widget")
    score_el = inspection.select_one(".carsure-detail-header .right") if inspection else None

    managed_attr = _attr(soup, "data-managed-by-pakwheels")
    # Two ways an expired ad shows up: the old ad URL with a banner, or a
    # redirect to a stub page whose #error_div says "no longer active"
    # (seen when an ad expired between discovery and download).
    error_div = soup.select_one("#error_div")
    closed = (soup.select_one(".closed-ad-banner") is not None
              or (error_div is not None and "no longer active" in error_div.get_text().lower()))
    sold_out = "soldout" in str(offer.get("availability", "")).lower()

    mileage_raw = ld.get("mileageFromOdometer") or strip.get("mileage")
    year_raw = str(ld.get("modelDate") or strip.get("year") or "")
    category = _attr(soup, "data-item-category")       # "used_car" on every used ad
    engine_raw = specs.get("engine capacity") or engine_ld
    price_raw = clean_whitespace(price_el.get_text(" ")) if price_el else None
    json_price = offer.get("price")

    description = _description(soup) or clean_whitespace(ld.get("description"))

    return {
        "listing_id": listing_id,
        "url": offer.get("url") or (soup.find("meta", property="og:url") or {}).get("content"),
        "jsonld_found": bool(ld),
        "title": clean_whitespace(title_el.get_text(" ")) if title_el else None,
        "make": clean_whitespace(brand) or _attr(soup, "data-item-category2"),
        "model": clean_whitespace(ld.get("model")) or _attr(soup, "data-item-category3"),
        "variant": _attr(soup, "data-item-category4"),
        "model_year": int(year_raw) if year_raw.isdigit() else None,
        "mileage_raw": mileage_raw,
        "mileage_km": parse_mileage_km(mileage_raw),
        "engine_raw": engine_raw,
        "engine_capacity_cc": parse_engine_cc(engine_raw),
        "fuel_type": none_if_na(ld.get("fuelType") or strip.get("fuel")),
        "transmission": none_if_na(ld.get("vehicleTransmission") or strip.get("transmission")),
        "body_type": none_if_na(ld.get("bodyType") or specs.get("body type")),
        "color": none_if_na(ld.get("color") or specs.get("color")),
        "assembly": none_if_na(specs.get("assembly")),
        "registered_city": normalize_registered_city(specs.get("registered in")),
        "condition": none_if_na(ld.get("itemCondition")) or ("used" if category == "used_car" else None),
        "features": json.dumps(features, ensure_ascii=False) if features else None,
        "feature_count": len(features),
        "city": _attr(soup, "data-city"),
        "area": area,
        "province": province,
        "last_updated_raw": specs.get("last updated"),
        "price_raw": price_raw,
        "price_json": int(json_price) if isinstance(json_price, (int, float)) else parse_price_pkr(str(json_price or "")),
        "price_from_text": parse_price_pkr(price_raw),
        "is_featured_detail": soup.select_one("#myCarousel .featured-ribbon") is not None,
        "is_managed": (managed_attr == "true") if managed_attr is not None else None,
        "has_inspection_report": inspection is not None,
        "inspection_score": parse_inspection_score(score_el.get_text(" ")) if score_el else None,
        "image_count": _image_count(soup),
        "description_text": strip_contact_info(description),
        "is_active": not (closed or sold_out),
    }
