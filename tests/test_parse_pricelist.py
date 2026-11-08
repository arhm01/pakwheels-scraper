"""New-car pricelist parsing, against real saved pages (no network)."""

from datetime import date

import pytest

from scraper.parse_pricelist import parse_pricelist_page, parse_updated_date


@pytest.mark.parametrize("text, expected", [
    ("Last Updated: 15-10-2026", date(2026, 10, 15)),   # day first
    ("Last Updated: 4-9-2026", date(2026, 9, 4)),
    ("Last Updated: 31-02-2026", None),                 # impossible date -> not guessed
    (None, None),
    ("", None),
])
def test_parse_updated_date(text, expected):
    assert parse_updated_date(text) == expected


def test_toyota_pricelist(fixture_html):
    rows = parse_pricelist_page(fixture_html("pricelist_toyota"))
    assert len(rows) == 35                              # 9 models on the page
    models = {r["model_slug"] for r in rows}
    assert {"corolla", "yaris", "land-cruiser", "hiace"} <= models

    corolla = next(r for r in rows if r["version_slug"] == "altis-x-manual-1-6")
    assert corolla["model_name"] == "Toyota Corolla"
    assert corolla["variant"] == "Altis X Manual 1.6"   # "Toyota Corolla " prefix removed
    assert corolla["price_raw"] == "PKR 6,099,000" and corolla["price_pkr"] == 6_099_000
    assert corolla["price_updated_date"] == date(2026, 10, 15)
    assert corolla["pricelist_year"] == 2026
    assert corolla["url"].endswith("/new-cars/toyota/corolla/altis-x-manual-1-6/")


def test_variant_without_update_date_is_kept_with_null_date(fixture_html):
    rows = parse_pricelist_page(fixture_html("pricelist_toyota"))
    yaris = next(r for r in rows if r["version_slug"] == "gli-mt-1-3")
    assert yaris["price_pkr"] == 4_649_000
    assert yaris["price_updated_raw"] is None and yaris["price_updated_date"] is None


def test_multi_word_make(fixture_html):
    rows = parse_pricelist_page(fixture_html("pricelist_mercedes-benz"))
    c = next(r for r in rows if r["model_slug"] == "c-class")
    # Same naming as the used listings' make + model ("Mercedes Benz" + "C Class").
    assert c["model_name"] == "Mercedes Benz C Class"
    assert c["variant"] == "C250 CDI 4MATIC"
    assert c["price_updated_date"] is None              # the stale-looking price has no date
