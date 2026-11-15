"""Build site/data.js: every number on the portfolio page, computed from the
processed data. Re-run after each weekly scrape + parse:

    .venv/bin/python analysis/build_site_data.py

Only AGGREGATES are written (medians, counts, regression estimates). No
individual ad, listing id, URL or seller text ever reaches the page, because the
raw data is PakWheels' and its sellers' content (see README, "Data use").

Cleaning rules (numbered so the page's methods note can cite them):
  R1  Active ads only (expired/sold ads are dropped).
  R2  Reposts dropped: rows with `repost_of` set (same car listed again).
  R3  A usable asking price: drops "call for price" and price-flagged rows.
  R4  Junk odometers (> 500,000 km) dropped.
  R5  Odometer placeholders: < 100 km on a car older than the current model
      year (e.g. "1 km" on a 2012 Corolla) is treated as unknown mileage.
  R6  Variant matching: an ad is compared with the new price of the SAME
      variant (exact name, or an alias in analysis/variant_aliases.csv).
      Ads whose variant is no longer sold new are left out of anything that
      needs a new price, never guessed.
  R7  Generation breaks: if a variant's median asking price jumps more than
      ~28% (0.25 log points) between consecutive model years (gap <= 2 years,
      >= 3 ads each), the newer years are treated as a new generation/facelift
      that kept the old trim name (found: KIA Sorento "3.5 FWD", 2025 facelift,
      +61%). Normal depreciation is ~5%/year, so such a step is not ageing.
      Older-generation cars are then compared only with each other, and never
      with today's new price.

Definitions:
  "Own" (premium) ads: current model year, <= 1,000 km on the clock, variant
      matched. Premium = asking price / ex-factory price - 1.
  Value retention: asking price / today's ex-factory price of the same variant,
      by age (age = current model year - model year). Both prices are in
      today's rupees, so inflation does not distort the ratio.
  Value lost per year: within-variant regression of log(price) on age and
      mileage, per model (ages 0-10, 1,000-300,000 km). Compares cars of the
      same variant, so trim mix can't fake depreciation.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "site" / "data.js"

OWN_MAX_KM = 1_000
MIN_N = 5                      # minimum ads behind any published median
BREAK_LOG_JUMP = 0.25          # R7: ~ +28% price step between consecutive model years
ORIGIN = {  # brand -> where the brand is from (MG and the Chery/GWM brands are Chinese-owned)
    "Toyota": "Japanese", "Honda": "Japanese", "Suzuki": "Japanese",
    "Hyundai": "Korean", "KIA": "Korean",
    "Changan": "Chinese", "Haval": "Chinese", "MG": "Chinese", "Jaecoo": "Chinese",
    "Jetour": "Chinese", "Tank": "Chinese",
    "Mercedes Benz": "German",
}


# --------------------------------------------------------------------------- load + clean

def load() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    listings = pd.read_parquet(PROCESSED / "listings.parquet")
    new = pd.read_parquet(PROCESSED / "new_prices.parquet").query("in_config")
    # Every weekly run re-reads the official price list, so new_prices has one
    # row per variant per snapshot. Use only the newest list (today's price);
    # merging all of them would duplicate each ad once per snapshot.
    new = new[new["snapshot_id"] == new["snapshot_id"].max()]
    stats = {"rows_total": len(listings)}

    df = listings[listings["is_active"].fillna(False)]                                   # R1
    df = df[df["repost_of"].isna()]                                                      # R2
    flags = df["quality_flags"].fillna("")
    df = df[df["price_pkr"].notna() & ~flags.str.contains("price_below_min|price_above_max")]   # R3
    df = df[~flags.reindex(df.index).str.contains("mileage_above_max")]                  # R4
    df = df.copy()
    for col in ("price_pkr", "mileage_km", "model_year"):
        df[col] = df[col].astype("float64")
    current_year = int(df["scraped_at"].dt.year.max())
    df["age"] = current_year - df["model_year"]
    placeholder = (df["mileage_km"] < 100) & (df["age"] > 0)                             # R5
    df.loc[placeholder, "mileage_km"] = np.nan
    df["origin"] = df["make"].map(ORIGIN)

    aliases = pd.read_csv(ROOT / "analysis" / "variant_aliases.csv")                     # R6
    alias = {(r.search_label, r.ad_variant): r.pricelist_variant for r in aliases.itertuples()}
    df["pl_variant"] = [alias.get((m, v), v) for m, v in zip(df["search_label"], df["variant"])]
    prices = new[["search_label", "variant", "price_pkr"]].rename(
        columns={"variant": "pl_variant", "price_pkr": "new_price"})
    prices["new_price"] = prices["new_price"].astype("float64")
    df = df.merge(prices, on=["search_label", "pl_variant"], how="left")
    df["ratio"] = df["price_pkr"] / df["new_price"]

    breaks = find_generation_breaks(df)                                                  # R7
    first_new_year = df.apply(lambda r: breaks.get((r["search_label"], r["variant"]), {}).get("year", -1), axis=1)
    df["older_generation"] = df["model_year"] < first_new_year
    df["variant_gen"] = df["variant"].where(~df["older_generation"], df["variant"] + " (earlier generation)")
    df.loc[df["older_generation"], ["new_price", "ratio"]] = np.nan   # today's price is for the new generation
    stats["generation_breaks"] = [
        {"model": m, "variant": v, **b} for (m, v), b in breaks.items() if b["year"] >= current_year - 10]

    stats.update(rows_used=len(df), current_year=current_year,
                 variant_matched=int(df["new_price"].notna().sum()),
                 mileage_placeholders=int(placeholder.sum()))
    return df, new, stats


# --------------------------------------------------------------------------- helpers

def find_generation_breaks(df: pd.DataFrame) -> dict[tuple[str, str], dict]:
    """R7: {(model, variant): {"year": first year of the newer generation, "jump_pct": step}}.
    The latest break per variant wins (what matters is where today's generation starts)."""
    g = (df[df["variant"].notna()].groupby(["search_label", "variant", "model_year"])["price_pkr"]
           .agg(["median", "size"]).reset_index())
    g = g[g["size"] >= 3]
    out = {}
    for (label, variant), d in g.groupby(["search_label", "variant"]):
        d = d.sort_values("model_year")
        years, med = d["model_year"].to_numpy(), d["median"].to_numpy()
        for i in range(1, len(d)):
            if years[i] - years[i - 1] <= 2 and np.log(med[i] / med[i - 1]) > BREAK_LOG_JUMP:
                out[(label, variant)] = {"year": int(years[i]), "from_year": int(years[i - 1]),
                                         "jump_pct": float((med[i] / med[i - 1] - 1) * 100)}
    return out


def q(s: pd.Series, p: float) -> float:
    return float(s.quantile(p))


def fe_ols(d: pd.DataFrame, y: str, xs: list[str], groups: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """OLS with fixed effects via the within transformation: subtract each
    group's mean (e.g. per variant), then regress. Returns (coef, std err)."""
    dd = d[[y] + xs].astype(float)
    dd = dd - dd.groupby(groups.values).transform("mean")
    X, Y = dd[xs].to_numpy(), dd[y].to_numpy()
    b = np.linalg.lstsq(X, Y, rcond=None)[0]
    resid = Y - X @ b
    dof = max(len(Y) - len(xs) - groups.nunique(), 1)
    cov = (resid @ resid) / dof * np.linalg.inv(X.T @ X)
    return b, np.sqrt(np.diag(cov))


def pct(b: float) -> float:
    """log-points -> percent change."""
    return float((np.exp(b) - 1) * 100)


# --------------------------------------------------------------------------- sections

def own_premium(df: pd.DataFrame, year: int) -> dict:
    own = df[(df["model_year"] == year) & (df["mileage_km"].fillna(0) <= OWN_MAX_KM) & df["new_price"].notna()]
    models = []
    for label, d in own.groupby("search_label"):
        if len(d) < MIN_N:
            continue
        variants = []
        for v, dv in d.groupby("pl_variant"):
            variants.append({"variant": v, "n": len(dv), "new_price": float(dv["new_price"].iloc[0]),
                             "median_ask": float(dv["price_pkr"].median()),
                             "premium_pct": (float(dv["ratio"].median()) - 1) * 100})
        models.append({
            "model": label, "origin": d["origin"].iloc[0], "n": len(d),
            "premium_pct": (float(d["ratio"].median()) - 1) * 100,
            "p25_pct": (q(d["ratio"], .25) - 1) * 100, "p75_pct": (q(d["ratio"], .75) - 1) * 100,
            "premium_pkr": float((d["price_pkr"] - d["new_price"]).median()),
            "share_above_pct": float((d["ratio"] > 1).mean() * 100),
            "unregistered_pct": float((d["registered_city"] == "unregistered").mean() * 100),
            "variants": sorted(variants, key=lambda x: -x["n"]),
        })
    models.sort(key=lambda m: -m["premium_pct"])

    # How much of each model's market is brand-new cars (any variant, matched or not).
    cur = df[df["model_year"].notna()]
    share = []
    for label, d in cur.groupby("search_label"):
        new_ish = ((d["model_year"] == year) & (d["mileage_km"].fillna(0) <= OWN_MAX_KM))
        share.append({"model": label, "n": len(d), "new_share_pct": float(new_ish.mean() * 100),
                      "n_new": int(new_ish.sum())})
    share.sort(key=lambda s: -s["new_share_pct"])
    return {"models": models, "zero_meter_share": share, "n_ads": int(len(own)),
            "overall_premium_pct": (float(own["ratio"].median()) - 1) * 100,
            "share_above_pct": float((own["ratio"] > 1).mean() * 100),
            "unregistered_pct": float((own["registered_city"] == "unregistered").mean() * 100)}


def retention_curves(df: pd.DataFrame) -> list[dict]:
    m = df[df["new_price"].notna() & df["age"].between(0, 10)]
    curves = []
    for label, d in m.groupby("search_label"):
        pts = []
        for age, da in d.groupby("age"):
            if len(da) >= MIN_N:
                pts.append({"age": int(age), "n": len(da), "median_pct": float(da["ratio"].median() * 100),
                            "p25_pct": q(da["ratio"], .25) * 100, "p75_pct": q(da["ratio"], .75) * 100})
        if len(pts) >= 4:
            curves.append({"model": label, "origin": d["origin"].iloc[0], "points": pts})
    return sorted(curves, key=lambda c: c["model"])


def depreciation_rates(df: pd.DataFrame) -> dict:
    u = df[df["age"].between(0, 10) & df["mileage_km"].between(1_000, 300_000) & df["variant"].notna()].copy()
    u["lp"] = np.log(u["price_pkr"])
    u["km10"] = u["mileage_km"] / 1e4
    models = []
    for label, d in u.groupby("search_label"):
        if len(d) < 40 or d["age"].nunique() < 4:
            continue
        b, se = fe_ols(d, "lp", ["age", "km10"], d["variant_gen"])
        models.append({"model": label, "origin": d["origin"].iloc[0], "n": len(d),
                       "age_min": int(d["age"].min()), "age_max": int(d["age"].max()),
                       "loss_per_year_pct": -pct(b[0]),
                       "ci_low": -pct(b[0] + 1.96 * se[0]), "ci_high": -pct(b[0] - 1.96 * se[0]),
                       "per_10k_km_pct": pct(b[1])})
    models.sort(key=lambda m: m["loss_per_year_pct"])

    # Brand-origin comparison over the SAME age range (0-5 years), because the
    # Chinese models are only ~5 years old in Pakistan: comparing 10-year-old
    # Toyotas with 3-year-old Havals would not be fair.
    origins = []
    y = u[u["age"] <= 5]
    for origin, d in y.groupby("origin"):
        if d["search_label"].nunique() < 3:
            continue
        b, se = fe_ols(d, "lp", ["age", "km10"], d["search_label"] + "|" + d["variant_gen"])
        origins.append({"origin": origin, "n": len(d), "models": int(d["search_label"].nunique()),
                        "loss_per_year_pct": -pct(b[0]),
                        "ci_low": -pct(b[0] + 1.96 * se[0]), "ci_high": -pct(b[0] - 1.96 * se[0])})
    origins.sort(key=lambda o: o["loss_per_year_pct"])
    km_effects = [m["per_10k_km_pct"] for m in models]
    return {"models": models, "origins": origins,
            "median_loss_per_year_pct": float(np.median([m["loss_per_year_pct"] for m in models])),
            "median_per_10k_km_pct": float(np.median(km_effects))}


def odometer(df: pd.DataFrame) -> dict:
    d = df[df["mileage_km"].notna() & df["age"].between(1, 15)]
    pts = []
    for age, da in d.groupby("age"):
        pts.append({"age": int(age), "n": len(da), "median_km": float(da["mileage_km"].median()),
                    "p25_km": q(da["mileage_km"], .25), "p75_km": q(da["mileage_km"], .75)})
    per_year = d[d["age"] >= 2]
    return {"points": pts, "median_km_per_year": float((per_year["mileage_km"] / per_year["age"]).median())}


def place_effects(df: pd.DataFrame) -> dict:
    """Same variant + model year + similar mileage: does WHERE the car is sold,
    or where it is registered, change the asking price? Baseline: Lahore."""
    p = df[df["mileage_km"].between(1_000, 300_000) & df["variant"].notna()].copy()
    p["lp"] = np.log(p["price_pkr"])
    p["lkm"] = np.log(p["mileage_km"])
    cells = p["search_label"] + "|" + p["variant"] + "|" + p["model_year"].astype(int).astype(str)

    cities = ["Lahore", "Karachi", "Islamabad", "Rawalpindi", "Faisalabad", "Multan", "Peshawar"]
    regs = ["Lahore", "Islamabad", "Punjab", "Karachi", "Sindh"]
    p = p[p["city"].isin(cities)]
    cells = cells.loc[p.index]
    p["reg"] = p["registered_city"].where(p["registered_city"].isin(regs), "Other / unregistered")

    def run(dummies: dict[str, list[str]]) -> list[dict]:
        cols = []
        for prefix, (col, levels) in dummies.items():
            for lvl in levels[1:]:                       # first level = baseline
                name = f"{prefix}:{lvl}"
                p[name] = (p[col] == lvl).astype(float)
                cols.append(name)
        b, se = fe_ols(p, "lp", ["lkm"] + cols, cells)
        out = {}
        for name, bb, ss in zip(["lkm"] + cols, b, se):
            out[name] = (pct(bb), pct(bb - 1.96 * ss), pct(bb + 1.96 * ss))
        return out

    both = run({"city": ("city", cities), "reg": ("reg", regs + ["Other / unregistered"])})
    n_city = p["city"].value_counts()
    n_reg = p["reg"].value_counts()
    city = [{"name": "Lahore", "pct": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": int(n_city["Lahore"]), "baseline": True}]
    city += [{"name": c, "pct": both[f"city:{c}"][0], "ci_low": both[f"city:{c}"][1],
              "ci_high": both[f"city:{c}"][2], "n": int(n_city.get(c, 0))} for c in cities[1:]]
    reg_levels = regs + ["Other / unregistered"]
    reg = [{"name": "Lahore", "pct": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": int(n_reg["Lahore"]), "baseline": True}]
    reg += [{"name": r, "pct": both[f"reg:{r}"][0], "ci_low": both[f"reg:{r}"][1],
             "ci_high": both[f"reg:{r}"][2], "n": int(n_reg.get(r, 0))} for r in reg_levels[1:]]
    return {"selling_city": city, "registration": reg, "n": int(len(p))}


def market(df: pd.DataFrame) -> list[dict]:
    counts = pd.read_csv(ROOT / "analysis" / "listing_counts.csv")
    origin = df.drop_duplicates("search_label").set_index("search_label")["origin"]
    return [{"model": r.search_label, "listings": int(r.used_listings), "origin": origin.get(r.search_label)}
            for r in counts.itertuples()]


# --------------------------------------------------------------------------- main

def date_span(first, last) -> str:
    """'8 November 2026', or '8–14 November 2026' once weekly runs have added
    newer ads (with_new_ads keeps every ad from the snapshot that first saw it)."""
    if first.date() == last.date():
        return first.strftime("%-d %B %Y")
    if (first.year, first.month) == (last.year, last.month):
        return f"{first:%-d}–{last:%-d %B %Y}"
    if first.year == last.year:
        return f"{first:%-d %B} – {last:%-d %B %Y}"
    return f"{first:%-d %B %Y} – {last:%-d %B %Y}"


def main() -> None:
    df, new, stats = load()
    year = stats["current_year"]
    data = {
        "meta": {
            "snapshot_date": date_span(df["scraped_at"].min(), df["scraped_at"].max()),
            "generated": datetime.now().strftime("%-d %B %Y"),
            "current_model_year": year, "own_max_km": OWN_MAX_KM, "min_n": MIN_N,
            "models": int(df["search_label"].nunique()), "new_variants": int(len(new)), **stats,
        },
        "own": own_premium(df, year),
        "retention": retention_curves(df),
        "depreciation": depreciation_rates(df),
        "odometer": odometer(df),
        "place": place_effects(df),
        "market": market(df),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"),
                         default=lambda o: o.item() if hasattr(o, "item") else str(o))
    OUT.write_text("// Generated by analysis/build_site_data.py. Do not edit by hand.\n"
                   f"window.SITE_DATA = {payload};\n", encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")
    print(json.dumps(data["meta"], indent=1))


if __name__ == "__main__":
    main()
