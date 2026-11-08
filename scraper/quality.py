"""Data-quality flags and the markdown quality report.

Principle: **flag, don't delete.** A 50,000 km Mehran listed at PKR 1 lac might
be a typo, a scam, or a genuine wreck. That's an analysis decision, so we
mark it and keep it. You choose later whether to filter on `quality_flags`.
"""

from __future__ import annotations

import numbers
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

# A "fingerprint" of the physical car. If two DIFFERENT listing ids share all
# of these, it's probably the same car listed again: a seller deleting and
# re-posting (often with a tweaked price), or a dealer posting duplicates.
# Price is deliberately NOT part of it, because reposts usually change the price.
# Matched across ALL snapshots, so a repost three weeks later is still caught.
REPOST_FINGERPRINT = ["make", "model", "variant", "model_year", "mileage_km", "color",
                      "registered_city", "city"]
# These must be present to match at all (variant/color/registration may be blank).
REPOST_REQUIRED = ["make", "model", "model_year", "mileage_km", "city"]


def find_reposts(df: pd.DataFrame, min_mileage: int = 100) -> pd.Series:
    """For each row: the listing_id of the FIRST ad with the same fingerprint
    (by scrape time), if that's a different ad. Otherwise <NA>.

    The first ad seen is treated as the original, so `repost_of.isna()` keeps
    one row per car. Placeholder mileages (below min_mileage, e.g. "1 km")
    are never matched: many different cars share them. Round mileages like
    "100,000 km" can still match two different cars, so this is a flag, not
    proof. Check the description or photos when it matters.
    """
    ok = df[REPOST_REQUIRED].notna().all(axis=1) & (df["mileage_km"] >= min_mileage).fillna(False)
    cand = df[ok].sort_values(["scraped_at", "listing_id"])
    key = cand[REPOST_FINGERPRINT].astype("string").fillna("").agg("|".join, axis=1)
    first = cand["listing_id"].groupby(key).transform("first")
    repost_of = first.where(first != cand["listing_id"])
    return repost_of.reindex(df.index).astype("string")


def add_quality_flags(df: pd.DataFrame, q: dict) -> pd.DataFrame:
    """Add a `quality_flags` column: semicolon-separated flag names, or None."""
    df = df.copy()
    flags = pd.DataFrame(index=df.index)
    price, km, year = df["price_pkr"], df["mileage_km"], df["model_year"]
    scrape_year = pd.to_datetime(df["scraped_at"], utc=True).dt.year

    flags["price_below_min"] = price < q.get("min_price_pkr", 300_000)
    flags["price_above_max"] = price > q.get("max_price_pkr", 150_000_000)
    flags["mileage_below_min"] = km < q.get("min_mileage_km", 100)
    flags["mileage_above_max"] = km > q.get("max_mileage_km", 500_000)
    # Next year's model can legitimately go on sale late in the year, so only
    # flag years beyond scrape year + 1.
    flags["year_in_future"] = year > scrape_year + 1
    df["repost_of"] = find_reposts(df, q.get("min_mileage_km", 100)) if len(df) else pd.Series(dtype="string")
    flags["possible_repost"] = df["repost_of"].notna()
    # A listing with no JSON-LD is fine if the HTML fallback filled the core
    # fields (true for "Call for price" ads). Flag only when it didn't.
    flags["missing_core_fields"] = df[["make", "model", "model_year"]].isna().any(axis=1)

    # Comparisons with missing values give <NA>; treat those as "not flagged".
    flags = flags.fillna(False).astype(bool)
    df["quality_flags"] = flags.apply(lambda r: ";".join(r.index[r]) or None, axis=1) if len(df) else None
    return df


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------

def _fmt(v, commas: bool) -> str:
    if pd.isna(v):
        return ""
    # numpy/pandas integers are not Python `int`, so check numbers.Integral.
    if isinstance(v, numbers.Integral):
        return f"{int(v):,}" if commas else str(int(v))
    return str(v)


def _md_table(df: pd.DataFrame, commas: bool = True) -> str:
    """Tiny DataFrame -> markdown table, so we don't need an extra dependency.
    commas=False for things like years, where "2,019" would be silly."""
    if df.empty:
        return "_(none)_\n"
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(_fmt(v, commas) for v in row) + " |")
    return "\n".join(lines) + "\n"


