"""Stage 2: turn saved raw pages into one clean table.

Reads ONLY local files + the state DB, never the network. So when you find a
parsing bug, fix the parser and re-run this stage in seconds.

Outputs (rows from every snapshot go in the same file, so you can compare
runs with a simple groupby on snapshot_id):
  data/processed/listings.parquet   (+ .csv) one row per (source, snapshot_id, listing_id)
  data/processed/price_history.parquet (+ .csv) every price seen per ad, across runs
  data/processed/new_prices.parquet (+ .csv) one row per (source, snapshot_id, make, model, version)
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pandas as pd

from scraper.cleaning import derive_price_flag, parse_listing_date, parse_price_pkr
from scraper.config import Config
from scraper.parse_listing import parse_listing_page
from scraper.parse_pricelist import parse_pricelist_page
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
    "jsonld_found", "repost_of", "quality_flags",
]
# Computed after parsing, across all snapshots (see quality.py).
DERIVED_COLUMNS = ["repost_of", "quality_flags"]

# Columns that must be integers but can be missing -> pandas nullable "Int64"
# (plain int64 can't hold NaN, so pandas would silently turn them into floats).
INT_COLUMNS = ["price_pkr", "model_year", "mileage_km", "engine_capacity_cc", "feature_count", "image_count"]
BOOL_COLUMNS = ["is_featured", "is_managed", "has_inspection_report", "is_active", "jsonld_found"]


def _read_gz(cfg: Config, file_path: str) -> bytes:
    with gzip.open(cfg.data_dir / file_path, "rb") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Per-snapshot parse cache
# ---------------------------------------------------------------------------
# Parsing one snapshot takes ~4-5 minutes (7,000+ pages). Weekly runs pile up,
# so each snapshot is parsed ONCE and the result cached in
# data/processed/cache/. The cache is rebuilt automatically when:
#   - the parsing code changes (hash of the files below), or
#   - the snapshot gained pages since it was cached (e.g. a resumed run).
# `python -m scraper parse --no-cache` forces a full re-parse.
_PARSER_FILES = ["parse_listing.py", "parse_search.py", "cleaning.py", "pipeline.py"]


def _code_version() -> str:
    h = hashlib.sha256()
    for name in _PARSER_FILES:
        h.update((Path(__file__).parent / name).read_bytes())
    return h.hexdigest()[:16]


def _cache_key(state: StateDB, snapshot_id: str) -> dict:
    n, last = state.conn.execute(
        "SELECT COUNT(*), MAX(fetched_at) FROM fetch_state WHERE snapshot_id = ? AND status = 'done'",
        (snapshot_id,)).fetchone()
    return {"code": _code_version(), "pages_done": n, "last_fetched_at": last}


CARD_COLUMNS = ["snapshot_id", "listing_id", "observed_at", "seller_filter", "page",
                "price_raw", "price_pkr", "updated_raw", "is_featured", "image_count"]


def _parse_cards(cfg: Config, state: StateDB, snapshot_id: str) -> pd.DataFrame:
    """Every ad card on every saved results page of one snapshot, in page order.

    Cards carry a price, so they double as free price observations: an ad we
    collected weeks ago still shows its CURRENT price whenever it appears on
    a results page we walk (see build_price_history).
    """
    records = []
    for row in state.rows(snapshot_id, kind="search"):
        meta = json.loads(row["meta"] or "{}")
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        for card in parse_search_page(_read_gz(cfg, row["file_path"])).cards:
            records.append({
                "snapshot_id": snapshot_id, "listing_id": card.listing_id, "observed_at": fetched_at,
                "seller_filter": meta.get("seller_type"),     # None on the unfiltered page 1
                "page": meta.get("page"), "price_raw": card.price_raw,
                "price_pkr": parse_price_pkr(card.price_raw), "updated_raw": card.updated_raw,
                "is_featured": card.is_featured, "image_count": card.image_count,
            })
    df = pd.DataFrame.from_records(records, columns=CARD_COLUMNS)
    for col in ("page", "price_pkr", "image_count"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df["is_featured"] = df["is_featured"].astype("boolean")
    df["observed_at"] = pd.to_datetime(df["observed_at"], utc=True)
    return df


def _search_context(cards: pd.DataFrame) -> dict[str, dict]:
    """Collect what the SEARCH pages tell us about each listing.

    - seller_type: which filter (private/dealer) the ad was found under
    - is_featured: card styling
    - "Updated X ago" + the time that search page was downloaded (relative
      dates must be measured from when *that* page was fetched)
    The unfiltered page 1 is only used for counts: its seller type is unknown.
    """
    ctx: dict[str, dict] = defaultdict(lambda: {"seller_types": set(), "is_featured": False})
    filtered = cards[cards["seller_filter"].notna()]
    for card in filtered.itertuples(index=False):
        c = ctx[card.listing_id]
        c["seller_types"].add(card.seller_filter)
        c["is_featured"] |= bool(card.is_featured)
        c.setdefault("updated_raw", card.updated_raw)
        c.setdefault("updated_fetched_at", card.observed_at.to_pydatetime())
        c.setdefault("card_image_count", None if pd.isna(card.image_count) else int(card.image_count))
    return ctx


def _apply_types(df: pd.DataFrame) -> pd.DataFrame:
    for col in INT_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    for col in BOOL_COLUMNS:
        df[col] = df[col].astype("boolean")
    df["inspection_score"] = pd.to_numeric(df["inspection_score"], errors="coerce")
    df["scraped_at"] = pd.to_datetime(df["scraped_at"], utc=True)
    for col in ("last_updated_date", "search_updated_date"):
        df[col] = pd.to_datetime(df[col]).dt.date
    return df


def _parse_listings(cfg: Config, state: StateDB, snapshot_id: str, cards: pd.DataFrame) -> pd.DataFrame:
    """All downloaded ad pages of one snapshot -> typed rows (no quality flags yet)."""
    ctx = _search_context(cards)
    records: list[dict] = []
    stats = defaultdict(int)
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
    log.info("snapshot %s parsed: %s", snapshot_id, dict(stats))
    df = pd.DataFrame.from_records(records, columns=[c for c in COLUMNS if c not in DERIVED_COLUMNS])
    return _apply_types(df)


def _snapshot_frames(cfg: Config, state: StateDB, snapshot_id: str,
                     use_cache: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(listings, cards) for one snapshot, from the cache when it's still valid."""
    cache_dir = cfg.processed_dir / "cache"
    key_file = cache_dir / f"{snapshot_id}.json"
    listings_file = cache_dir / f"{snapshot_id}.listings.parquet"
    cards_file = cache_dir / f"{snapshot_id}.cards.parquet"
    key = _cache_key(state, snapshot_id)
    if use_cache and key_file.exists() and listings_file.exists() and cards_file.exists():
        if json.loads(key_file.read_text()) == key:
            listings = pd.read_parquet(listings_file)
            log.info("snapshot %s: %d listings from cache", snapshot_id, len(listings))
            return listings, pd.read_parquet(cards_file)

    log.info("snapshot %s: parsing raw pages (cache missing or out of date)", snapshot_id)
    cards = _parse_cards(cfg, state, snapshot_id)
    listings = _parse_listings(cfg, state, snapshot_id, cards)
    cache_dir.mkdir(parents=True, exist_ok=True)
    listings.to_parquet(listings_file, index=False)
    cards.to_parquet(cards_file, index=False)
    key_file.write_text(json.dumps(key))         # written last: a crash leaves no valid key
    return listings, cards


