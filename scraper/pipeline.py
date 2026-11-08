"""Stage 2: turn saved raw pages into one clean table.

Reads ONLY local files + the state DB, never the network. So when you find a
parsing bug, fix the parser and re-run this stage in seconds.

Output: data/processed/listings.parquet (+ listings.csv), one row per
(source, snapshot_id, listing_id). Rows from every snapshot go in the same
file, so you can compare weeks with a simple groupby on snapshot_id.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections import defaultdict
from datetime import datetime

import pandas as pd

from scraper.cleaning import derive_price_flag, parse_listing_date
from scraper.config import Config
from scraper.parse_listing import parse_listing_page
from scraper.parse_search import listing_id_from_url, parse_search_page
from scraper.quality import add_quality_flags
from scraper.state import StateDB

log = logging.getLogger("scraper.parse")

# Final column order. Grouped the same way as the project brief.
COLUMNS = [
    # identity & metadata
    "source", "listing_id", "url", "scraped_at", "snapshot_id", "search_label",
    # price
    "price_raw", "price_pkr", "price_flag",
    # car attributes
    "title", "make", "model", "variant", "model_year", "mileage_km", "engine_capacity_cc",
    "fuel_type", "transmission", "body_type", "color", "assembly", "registered_city",
    "condition", "features", "feature_count",
    # listing context
    "city", "area", "province", "last_updated_raw", "last_updated_date",
    "search_updated_raw", "search_updated_date", "seller_type", "is_featured", "is_managed",
    "has_inspection_report", "inspection_score", "image_count", "is_active",
    "description_text",
    # data-quality helpers
    "jsonld_found", "quality_flags",
]

# Columns that must be integers but can be missing -> pandas nullable "Int64"
# (plain int64 can't hold NaN, so pandas would silently turn them into floats).
INT_COLUMNS = ["price_pkr", "model_year", "mileage_km", "engine_capacity_cc", "feature_count", "image_count"]
BOOL_COLUMNS = ["is_featured", "is_managed", "has_inspection_report", "is_active", "jsonld_found"]


def _read_gz(cfg: Config, file_path: str) -> bytes:
    with gzip.open(cfg.data_dir / file_path, "rb") as f:
        return f.read()


def _search_context(cfg: Config, state: StateDB, snapshot_id: str) -> dict[str, dict]:
    """Collect what the SEARCH pages tell us about each listing.

    - seller_type: which filter (private/dealer) the ad was found under
    - is_featured: card styling
    - "Updated X ago" + the time that search page was downloaded (relative
      dates must be measured from when *that* page was fetched)
    """
    ctx: dict[str, dict] = defaultdict(lambda: {"seller_types": set(), "is_featured": False})
    for row in state.rows(snapshot_id, kind="search"):
        meta = json.loads(row["meta"] or "{}")
        seller_type = meta.get("seller_type")
        if seller_type is None:
            continue  # unfiltered page 1: used for counts only, seller unknown
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        for card in parse_search_page(_read_gz(cfg, row["file_path"])).cards:
            c = ctx[card.listing_id]
            c["seller_types"].add(seller_type)
            c["is_featured"] |= card.is_featured
            c.setdefault("updated_raw", card.updated_raw)
            c.setdefault("updated_fetched_at", fetched_at)
            c.setdefault("card_image_count", card.image_count)
    return ctx


def build_dataset(cfg: Config, state: StateDB, snapshot_ids: list[str] | None = None) -> pd.DataFrame:
    snapshot_ids = snapshot_ids or state.snapshot_ids()
    records: list[dict] = []
    stats = defaultdict(int)

    for snapshot_id in snapshot_ids:
        ctx = _search_context(cfg, state, snapshot_id)
        for row in state.rows(snapshot_id, kind="listing"):
            meta = json.loads(row["meta"] or "{}")
            listing_id = meta.get("listing_id") or listing_id_from_url(row["url"])
            scraped_at = datetime.fromisoformat(row["fetched_at"])
            try:
                d = parse_listing_page(_read_gz(cfg, row["file_path"]), listing_id)
            except Exception:  # one weird page must not kill the whole parse
                log.exception("failed to parse %s", row["file_path"])
                stats["parse_errors"] += 1
                continue

            c = ctx.get(listing_id, {"seller_types": set(), "is_featured": False})
            seller_types = c["seller_types"] or ({meta["seller_type"]} if meta.get("seller_type") else set())
            if len(seller_types) > 1:
                stats["seller_type_conflicts"] += 1   # seen under BOTH filters -> don't guess
            if not d["jsonld_found"]:
                stats["jsonld_missing"] += 1

            price_pkr = d["price_json"] if d["price_json"] is not None else d["price_from_text"]
            q = cfg.quality
            records.append({
                **{k: d[k] for k in d if k in COLUMNS},
                "source": cfg.source,
                "listing_id": listing_id,
                "url": d["url"] or row["url"],
                "scraped_at": scraped_at,
                "snapshot_id": snapshot_id,
                "search_label": meta.get("label"),
                "price_pkr": price_pkr,
                "price_flag": derive_price_flag(
                    d["price_raw"], price_pkr, d["price_from_text"],
                    q.get("min_price_pkr", 300_000), q.get("max_price_pkr", 150_000_000)),
                "last_updated_date": parse_listing_date(d["last_updated_raw"], scraped_at),
                "search_updated_raw": c.get("updated_raw"),
                "search_updated_date": parse_listing_date(c.get("updated_raw"), c["updated_fetched_at"])
                                       if c.get("updated_raw") else None,
                "seller_type": next(iter(seller_types)) if len(seller_types) == 1 else None,
                "is_featured": c["is_featured"] or d["is_featured_detail"],
                "image_count": d["image_count"] if d["image_count"] is not None else c.get("card_image_count"),
            })
            stats["listings_parsed"] += 1

    df = pd.DataFrame.from_records(records, columns=[c for c in COLUMNS if c != "quality_flags"])

    # Deduplicate on (source, snapshot_id, listing_id). By construction each
    # listing is fetched once per snapshot, but this guarantees it.
    before = len(df)
    df = df.drop_duplicates(subset=["source", "snapshot_id", "listing_id"], keep="last")
    stats["duplicates_dropped"] = before - len(df)

    for col in INT_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    for col in BOOL_COLUMNS:
        df[col] = df[col].astype("boolean")
    df["inspection_score"] = pd.to_numeric(df["inspection_score"], errors="coerce")
    df["scraped_at"] = pd.to_datetime(df["scraped_at"], utc=True)
    for col in ("last_updated_date", "search_updated_date"):
        df[col] = pd.to_datetime(df[col]).dt.date

    df = add_quality_flags(df, cfg.quality)
    df = df[COLUMNS].reset_index(drop=True)

    log.info("parse stats: %s", dict(stats))
    _log_missing(df)
    return df


def _log_missing(df: pd.DataFrame) -> None:
    if df.empty:
        log.warning("no listings parsed")
        return
    missing = (df.isna().mean() * 100).round(1)
    missing = missing[missing > 0].sort_values(ascending=False)
    if missing.empty:
        log.info("no missing values in any field")
    else:
        log.info("fields with missing values (%% of %d rows): %s", len(df),
                 ", ".join(f"{k}={v}%" for k, v in missing.items()))


def write_outputs(cfg: Config, df: pd.DataFrame) -> tuple:
    cfg.processed_dir.mkdir(parents=True, exist_ok=True)
    parquet = cfg.processed_dir / "listings.parquet"
    csv = cfg.processed_dir / "listings.csv"
    # Parquet keeps the types (Int64, dates, booleans); CSV is for quick looks
    # in Excel/Sheets. utf-8-sig adds a BOM so Excel shows Urdu text correctly.
    df.to_parquet(parquet, index=False)
    df.to_csv(csv, index=False, encoding="utf-8-sig")
    log.info("wrote %d rows -> %s and %s", len(df), parquet, csv)
    return parquet, csv
