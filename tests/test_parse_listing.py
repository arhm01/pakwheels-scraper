import json

import pytest
from bs4 import BeautifulSoup

from scraper.parse_listing import find_product_jsonld, parse_listing_page


def test_individual_ad_core_fields(fixture_html):
    r = parse_listing_page(fixture_html("ad_individual_corolla_12219231"), "12219231")
    assert r["jsonld_found"] is True
    assert (r["make"], r["model"], r["variant"]) == ("Toyota", "Corolla", "Altis Automatic 1.6")
    assert r["model_year"] == 2018
    assert r["mileage_km"] == 130_000
    assert r["engine_capacity_cc"] == 1600
    assert (r["fuel_type"], r["transmission"], r["body_type"], r["color"]) == ("Petrol", "Automatic", "Sedan", "Silver")
    assert r["assembly"] == "Local"
    assert r["registered_city"] == "Karachi"
    assert r["city"] == "Karachi"
    assert r["area"] is None and r["province"] == "Sindh"
    assert r["price_raw"] == "PKR 37.5 lacs"
    assert r["price_json"] == r["price_from_text"] == 3_750_000
    assert r["last_updated_raw"] == "Nov 08, 2026"
    assert r["image_count"] == 14
    assert r["is_featured_detail"] is True
    assert r["is_managed"] is False
    assert r["has_inspection_report"] is False
    assert r["is_active"] is True
    assert r["description_text"].startswith("Altis 2018\nAutomatic")
    # The "Mention PakWheels.com when calling" tip is not part of the seller's text.
    assert "Mention PakWheels" not in r["description_text"]
    assert "Alloy Wheels" in json.loads(r["features"])


def test_picks_jsonld_of_this_ad_not_similar_ads(fixture_html):
    """The page holds several Product blocks; only one belongs to this ad."""
    soup = BeautifulSoup(fixture_html("ad_individual_corolla_12219231"), "lxml")
    block = find_product_jsonld(soup, "12219231")
    assert block["offers"]["url"].endswith("-12219231")
    assert block["offers"]["price"] == 3_750_000
    # A similar ad on the same page has a different id and must not be chosen.
    assert find_product_jsonld(soup, "99999999") is None


def test_listing_id_inferred_when_not_given(fixture_html):
    r = parse_listing_page(fixture_html("ad_mehran_12226667"))
    assert r["listing_id"] == "12226667"


def test_area_from_location_line(fixture_html):
    r = parse_listing_page(fixture_html("ad_dealer_corolla_12095027"), "12095027")
    assert (r["area"], r["city"], r["province"]) == ("E-11", "Islamabad", "Islamabad")
    m = parse_listing_page(fixture_html("ad_mehran_12226667"), "12226667")
    assert (m["area"], m["city"]) == ("Cantt", "Lahore")
    assert m["engine_capacity_cc"] == 796


def test_inspected_and_managed(fixture_html):
    r = parse_listing_page(fixture_html("ad_inspected_civic_11841660"), "11841660")
    assert r["has_inspection_report"] is True
    assert r["inspection_score"] == 7.8
    assert r["is_managed"] is True
    m = parse_listing_page(fixture_html("ad_managed_corolla_12147205"), "12147205")
    assert m["is_managed"] is True


@pytest.mark.parametrize("name", ["ad_dealer_corolla_12095027", "ad_mehran_12226667", "ad_nonfeatured_corolla_12228659"])
def test_inspection_sales_pitch_is_not_a_report(fixture_html, name):
    r = parse_listing_page(fixture_html(name))
    assert r["has_inspection_report"] is False
    assert r["inspection_score"] is None


def test_imported_and_province_registration(fixture_html):
    r = parse_listing_page(fixture_html("ad_imported_sportage_12204748"), "12204748")
    assert r["assembly"] == "Imported"
    assert r["registered_city"] == "Punjab"      # a province, kept as shown
    assert r["body_type"] == "Crossover"


def test_non_featured_ad(fixture_html):
    r = parse_listing_page(fixture_html("ad_nonfeatured_corolla_12228659"), "12228659")
    assert r["is_featured_detail"] is False
    assert r["fuel_type"] == "Diesel"


def test_expired_ad(fixture_html):
    r = parse_listing_page(fixture_html("ad_expired_sunny_1000"), "1000")
    assert r["is_active"] is False
    assert r["registered_city"] == "unregistered"
    assert r["body_type"] is None                 # shown as "N/A"
    assert r["variant"] is None                   # empty attribute -> missing
    assert r["price_json"] == 260_000


def test_call_for_price_ad_falls_back_to_html(fixture_html):
    """"Call for price" ads have no Product JSON-LD; core fields come from the HTML."""
    r = parse_listing_page(fixture_html("ad_callforprice_corolla_12217916"), "12217916")
    assert r["jsonld_found"] is False
    assert (r["make"], r["model"], r["variant"]) == ("Toyota", "Corolla", "Altis Automatic 1.6")
    assert r["model_year"] == 2017 and r["mileage_km"] == 80_000
    assert (r["fuel_type"], r["transmission"], r["condition"]) == ("Petrol", "Automatic", "used")
    assert r["engine_capacity_cc"] == 1600
    assert r["price_raw"] == "Call for price" and r["price_from_text"] is None
    assert r["is_active"] is True


def test_expired_ad_redirect_stub_is_inactive(fixture_html):
    """An ad that expired mid-run redirects to a stub saying 'no longer active'."""
    r = parse_listing_page(fixture_html("ad_expired_redirect_sorento_12111135"), "12111135")
    assert r["is_active"] is False
    assert r["make"] is None and r["price_from_text"] is None     # nothing guessed