# ---------------------------------------------------------------------------
# Public builders
# ---------------------------------------------------------------------------

def build_dataset(cfg: Config, state: StateDB, snapshot_ids: list[str] | None = None,
                  use_cache: bool = True) -> pd.DataFrame:
    """listings.parquet: one row per downloaded ad page, across snapshots."""
    snapshot_ids = snapshot_ids or state.snapshot_ids()
    frames = [_snapshot_frames(cfg, state, sid, use_cache)[0] for sid in snapshot_ids]
    frames = [f for f in frames if len(f)]
    df = (pd.concat(frames, ignore_index=True) if frames
          else pd.DataFrame(columns=[c for c in COLUMNS if c not in DERIVED_COLUMNS]))
    df = _apply_types(df)

    # Deduplicate on (source, snapshot_id, listing_id). By construction each
    # listing is fetched once per snapshot, but this guarantees it.
    before = len(df)
    df = df.drop_duplicates(subset=["source", "snapshot_id", "listing_id"], keep="last")
    log.info("listings: %d rows from %d snapshot(s), %d duplicates dropped",
             len(df), len(snapshot_ids), before - len(df))

    # Flags need ALL snapshots at once (reposts are matched across runs), so
    # they are computed here, after the cache, never stored in it.
    df = add_quality_flags(df, cfg.quality)
    df = df[COLUMNS].reset_index(drop=True)
    _log_missing(df)
    return df


PRICE_HISTORY_COLUMNS = ["source", "listing_id", "snapshot_id", "observed_at", "observed_via",
                         "price_raw", "price_pkr"]


