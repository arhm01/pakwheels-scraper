"""Pure cleaning functions: messy text in -> clean typed value out.

Design rules for every function in this file:
1. **Pure**: no network, no files, no global state. Same input -> same output.
   That is what makes them trivial to unit-test (see tests/test_cleaning.py).
2. **Never guess.** If the text can't be parsed confidently, return ``None``.
   A missing value is honest; a made-up value silently corrupts your analysis.
3. **Accept None/empty input** and return None, so callers don't need
   ``if x is not None`` everywhere.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

# PakWheels shows times in Pakistan time. "Updated 3 hours ago" at 01:00 PKT
# is a different calendar day than at 01:00 UTC, so we do date maths in PKT.
PKT = ZoneInfo("Asia/Karachi")

# South-Asian number words. 1 lac (lakh) = 100,000 ; 1 crore = 10,000,000.
_MULTIPLIERS = {
    "lac": 100_000, "lacs": 100_000, "lakh": 100_000, "lakhs": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000,
    "thousand": 1_000, "k": 1_000,
    "million": 1_000_000, "mn": 1_000_000,
}


def clean_whitespace(text: str | None) -> str | None:
    """Collapse runs of spaces/newlines/tabs into one space and trim.
    Returns None for empty results so "" and None mean the same thing."""
    if text is None:
        return None
    out = re.sub(r"\s+", " ", text).strip()
    return out or None


def _to_int(value: Decimal) -> int:
    # Decimal, not float: float("45.5") * 100000 can come out as 4549999.999...
    # Decimal does exact base-10 arithmetic, then we round half-up to an int.
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# Price
# ---------------------------------------------------------------------------

def parse_price_pkr(text: str | None) -> int | None:
    """Convert a price string to an integer number of rupees.

    >>> parse_price_pkr("PKR 45.5 lacs")
    4550000
    >>> parse_price_pkr("1.2 crore")
    12000000
    >>> parse_price_pkr("PKR 4,550,000")
    4550000
    >>> parse_price_pkr("Call for price") is None
    True
    """
    if not text:
        return None
    t = text.lower().replace(",", "")
    if "call" in t:  # "Call for price", "Call to know price"
        return None
    # Remove currency words. \b...\b so that "rs" inside "crores" is untouched.
    t = re.sub(r"\b(?:pkr|rs|rupees)\b\.?", " ", t)

    # Find every "<number> <optional unit>" pair, e.g. "1 crore 20 lacs".
    pairs = re.findall(r"(\d+(?:\.\d+)?)\s*(lacs?|lakhs?|crores?|cr|thousand|million|mn|k\b)?", t)
    if not pairs:
        return None

    if len(pairs) > 1 and all(unit for _, unit in pairs):
        # Compound price like "1 crore 20 lacs" -> add the parts.
        total = sum(Decimal(n) * _MULTIPLIERS[u] for n, u in pairs)
        return _to_int(total)

    number, unit = pairs[0]
    value = Decimal(number) * (_MULTIPLIERS[unit] if unit else 1)
    return _to_int(value)


def derive_price_flag(
    price_raw: str | None,
    price_pkr: int | None,
    price_from_text: int | None,
    min_price: int = 300_000,
    max_price: int = 150_000_000,
) -> str | None:
    """Label prices that need a human look. Returns None when the price is fine.

    price_pkr        -> the value we keep (from JSON-LD when available)
    price_from_text  -> our own parse of price_raw, used as a cross-check
    """
    if price_raw and "call" in price_raw.lower():
        return "call_for_price"
    if price_pkr is None:
        return "missing"
    # Two independent sources disagree by more than 1% -> something is off.
    if price_from_text is not None and abs(price_from_text - price_pkr) > 0.01 * price_pkr:
        return "text_json_mismatch"
    if price_pkr < min_price or price_pkr > max_price:
        return "suspicious"
    return None


# ---------------------------------------------------------------------------
# Mileage and engine
# ---------------------------------------------------------------------------

_KM_PER_MILE = Decimal("1.609344")


def parse_mileage_km(text: str | None) -> int | None:
    """'130,000 km' -> 130000 ; '1.3 lac km' -> 130000 ; '50k km' -> 50000 ;
    '10,000 miles' -> 16093."""
    if not text:
        return None
    t = text.lower().replace(",", "")
    # `k\b` (k followed by a word boundary) so the "k" of "km" isn't read as
    # "thousand".
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lacs?|lakhs?|thousand|k\b)?\s*(km|kms|kilomet\w*|mi\b|miles?)?", t)
    if not m:
        return None
    value = Decimal(m.group(1)) * (_MULTIPLIERS[m.group(2)] if m.group(2) else 1)
    if m.group(3) and m.group(3).startswith("mi"):
        value *= _KM_PER_MILE
    return _to_int(value)


def parse_engine_cc(text: str | None) -> int | None:
    """'1600 cc' -> 1600 ; '1600cc' -> 1600 ; '1.6L' -> 1600 ; 'N/A' -> None."""
    if not text:
        return None
    t = text.lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(cc|litres?|liters?|ltr|l)?\b", t)
    if not m:
        return None
    number, unit = Decimal(m.group(1)), m.group(2)
    if unit and unit != "cc":
        number *= 1000                      # litres -> cc
    elif unit is None and number < 10:
        number *= 1000                      # a bare "1.6" can only mean litres
    return _to_int(number)


def parse_inspection_score(text: str | None) -> float | None:
    """'7.8/10' -> 7.8 (score out of 10)."""
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*/\s*10\b", text)
    return float(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

# Approximate lengths. "about 1 month ago" is itself an approximation made by
# the website, so the error is already +/- weeks; 30/365 days is fine.
_UNIT_SECONDS = {
    "second": 1, "minute": 60, "hour": 3600, "day": 86400,
    "week": 7 * 86400, "month": 30 * 86400, "year": 365 * 86400,
}


def parse_listing_date(text: str | None, scraped_at: datetime) -> date | None:
    """Turn 'Updated 2 days ago', 'Updated Mar 3', 'Nov 08, 2026' into a date.

    Relative phrases are measured back from ``scraped_at`` (the moment we
    downloaded the page), which is why the fetcher stores that timestamp.

    Precision honestly degrades with age: "5 minutes ago" is exact,
    "about 1 month ago" is +/- two weeks. Keep that in mind in analysis.
    """
    if not text:
        return None
    if scraped_at.tzinfo is None:          # naive timestamps are treated as UTC
        scraped_at = scraped_at.replace(tzinfo=timezone.utc)
    now = scraped_at.astimezone(PKT)

    t = re.sub(r"\s+", " ", text.lower()).strip()
    t = re.sub(r"^(last updated|updated|posted|added)\s*:?\s*", "", t).strip(" .:")

    if t in {"today", "just now"} or "less than a minute" in t:
        return now.date()
    if t == "yesterday":
        return (now - timedelta(days=1)).date()

    # Rails-style phrases: "about 1 hour ago", "over 1 year ago", "a day ago"
    m = re.match(r"(?:about|over|almost|around)?\s*(an?|\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago$", t)
    if m:
        n = 1 if m.group(1) in {"a", "an"} else int(m.group(1))
        return (now - timedelta(seconds=n * _UNIT_SECONDS[m.group(2)])).date()

    # Absolute dates with a year. strptime's %b/%B are case-insensitive.
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass

    # Dates WITHOUT a year ("Mar 3"): assume the scrape year, unless that would
    # put the date in the future, in which case it must be last year.
    for fmt in ("%b %d", "%B %d", "%d %b", "%d %B"):
        try:
            d = datetime.strptime(f"{t} {now.year}", fmt + " %Y").date()
        except ValueError:
            continue
        return d.replace(year=d.year - 1) if d > now.date() else d

    return None


# ---------------------------------------------------------------------------
# Text fields
# ---------------------------------------------------------------------------

# Pakistani mobile numbers in their many spellings:
#   0300-1234567  0300 1234567  03001234567  0300 123 4567
#   +92 300 1234567  +923001234567  0092-300-1234567
_MOBILE = r"(?:(?:\+|00)\s*92[\s.-]*|\b0)3\d{2}[\s.-]*\d{3}[\s.-]*\d{4}\b"
# Landlines like 042-35761234 or 021 34567890
_LANDLINE = r"\b0\d{2,3}[\s-]\d{7,8}\b"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"


def strip_contact_info(text: str | None) -> str | None:
    """Remove phone numbers and e-mail addresses from free text.

    We don't want any personal contact details in our dataset, even though
    sellers sometimes type them into the ad description.
    """
    if not text:
        return text
    text = re.sub(_EMAIL, "[email removed]", text)
    text = re.sub(_MOBILE, "[phone removed]", text)
    text = re.sub(_LANDLINE, "[phone removed]", text)
    return text


def normalize_registered_city(text: str | None) -> str | None:
    """'Un-Registered' -> 'unregistered'; anything else is kept as shown.

    Note: PakWheels sometimes shows a province here ("Punjab") instead of a
    city. We keep it as shown rather than guessing which city it was.
    """
    t = clean_whitespace(text)
    if t is None or t.lower() in {"n/a", "-"}:
        return None
    if re.sub(r"[^a-z]", "", t.lower()) == "unregistered":
        return "unregistered"
    return t


def none_if_na(text: str | None) -> str | None:
    """Treat placeholder values like 'N/A' or '-' as missing."""
    t = clean_whitespace(text)
    return None if t is None or t.lower() in {"n/a", "na", "-", "--", "none"} else t
