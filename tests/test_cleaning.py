"""Unit tests for scraper/cleaning.py.

`pytest.mark.parametrize` runs the same test once per (input, expected) row,
so adding a new tricky case is a one-line change. When you find a weird value
in real data, add it here first, watch the test fail, then fix the function.
"""

from datetime import date, datetime, timezone

import pytest

from scraper.cleaning import (
    derive_price_flag,
    none_if_na,
    normalize_registered_city,
    parse_engine_cc,
    parse_inspection_score,
    parse_listing_date,
    parse_mileage_km,
    parse_price_pkr,
    strip_contact_info,
)


@pytest.mark.parametrize("text, expected", [
    ("PKR 45.5 lacs", 4_550_000),
    ("45.5 lacs", 4_550_000),
    ("PKR 37.5 lacs", 3_750_000),
    ("PKR 11 lacs", 1_100_000),
    ("22.25 Lacs", 2_225_000),
    ("15 lakh", 1_500_000),
    ("1.2 crore", 12_000_000),
    ("PKR 1.25 Crore", 12_500_000),
    ("1 crore 20 lacs", 12_000_000),
    ("PKR 4,550,000", 4_550_000),
    ("Rs. 4550000", 4_550_000),
    ("4550000", 4_550_000),
    ("PKR 950 thousand", 950_000),
    ("Call for price", None),
    ("", None),
    (None, None),
    ("PKR", None),
])
def test_parse_price_pkr(text, expected):
    assert parse_price_pkr(text) == expected


def test_price_decimal_precision():
    # With floats, 0.29 * 100000 = 28999.999999999996. Decimal avoids that.
    assert parse_price_pkr("0.29 lacs") == 29_000


@pytest.mark.parametrize("raw, kept, from_text, expected", [
    ("PKR 37.5 lacs", 3_750_000, 3_750_000, None),
    ("Call for price", None, None, "call_for_price"),
    (None, None, None, "missing"),
    ("PKR 37.5 lacs", 3_750_000, 4_000_000, "text_json_mismatch"),
    ("PKR 1 lacs", 100_000, 100_000, "suspicious"),
    ("PKR 50 crore", 500_000_000, 500_000_000, "suspicious"),
])
def test_derive_price_flag(raw, kept, from_text, expected):
    assert derive_price_flag(raw, kept, from_text) == expected


@pytest.mark.parametrize("text, expected", [
    ("130,000 km", 130_000),
    ("130000 KM", 130_000),
    ("1,30,000 km", 130_000),      # South-Asian digit grouping
    ("1.3 lac km", 130_000),
    ("50k km", 50_000),
    ("1 km", 1),
    ("10,000 miles", 16_093),
    ("", None),
    (None, None),
    ("N/A", None),
])
def test_parse_mileage_km(text, expected):
    assert parse_mileage_km(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("1600 cc", 1600),
    ("1600cc", 1600),
    ("796 cc", 796),
    ("1,300 cc", 1300),
    ("1.6L", 1600),
    ("1.8 litre", 1800),
    ("1.5", 1500),
    ("Petrol . 1600 cc . Automatic", 1600),
    ("N/A", None),
    ("", None),
    (None, None),
])
def test_parse_engine_cc(text, expected):
    assert parse_engine_cc(text) == expected


# Scraped at 2026-11-08 10:00 UTC = 15:00 in Pakistan (UTC+5).
SCRAPED = datetime(2026, 11, 8, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("text, expected", [
    ("Updated 5 minutes ago", date(2026, 11, 8)),
    ("Updated less than a minute ago", date(2026, 11, 8)),
    ("Updated about 3 hours ago", date(2026, 11, 8)),
    ("2 days ago", date(2026, 11, 6)),
    ("Updated a day ago", date(2026, 11, 7)),
    ("1 week ago", date(2026, 11, 1)),
    ("about 1 month ago", date(2026, 10, 9)),
    ("over 1 year ago", date(2025, 11, 8)),
    ("almost 2 years ago", date(2024, 11, 8)),   # 730 days back
    ("yesterday", date(2026, 11, 7)),
    ("today", date(2026, 11, 8)),
    ("Nov 08, 2026", date(2026, 11, 8)),
    ("Aug 24, 2004", date(2004, 8, 24)),
    ("Updated Mar 3", date(2026, 3, 3)),
    ("Updated Dec 25", date(2025, 12, 25)),      # no year + would be future -> last year
    ("Last Updated: Nov 05, 2026", date(2026, 11, 5)),
    ("gibberish", None),
    ("", None),
    (None, None),
])
def test_parse_listing_date(text, expected):
    assert parse_listing_date(text, SCRAPED) == expected


def test_relative_date_uses_pakistan_time():
    # 21:00 UTC on Nov 7 is already 02:00 on Nov 8 in Pakistan.
    late = datetime(2026, 11, 7, 21, 0, tzinfo=timezone.utc)
    assert parse_listing_date("5 minutes ago", late) == date(2026, 11, 8)


def test_naive_datetime_treated_as_utc():
    assert parse_listing_date("today", datetime(2026, 11, 8, 10, 0)) == date(2026, 11, 8)


@pytest.mark.parametrize("text, expected", [
    ("Call 0300-1234567 now", "Call [phone removed] now"),
    ("call 03001234567", "call [phone removed]"),
    ("0300 123 4567 only", "[phone removed] only"),
    ("+92 300 1234567", "[phone removed]"),
    ("whatsapp +923001234567.", "whatsapp [phone removed]."),
    ("0092-300-1234567", "[phone removed]"),
    ("office 042-35761234", "office [phone removed]"),
    ("mail me at seller.name+cars@gmail.com", "mail me at [email removed]"),
    # Things that must NOT be removed:
    ("130,000 km driven, model 2018", "130,000 km driven, model 2018"),
    ("price 3750000 final", "price 3750000 final"),
    (None, None),
])
def test_strip_contact_info(text, expected):
    assert strip_contact_info(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("Un-Registered", "unregistered"),
    ("Unregistered", "unregistered"),
    ("Karachi", "Karachi"),
    ("  Punjab ", "Punjab"),
    ("N/A", None),
    (None, None),
])
def test_normalize_registered_city(text, expected):
    assert normalize_registered_city(text) == expected


def test_inspection_score_and_na():
    assert parse_inspection_score("7.8/10") == 7.8
    assert parse_inspection_score("Overall Rating 9 / 10") == 9.0
    assert parse_inspection_score(None) is None
    assert none_if_na("N/A") is None
    assert none_if_na(" Sedan ") == "Sedan"