def build_price_history(cfg: Config, state: StateDB, listings: pd.DataFrame,
                        snapshot_ids: list[str] | None = None, use_cache: bool = True) -> pd.DataFrame:
    """price_history.parquet: every price we've seen for every collected ad.

    Two kinds of observation:
      ad_page     - the price on the ad page when we downloaded it (once per ad
                    with only_new_ads)
      search_card - the price on a results-page card. Results pages are walked
                    every run anyway, so ads collected in earlier weeks get a
                    fresh price whenever they show up again, at no extra cost.
    At most one observation per (ad, snapshot, kind): the earliest.
    Only ads that are in listings are kept.
    """
    snapshot_ids = snapshot_ids or state.snapshot_ids()
    cards = [_snapshot_frames(cfg, state, sid, use_cache)[1] for sid in snapshot_ids]
    cards = [c for c in cards if len(c)]
    card_obs = (pd.concat(cards, ignore_index=True) if cards else pd.DataFrame(columns=CARD_COLUMNS))
    card_obs = card_obs.assign(observed_via="search_card")
    ad_obs = listings.rename(columns={"scraped_at": "observed_at"}).assign(observed_via="ad_page")

    cols = ["listing_id", "snapshot_id", "observed_at", "observed_via", "price_raw", "price_pkr"]
    obs = pd.concat([ad_obs[cols], card_obs[cols]], ignore_index=True)
    obs = obs[obs["listing_id"].isin(set(listings["listing_id"]))]
    obs["observed_at"] = pd.to_datetime(obs["observed_at"], utc=True)
    obs["price_pkr"] = pd.to_numeric(obs["price_pkr"], errors="coerce").astype("Int64")
    obs = (obs.sort_values(["listing_id", "observed_at"])
              .drop_duplicates(subset=["listing_id", "snapshot_id", "observed_via"], keep="first")
              .assign(source=cfg.source))
    obs = obs[PRICE_HISTORY_COLUMNS].reset_index(drop=True)
    seen_again = int(obs.groupby("listing_id")["snapshot_id"].nunique().gt(1).sum())
    log.info("price history: %d observations for %d ads (%d seen in more than one snapshot)",
             len(obs), obs["listing_id"].nunique(), seen_again)
    return obs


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


NEW_PRICE_COLUMNS = [
    "source", "snapshot_id", "scraped_at",
    # join keys: search_label matches listings.search_label for the configured models
    "search_label", "in_config", "make_slug", "model_slug", "version_slug",
    "model_name", "pricelist_year", "version_name", "variant",
    "price_raw", "price_pkr", "price_updated_raw", "price_updated_date", "url",
]


def build_new_prices(cfg: Config, state: StateDB, snapshot_ids: list[str] | None = None) -> pd.DataFrame:
    """Saved pricelist pages -> one row per variant currently sold new.

    The brand pages also list models we don't track (e.g. Toyota Hiace).
    They are kept, with in_config=False, because they cost nothing extra
    and may be useful later. Filter on in_config to get only the 30 models.
    """
    labels = {(t.make, t.model): t.label for t in cfg.models}
    records: list[dict] = []
    for snapshot_id in snapshot_ids or state.snapshot_ids():
        for row in state.rows(snapshot_id, kind="pricelist"):
            scraped_at = datetime.fromisoformat(row["fetched_at"])
            for r in parse_pricelist_page(_read_gz(cfg, row["file_path"])):
                label = labels.get((r["make_slug"], r["model_slug"]))
                records.append({**r, "source": cfg.source, "snapshot_id": snapshot_id,
                                "scraped_at": scraped_at, "search_label": label,
                                "in_config": label is not None})

    df = pd.DataFrame.from_records(records, columns=NEW_PRICE_COLUMNS)
    df = df.drop_duplicates(subset=["source", "snapshot_id", "make_slug", "model_slug", "version_slug"],
                            keep="last")
    for col in ("price_pkr", "pricelist_year"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df["in_config"] = df["in_config"].astype("boolean")
    df["scraped_at"] = pd.to_datetime(df["scraped_at"], utc=True)
    df["price_updated_date"] = pd.to_datetime(df["price_updated_date"]).dt.date
    df = df.reset_index(drop=True)

    tracked = df[df["in_config"]]
    missing = sorted({t.label for t in cfg.models} - set(tracked["search_label"]))
    log.info("new prices: %d variants (%d for the %d configured models)",
             len(df), len(tracked), len(cfg.models))
    if missing and len(df):
        log.warning("configured models with NO new price (not on their brand's pricelist): %s",
                    ", ".join(missing))
    return df


def write_outputs(cfg: Config, df: pd.DataFrame, name: str = "listings") -> tuple:
    cfg.processed_dir.mkdir(parents=True, exist_ok=True)
    parquet = cfg.processed_dir / f"{name}.parquet"
    csv = cfg.processed_dir / f"{name}.csv"
    # Parquet keeps the types (Int64, dates, booleans); CSV is for quick looks
    # in Excel/Sheets. utf-8-sig adds a BOM so Excel shows Urdu text correctly.
    df.to_parquet(parquet, index=False)
    df.to_csv(csv, index=False, encoding="utf-8-sig")
    log.info("wrote %d rows -> %s and %s", len(df), parquet, csv)
    return parquet, csv
