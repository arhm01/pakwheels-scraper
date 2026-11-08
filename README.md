# PakWheels Used-Car Scraper

A polite, resumable Python scraper that collects used-car listings from
[PakWheels](https://www.pakwheels.com), Pakistan's largest car marketplace, and turns them into a clean,
analysis-ready dataset. It was built for a data-analytics portfolio project on **how used cars depreciate in
Pakistan**, so the 30 models it tracks are all models you can still buy new from a dealership.

Every design decision is explained, both here and in comments in the code, because this is also a learning
project.

> **Data notice.** The raw pages and the dataset are **not** included in this repository and must not be
> republished. They are PakWheels' content and contain text written by private sellers. The repo contains
> only the code, a handful of test pages, and aggregate reports. See [Data use and ethics](#data-use-and-ethics).

---

## Contents

- [Results at a glance](#results-at-a-glance)
- [What is collected (and what isn't)](#what-is-collected-and-what-isnt)
- [Quick start](#quick-start)
- [How it works](#how-it-works)
- [Configuration](#configuration)
- [Design decisions](#design-decisions)
- [Data quality](#data-quality)
- [Known limitations](#known-limitations)
- [Tips for the depreciation analysis](#tips-for-the-depreciation-analysis)
- [Tests](#tests)
- [Project structure](#project-structure)
- [Data use and ethics](#data-use-and-ethics)

---

## Results at a glance

Snapshot `20261108T170812Z` (8–9 November 2026):

| | |
|---|---|
| Listings | **7,361** across **30 models** (one row per ad) |
| New-car prices | **87 current variants** for the 30 models (plus 62 for other models on the same brand pages) |
| Requests made | ~8,050 (681 search pages + 7,361 ad pages + 12 brand pricelists), 0 failures, 0 blocks |
| Models at the 300 cap | 17. The other 13 had fewer regular ads on the whole site (88–285). |
| Seller mix | 89% private, 11% dealer |
| Price range | PKR 320,000 – 89,000,000 (median 5.6M) |
| Model years | 1967 – 2026 (median 2021) |
| Rows with any quality flag | 8.5% (flagged, never deleted) |

Full numbers: [`reports/quality_report.md`](reports/quality_report.md). How the 30 models were chosen:
[`docs/model_selection.md`](docs/model_selection.md). What the site looks like under the hood:
[`docs/recon_report.md`](docs/recon_report.md).

---

## What is collected (and what isn't)

Fields are taken **as shown** on the site. If something isn't there, it is stored as **null**. We never guess
or fill in values.

### Collected

| Group | Columns |
|---|---|
| **Identity & run metadata** | `source` (always `pakwheels`), `listing_id`, `url`, `scraped_at` (UTC time the ad page was downloaded), `snapshot_id` (which run), `search_label` (which configured model found it) |
| **Price** | `price_raw` (exactly as shown, e.g. "PKR 37.5 lacs"), `price_pkr` (integer rupees), `price_flag` (see [Data quality](#data-quality)) |
| **Car** | `title`, `make`, `model`, `variant`, `model_year`, `mileage_km`, `engine_capacity_cc`, `fuel_type`, `transmission`, `body_type`, `color`, `assembly` (Local / Imported), `registered_city` (or `unregistered`), `condition`, `features` (JSON list), `feature_count` |
| **Listing context** | `city`, `area`, `province`, `last_updated_raw` / `last_updated_date`, `search_updated_raw` / `search_updated_date` (the "Updated 2 hours ago" text on the results page, turned into a date), `seller_type` (`private` / `dealer`), `is_featured`, `is_managed`, `has_inspection_report`, `inspection_score`, `image_count`, `is_active`, `description_text` |
| **Quality helpers** | `jsonld_found` (did the page have structured data?), `quality_flags` (semicolon-separated list) |

Output files:

- `data/processed/listings.parquet`: the main dataset. It keeps column types: integers stay integers, and
  missing values stay missing rather than becoming `0` or `""`.
- `data/processed/listings.csv`: the same data for Excel and Google Sheets. It is UTF-8 with a BOM, so Excel
  shows Urdu text correctly.
- `data/processed/new_prices.parquet` / `.csv`: today's new-car prices (next section).

### New-car prices (`new_prices.parquet`)

The reference point for depreciation: today's **ex-factory price** for every variant still sold new, from
PakWheels' official pricelist (one page per brand, e.g. `/new-cars/pricelist/toyota`). The pages are fetched in
the same snapshot as the used ads, so both prices carry the same date. One row per variant:

| Column | Meaning |
|---|---|
| `source`, `snapshot_id`, `scraped_at` | Same as in `listings` |
| `search_label` | **Join key**: equals `listings.search_label` (e.g. "Toyota Corolla"). Null for models not in `config.yaml`. |
| `in_config` | `True` for the 30 tracked models. The brand pages also list others (e.g. Toyota Hiace), which are kept with `False`. |
| `make_slug`, `model_slug`, `version_slug` | PakWheels' URL slugs |
| `model_name` | As on the page, e.g. "Mercedes Benz C Class". This matches the listings' `make` + " " + `model`. |
| `pricelist_year` | The model year the pricelist is for (2026) |
| `version_name`, `variant` | "Toyota Corolla Altis X Manual 1.6", or the same with the make and model removed ("Altis X Manual 1.6") |
| `price_raw`, `price_pkr` | "PKR 6,099,000" → 6099000 |
| `price_updated_raw`, `price_updated_date` | "Last Updated: 15-10-2026". Missing for 18 of the 87 tracked variants. |
| `url` | The variant's page on PakWheels |

Joining it to the used ads in pandas:

```python
used = pd.read_parquet("data/processed/listings.parquet")
new = pd.read_parquet("data/processed/new_prices.parquet").query("in_config")
new_range = new.groupby("search_label")["price_pkr"].agg(new_min="min", new_max="max")
df = used.merge(new_range, on="search_label")       # every used ad + its model's new-price range
```

### Deliberately NOT collected

| Not collected | Why |
|---|---|
| Seller names, phone numbers, emails, profile links | Personal data we don't need. Phone and email patterns are also **stripped from the description** and replaced with `[phone removed]` / `[email removed]`. |
| Dealer identities | Only the *category* (`private` / `dealer`) is kept. |
| Images | Only `image_count` is recorded; no image is ever downloaded. |
| Posting date | **PakWheels doesn't show it anywhere.** Only "last updated" exists, so that's what we store. |
| Phone-reveal endpoints, dealer pages, JSON APIs | Disallowed by `robots.txt`, and never called. |

---

## Quick start

**Requirements:** Python 3.10 or newer (developed on 3.14) on macOS or Linux. Windows isn't supported
because the run lock uses `fcntl`.

```bash
cd pakwheels-scraper
```

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

### Stage 1: fetch (needs internet)

Downloads search pages and ad pages and saves them, gzipped, to `data/raw/`.

```bash
.venv/bin/python -m scraper fetch --max-per-model 2 --models corolla
```

Every fetch first downloads the new-car pricelist of each brand in the config (12 pages for the current
30 models), then the used ads. To get **only** the new prices, e.g. to add them to an existing snapshot:

```bash
.venv/bin/python -m scraper fetch --new-prices-only --snapshot-id 20261108T170812Z
```

That tiny test run takes under a minute. The full run (30 models × 300 ads) is about **8,000 requests, roughly
3.5 hours** at the configured 1–2 s delay:

```bash
caffeinate -i .venv/bin/python -m scraper fetch
```

(`caffeinate -i` is macOS-only and keeps the laptop from sleeping. Leave it out on Linux.)

**Interrupted?** Press Ctrl+C any time, then resume with the snapshot ID printed in the log. Nothing already
downloaded is fetched again:

```bash
.venv/bin/python -m scraper fetch --snapshot-id 20261108T170812Z
```

### Stage 2: parse (offline)

Reads the saved pages and writes the Parquet and CSV files. It needs no internet, so you can re-run it as
often as you like after changing the parser.

```bash
.venv/bin/python -m scraper parse
```

To parse only one snapshot (repeat the flag for several), add `--snapshot-id <ID>`.

### Stage 3: quality report

```bash
.venv/bin/python -m scraper report
```

### Other commands

| Command | What it does |
|---|---|
| `python -m scraper status` | Progress of every snapshot (how many pages are done, pending or failed) |
| `python -m scraper prune --snapshot-id ID --dry-run` | After **removing** a model from `config.yaml` mid-snapshot: shows (or, without `--dry-run`, deletes) its *not-yet-downloaded* queue entries. Downloaded pages are never deleted. |
| `python -m scraper --help` | All options |

Logs go to the console and to `logs/scraper.log`, with counts at each step.

---

## How it works

```
                 STAGE 1: FETCH (network, slow, resumable)               STAGE 2: PARSE (offline, fast)
 config.yaml ─►  search pages ──► discover ad URLs ──► ad pages      ─►  raw pages ──► clean ──► listings.parquet
                 (per model,      (skip featured,      (one request       (gzip)        │          listings.csv
                  per seller)      fill the quota)      each)                           └──► quality_report.md
                         │                                │
                         └──────── data/state.sqlite ─────┘  (what's queued / done / failed)
```

### Stage 1: fetch

First, one new-car pricelist page per brand (cheap: 12 requests). Then, for each model in `config.yaml`:

1. **Read the counts.** Page 1 of the unfiltered search shows how many ads are from private sellers and
   from dealers (e.g. Corolla: 8,550 vs 808).
2. **Split the cap in proportion.** 300 × 8,550 / 9,358 ≈ 274 private and 26 dealer, so the sample's seller
   mix matches the market.
3. **Walk the results pages separately** for the private filter (`seller_1`) and the dealer filter
   (`seller_2`). This is the only reliable way to learn `seller_type`, because the ad page itself hides it.
   Featured ads are skipped (see below). A walk stops when its quota is full, results run out, or 3 pages in
   a row add nothing new.
4. **Top up.** If one seller type runs short (dealer pages often do), the other fills the gap, so the model
   still reaches 300 when that many ads exist.
5. **Download each ad page once.**

Every downloaded page is saved, gzipped, under `data/raw/pakwheels/<snapshot_id>/`, and recorded in
`data/state.sqlite`. The state table has one row per (snapshot, URL) with its status (`pending` / `done` /
`failed`), HTTP code, timestamp and file path. This is what makes runs resumable and guarantees **no URL is
fetched twice within a snapshot**.

### Stage 2: parse

For each downloaded ad page, values are read in this order:

1. **JSON-LD:** the structured `schema.org/Product` block PakWheels includes for search engines. It is typed
   and the least likely to change when the site is redesigned. The page also contains JSON-LD for *similar
   ads*, so the parser picks the block whose `offers.url` matches this ad's ID.
2. **`data-*` attributes:** variant, make and model, city, and the "managed by PakWheels" flag.
3. **Visible HTML:** the spec table, the year/mileage/fuel/transmission strip, the feature list, the location
   line, the seller's description, and the inspection widget.

The search pages add `seller_type`, the relative "Updated X ago" text, and the featured status. Cleaning
functions in `scraper/cleaning.py` turn text into numbers ("37.5 lacs" → 3,750,000; "1 crore 25 lac" →
12,500,000; "130,000 km" → 130000; "Updated 3 days ago" → a date in Pakistan time). Rows are de-duplicated
on (`source`, `snapshot_id`, `listing_id`).

---

## Configuration

Everything you'd want to change lives in [`config.yaml`](config.yaml), and each setting is commented there.
`scraper/config.py` checks the file at startup, so a mistake fails immediately rather than three hours into a
run. The main settings:

| Setting | Current | Meaning |
|---|---|---|
| `models` | 30 models | URL slugs from PakWheels (e.g. `mk_toyota/md_corolla`) |
| `cities` | `[]` (whole country) | Or e.g. `[lahore, karachi]`; the cap then applies per model **per city** |
| `max_listings_per_model` | 300 | Cap per model |
| `seller_split` | `proportional` | Or `equal` / `private_only` |
| `skip_featured` | `true` | Ignore paid "featured" ads during discovery |
| `backfill_shortfall` | `true` | Let one seller type fill the other's shortfall |
| `delay_seconds` | 1–2 | Random pause between requests. Values below 1 s are refused. |
| `http.user_agent` | an honest project name | **Must not contain `python-requests`**: PakWheels returns 403 for that |
| `quality.*` | see file | Thresholds for the quality flags |

---

## Design decisions

**Two stages, raw pages kept.** Downloading is slow and costs the site something. Parsing is fast and
happens on your own machine. Keeping the raw HTML means a parser bug only needs a re-parse, which takes about
4 minutes and makes no requests, instead of a re-crawl. This paid off: the Phase 2 review found that "Call
for price" ads have no JSON-LD. The fix was a parser change and a re-parse.

**SQLite for state.** A single file with no server, and it survives crashes. With `INSERT OR IGNORE` on a
`(snapshot_id, url)` key, "never fetch the same URL twice" is enforced by the database rather than by careful
code.

**Snapshots.** Each run gets an ID (its UTC start time). Running the scraper again next month creates a new
snapshot next to the old one, which enables price-over-time analysis later. Duplicates are removed only
*within* a snapshot.

**Polite by default.**
- One request at a time, with a random 1–2 s pause. That's at most about one request per second; the delay
  was 3–6 s during testing and was lowered once the run had proved stable. `robots.txt` sets no crawl delay
  and allows search pages and ad pages.
- **The scraper slows itself down when the site struggles.** On a 429 or 5xx response, or a timeout, the
  pause doubles (up to 8×), then eases back by 10% per normal response. It also honours `Retry-After`.
- **It stops itself when blocked:** 3 refusals (403/429) in a row end the run instead of hammering the site.
- An honest User-Agent that names the project.
- A lock file ensures only one fetch runs at a time. Two runs at once would double the load and over-fill
  quotas (this happened once during development, hence the lock).

**Skip featured ads.** Every results page starts with about 12 paid "featured" ads, and they repeat on every
page. Counting them would make paid ads about a third of the sample, far above their real share. They are
skipped during discovery and the next regular ads are taken instead.

**Proportional seller split, then top up.** Dealers post about 13% of these models' ads, but on dealer results pages
about 85% of cards are featured. So dealer regular ads run out early. A strict market split would leave many
models short of 300, so the gap is filled with private ads. The trade-off is documented under
[Known limitations](#known-limitations), and you can turn it off (`backfill_shortfall: false`).

**Flag, don't delete.** A Civic with 1 km on the clock might be a typo or a new car. That's a judgement for
the analysis, not for the scraper. Suspicious rows stay in the data with `quality_flags` explaining why.

**Never guess.** If a field isn't on the page, it's null. If the JSON-LD price and our own parse of the price
text disagree, we keep the JSON-LD value and set `price_flag = text_json_mismatch`, rather than silently
picking one. If an ad shows up under *both* seller filters, `seller_type` is left null.

**Exact arithmetic for prices.** "37.5 lacs" is parsed with `Decimal` rather than floats, so it is exactly
3,750,000 and never 3,749,999.9999.

**Nullable column types.** pandas `Int64` and `boolean` keep "missing" distinct from `0` and `False`.

**Tests without the network.** All tests run against real pages saved in `tests/fixtures/`, so they are
fast, repeatable, and never touch PakWheels.

---

## Data quality

`python -m scraper report` writes [`reports/quality_report.md`](reports/quality_report.md) with row counts per
model and seller type, % missing per field, distributions of price, mileage and year, median price per model,
and every flag.

### Flags

`quality_flags` (thresholds in `config.yaml`):

| Flag | Rule | Rows in the current snapshot |
|---|---|---|
| `mileage_below_min` | mileage < 100 km | 512. **465 of them are 2025–26 cars**, mostly brand new (see tips below). About 47 are older cars with placeholders like "1 km". |
| `possible_repost` | same model, year, mileage, price and city under different ad IDs | 135 |
| `mileage_above_max` | mileage > 500,000 km | 25, including junk values like 999,998 |
| `missing_core_fields` | make, model or year is missing | 1 (an ad that expired mid-run) |
| `price_below_min` / `price_above_max` | price < PKR 300,000 or > 150,000,000 | 0 |
| `year_in_future` | model year > scrape year + 1 | 0 |

`price_flag`: `call_for_price` (83 rows; the seller shows no price), `missing` (1), `text_json_mismatch`
and `suspicious` (0 in the current snapshot).

### Missing values worth knowing about

- `inspection_score` is 99% missing: only 59 ads have a PakWheels inspection report.
- `area` is 30% missing: many sellers give only a city.
- `variant` and `body_type` are 4% missing: some older ads have none.
- `price_pkr` is 1% missing: the "Call for price" ads.
- `condition` is always `used`, because this is the used-car section. It carries no information but is kept
  for completeness.
- `registered_city` is sometimes a province ("Punjab"). It is kept exactly as the seller entered it.

---

## Known limitations

Read these before drawing conclusions from the data.

1. **Asking price ≠ sale price.** These are what sellers *ask*. Final prices after negotiation are usually
   lower, and we never see them. Overpriced ads also stay up longer, so they are over-represented at any
   moment.
2. **Snapshot bias.** A snapshot is the set of ads live on one day, not a random sample of cars sold. Cars
   that sell quickly (well-priced, popular) are under-represented, and slow sellers are over-represented.
3. **Freshness bias.** `robots.txt` disallows changing the sort order, so we take each model's results in the
   site's default order: most recently updated first. The sample is the *freshest* ~300 ads per model, not a
   random 300.
4. **Dealer reposts and bumps.** Dealers re-post or "bump" the same car to stay at the top. `possible_repost`
   catches exact duplicates. Re-posts with a slightly changed price or mileage won't be caught.
5. **Dealers are under-represented, most of all for premium and SUV models.** Across the 30 models, 13.3% of
   all ads on the site are from dealers, but only 10.9% of our sample. Most dealer ads are paid "featured"
   ads, which we skip, and the top-up fills the gap with private ads. The gap is small for mass-market cars
   (Corolla: 9% market vs 9% sample) but large for premium ones: Land Cruiser 44% vs 23%, Tank 500 37% vs 10%,
   Corolla Cross 29% vs 5%. Check `seller_type` before comparing seller groups, and don't read the sample's
   seller mix as the market's.
6. **No featured or managed ads.** Skipping featured ads also removes "Managed by PakWheels" ads (they are
   always featured), and anything that applies only to paid ads. `is_featured` is true on only 6 rows: ads that
   became featured between discovery and download.
7. **Seller-entered data.** Mileage, year and variant are typed by sellers. There are obvious typos
   (1,000,000 km), placeholders (1 km), and probably some quiet errors that no flag can catch.
8. **Used listings span all generations.** "Toyota Corolla" includes 2005 Corollas. Prado, Land Cruiser
   and Mercedes ads are mostly older imported generations, not the car sold new today.
9. **Some models are thin.** Tank 500 (88), KIA Sorento (98) and Jetour T2 (103) are new to Pakistan and have
   few used ads. Statistics for them are noisy.
10. **The site can change.** If PakWheels changes its HTML, the parser may start returning nulls. The
    quality report's "% missing" table is the early warning, and the tests will fail on any re-saved fixture
    that no longer parses.
11. **macOS/Linux only**, because of the `fcntl` run lock.

---

## Tips for the depreciation analysis

- **Separate "zero-meter" cars.** Ads with `model_year >= 2025`, `registered_city == "unregistered"` and very
  low mileage are mostly new cars being resold, often *above* the factory price to skip the dealer waiting
  list (locally called "own money" or "premium"). That is interesting in itself, but it isn't depreciation.
- **Treat older "1 km" ads as unknown mileage.** Placeholders on 10-year-old cars are not real readings.
- **"% of today's new price" is not "% of what the owner paid".** New-car prices in Pakistan have risen
  steeply (rupee devaluation, taxes), so a 2019 car is compared with a 2026 sticker price. A 2019 Corolla
  asking 77% of today's cheapest new Corolla has lost far *more* than 23% in real terms. Read the ratio as
  "value relative to replacement cost". To measure loss against the original purchase price you'd need
  historical new prices, which this project doesn't collect.
- **Match the variant, not just the model.** The top variant of a model can cost much more than the
  base one: Corolla +27%, Fortuner +65%, E-Class +76% (PKR 57.5M vs 101.5M). Comparing every used ad with the *cheapest* new variant makes cars look like they gain
  value. The median 2026 Corolla asks 128% of the base Altis X Manual, partly because most ads are higher
  trims. Variant names don't match exactly between the two sources ("Altis X Automatic 1.6" in used ads vs
  "Altis 1.6 X CVT-i" on the pricelist), so you'll need a small manual mapping or fuzzy matching.
- **Compare like with like.** Only the current generation has a meaningful new price. Prado, Land Cruiser
  and Mercedes used ads are mostly older imported generations.
- **Ex-factory ≠ on-road.** The pricelist shows the ex-factory price. Buyers also pay registration, taxes
  and freight, and often a dealer "premium". So a used car's true discount against new is larger than the
  ratio suggests.
- **Check the price dates.** `price_updated_date` is missing for 18 of the 87 tracked variants. The
  Mercedes C-Class price (PKR 6.8M, undated) is almost certainly stale, so leave it out.
- **Use medians, not means.** Prices are right-skewed, and a few typos can drag a mean a long way.
- **Mind the body types.** Suzuki Every is a microvan and Toyota Hilux is a pickup. Drop them if you want
  "cars" only.

---

## Tests

```bash
.venv/bin/python -m pytest
```

133 tests run in about 3 seconds, with no network. They cover:

- **cleaning functions:** prices in lacs, crore and compound forms; mileage in km and miles; engine size;
  relative and absolute dates; contact-info stripping; registered city.
- **search-page, ad-page and pricelist parsing:** against 15 real saved pages, including private, dealer,
  managed, inspected, imported, expired, "Call for price", an ad that expired mid-run, and two brand
  pricelists (one with a multi-word make and an undated price).
- **the fetcher:** run with a fake HTTP client, covering quota split, featured skipping, the empty-page stop,
  the top-up, resuming without new requests, failed pages being recorded, the run lock, and the adaptive
  slow-down.
- **the full pipeline** (listings and new prices) **and quality flags,** end to end, plus the one-time
  upgrade of state databases created before pricelists existed.

---

## Project structure

```
pakwheels-scraper/
├── config.yaml              # what to scrape and how politely (start here)
├── requirements.txt
├── scraper/
│   ├── __main__.py          # CLI: fetch / parse / report / status / prune
│   ├── config.py            # loads + validates config.yaml
│   ├── fetch.py             # stage 1: polite HTTP client, discovery, downloading
│   ├── state.py             # SQLite state table (resumability)
│   ├── parse_search.py      # results page -> ad cards
│   ├── parse_listing.py     # ad page -> one dict of fields
│   ├── parse_pricelist.py   # brand pricelist -> one dict per new-car variant
│   ├── cleaning.py          # text -> numbers/dates (unit-tested)
│   ├── pipeline.py          # stage 2: raw pages -> listings + new_prices (Parquet/CSV)
│   ├── quality.py           # flags + quality_report.md
│   └── logging_setup.py
├── tests/                   # pytest; fixtures/ = saved real pages (gzipped)
├── docs/
│   ├── recon_report.md      # Phase 0: how the site works, robots.txt, field map
│   └── model_selection.md   # how the 30 models were picked, variants + new prices
├── reports/
│   └── quality_report.md    # generated by `python -m scraper report`
└── data/  logs/             # created at run time, git-ignored, never committed
    ├── raw/pakwheels/<snapshot_id>/{search,listings,pricelist}/*.html.gz
    ├── processed/listings.parquet/.csv, new_prices.parquet/.csv
    └── state.sqlite
```

---

## Data use and ethics

- **Raw data is not to be republished.** The pages under `data/` are PakWheels' content, and the descriptions
  are written by private individuals. They are git-ignored and stay on the machine that ran the scraper.
  Publish *analysis* (aggregates, charts, findings), not the dataset.
- The few pages in `tests/fixtures/` are kept only so the parser can be tested. This repository is private.
- The scraper follows `robots.txt`, identifies itself honestly, runs one request at a time, slows down or
  stops when the site pushes back, and never touches personal-contact endpoints.
- This is a personal, non-commercial portfolio project and is not affiliated with PakWheels.