def _describe(series: pd.Series) -> pd.DataFrame:
    s = series.dropna().astype(float)
    if s.empty:
        return pd.DataFrame()
    stats = {"count": len(s), "min": s.min(), "p5": s.quantile(.05), "p25": s.quantile(.25),
             "median": s.median(), "p75": s.quantile(.75), "p95": s.quantile(.95), "max": s.max()}
    return pd.DataFrame([{k: int(round(v)) for k, v in stats.items()}])


def write_report(df: pd.DataFrame, path: Path, q: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = ["# Data quality report", ""]
    out.append(f"_Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from `data/processed/listings.parquet`._\n")

    if df.empty:
        path.write_text("\n".join(out + ["No rows."]), encoding="utf-8")
        return path

    out += ["## Overview", "",
            f"- Rows: **{len(df):,}**",
            f"- Snapshots: {', '.join(sorted(df['snapshot_id'].unique()))}",
            f"- Active listings: {int(df['is_active'].sum()):,} / inactive (expired/sold): {int((~df['is_active']).sum()):,}",
            ""]

    out += ["## Rows per snapshot", "",
            "With `only_new_ads`, each snapshot adds only ads not collected before.", ""]
    per_snap = df.groupby("snapshot_id").agg(rows=("listing_id", "size"),
                                             possible_reposts=("repost_of", lambda s: int(s.notna().sum())))
    out.append(_md_table(per_snap.reset_index()))

    out += ["## Rows per source and model", ""]
    per_model = (df.groupby(["source", "make", "model"], dropna=False).size()
                   .rename("rows").reset_index().sort_values("rows", ascending=False))
    out.append(_md_table(per_model))

    out += ["## Rows per seller type", ""]
    out.append(_md_table(df["seller_type"].fillna("unknown").value_counts().rename_axis("seller_type")
                         .reset_index(name="rows")))

    out += ["## Missing values per field", "",
            "Fields that are legitimately optional (area, inspection_score, variant on old ads) are expected to have gaps. "
            "`price_flag`, `quality_flags` and `repost_of` are left out: for them, empty means \"no problem found\".", ""]
    missing = (df.drop(columns=["price_flag", "quality_flags", "repost_of"]).isna().mean() * 100).round(1).rename("% missing")
    out.append(_md_table(missing[missing > 0].sort_values(ascending=False).rename_axis("field").reset_index()))

    out += ["## Distributions", "", "**Price (PKR)**", ""]
    out.append(_md_table(_describe(df["price_pkr"])))
    out += ["**Mileage (km)**", ""]
    out.append(_md_table(_describe(df["mileage_km"])))
    out += ["**Model year**", ""]
    out.append(_md_table(_describe(df["model_year"]), commas=False))
    out += ["**Median asking price by model (PKR)**", ""]
    med = (df.groupby(["make", "model"])["price_pkr"].agg(["count", "median"]).reset_index()
             .sort_values("median", ascending=False))
    med["median"] = med["median"].round().astype("Int64")
    out.append(_md_table(med))
    out += ["**Listings per model year (5-year buckets)**", ""]
    bucket = (df["model_year"].dropna() // 5 * 5).astype(int)
    out.append(_md_table(bucket.map(lambda y: f"{y}-{y + 4}").value_counts().sort_index()
                         .rename_axis("years").reset_index(name="rows")))

    out += ["## Flagged rows (kept in the data, not deleted)", "",
            f"Thresholds: price < {q.get('min_price_pkr', 300_000):,} or > {q.get('max_price_pkr', 150_000_000):,} PKR; "
            f"mileage < {q.get('min_mileage_km', 100):,} or > {q.get('max_mileage_km', 500_000):,} km; "
            "model year > scrape year + 1; possible_repost = same make/model/variant/year/mileage/colour/registration/city as an EARLIER ad with a different id (any snapshot; price ignored); `repost_of` names that ad.", ""]
    flag_counts = df["quality_flags"].dropna().str.split(";").explode().value_counts()
    out.append(_md_table(flag_counts.rename_axis("flag").reset_index(name="rows")))
    out += ["**price_flag values**", ""]
    out.append(_md_table(df["price_flag"].dropna().value_counts().rename_axis("price_flag").reset_index(name="rows")))

    examples = df[df["quality_flags"].notna()][
        ["listing_id", "make", "model", "model_year", "mileage_km", "price_pkr", "city", "quality_flags",
         "repost_of"]].head(15).astype({"model_year": "string"})        # no "2,005"
    out += ["**Examples (first 15)**", ""]
    out.append(_md_table(examples))

    path.write_text("\n".join(out), encoding="utf-8")
    return path
