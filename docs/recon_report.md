# Phase 0 — PakWheels Reconnaissance Report

_Date of recon: 2026-11-08. ~15 requests made by hand, 4 s apart._

## 1. Ground rules (robots.txt)

`https://www.pakwheels.com/robots.txt` **allows** for general crawlers (`User-agent: *`):

- search result pages: `/used-cars/search/-/...`
- listing detail pages: `/used-cars/<slug>-<id>`

It **disallows** things we must never touch:

| Disallowed | Why it matters to us |
|---|---|
| `/*?*sortby=*` | We cannot choose a sort order, so we keep the site's default sort (most recently updated first). |
| `*/seller_contact_info`, `*/increment_phone_count` | Phone-number endpoints. We never call them (we don't want seller identity anyway). |
| `/dealer/` | Dealer profile pages. Not needed. |
| `/*.json$`, `/recent-ads/` | Not used. |

No `Crawl-delay` is declared, but we will still use a randomized 3–6 s delay and a single connection.

## 2. Search results pages

**Server-rendered HTML.** A plain `curl` with a browser User-Agent returns the full page (HTTP 200, ~500–650 KB). No JavaScript needed.

**URL pattern.** Filters are path segments, pagination is a query parameter:

```
https://www.pakwheels.com/used-cars/search/-/mk_toyota/md_corolla/                 # make + model
https://www.pakwheels.com/used-cars/search/-/mk_toyota/md_corolla/ct_lahore/       # + city
https://www.pakwheels.com/used-cars/search/-/mk_toyota/md_corolla/seller_1/        # individuals only
https://www.pakwheels.com/used-cars/search/-/mk_toyota/md_corolla/seller_2/        # dealers only
https://www.pakwheels.com/used-cars/search/-/mk_toyota/md_corolla/?page=2          # page 2
```

Other filter prefixes seen: `assembly_local|imported`, `tr_automatic|manual`, `eg_petrol|hybrid|...`,
`cl_<color>`, `bt_<body>`, `rg_<registration city>`, `pv_<province>`, `cert_pakwheels-inspected`.

**Volume.** Toyota Corolla alone: ~9,358 active ads (8,550 individuals + 808 dealers), 375 pages.

**Each page** has ~25 organic cards plus injected *featured* ads (30–36 `<li class="classified-listing">` total).
Each card has `data-listing-id`, the detail URL, title, price text ("PKR 37.5 lacs"), city, year, mileage,
fuel, cc, transmission, "Updated 5 minutes ago", a `featured-listing` / `managed-pw` CSS class, and a
`data-galleryinfo` JSON list of images (gives `image_count`).

**Gotcha: featured ads repeat across pages.** 5 of page 1's IDs reappeared on page 2. So de-duplication on
`listing_id` is necessary even inside one search.

**Search-page JSON-LD is useless** (only YouTube `VideoObject`s and an `FAQPage`).

## 3. Listing detail pages

Checked in the order you asked:

1. **JSON-LD — yes, and it's good.** A `schema.org/Product` block with `brand`, `model`, `modelDate` (year),
   `fuelType`, `vehicleTransmission`, `color`, `bodyType`, `vehicleEngine.engineDisplacement`,
   `mileageFromOdometer`, `description` (seller text), `offers.price` (integer PKR) and
   `offers.availability` (`InStock` / `SoldOut`).
   **Gotcha:** the page also contains Product blocks for ~5 "similar ads". The right block is the one whose
   `offers.url` ends in this ad's ID — never just "the first one".
2. **Embedded JSON state (`__NEXT_DATA__` etc.) — none.** It's a classic server-rendered Rails site.
   There are useful `data-*` attributes though, e.g. `data-item-category4="Altis Automatic 1.6"` (the
   variant) and `data-managed-by-pakwheels="true|false"`.
3. **Plain HTML** — needed for the rest:
   - Spec table `ul#scroll_car_detail`: Registered In, Color, Assembly, Engine Capacity, Body Type,
     Last Updated (absolute date, e.g. "Nov 08, 2026"), Ad Ref #.
   - Location line under `<h1>`: "E-11, Islamabad Islamabad" → area + city + province.
   - Features: `ul.car-feature-list` grouped into Exterior / Interior / etc.
   - Seller's Comments block (same text as the JSON-LD description, with `<br>`s).
   - Inspection widget `#scroll_carsure_report` with an overall rating, e.g. "7.8/10".
   - Price text "PKR 37.5 lacs" in `.price-box`.

**Expired / sold ads** still return HTTP 200 (old IDs even redirect to their canonical slug). They show a
`closed-ad-banner` ("This ad is no longer active") and JSON-LD `availability: SoldOut`. We'll record this as
`is_active = false` instead of treating it as an error. Useful later: an ad that disappears between weekly
snapshots is a rough "probably sold" signal.

**No phone numbers or seller names are in the HTML.** They sit behind the disallowed `seller_contact_info`
endpoint. We'll still strip phone numbers/emails from description text, since sellers sometimes type them in.

## 4. Field availability

| Target field | Available? | Where |
|---|---|---|
| listing_id | ✅ | URL suffix; `data-listing-id`; "Ad Ref #" |
| url | ✅ | card link / `offers.url` |
| price_raw | ✅ | `.price-box` text ("PKR 37.5 lacs") |
| price_pkr | ✅ | JSON-LD `offers.price` (cross-checked with our own parse of price_raw) |
| price_flag | ✅ (derived) | missing / call_for_price / suspicious. No "call for price" cards seen in the samples yet. |
| title | ✅ | `<h1>` |
| make, model | ✅ | JSON-LD `brand.name`, `model` |
| variant | ✅ | `data-item-category4` (e.g. "XLi VVTi") |
| model_year | ✅ | JSON-LD `modelDate` |
| mileage_km | ✅ | JSON-LD `mileageFromOdometer` ("130,000 km") |
| engine_capacity_cc | ✅ | spec table / JSON-LD ("1600 cc") |
| fuel_type | ✅ | JSON-LD |
| transmission | ✅ | JSON-LD |
| body_type | ⚠️ mostly | JSON-LD / spec table. Sometimes missing or "N/A" → null |
| color | ✅ | JSON-LD / spec table |
| assembly | ✅ | spec table ("Local" / "Imported") |
| registered_city | ✅ | spec table. "Un-Registered" → `unregistered`. **Sometimes a province** ("Punjab"), kept as shown. |
| condition | ⚠️ trivial | JSON-LD `itemCondition` is always "used" on this section. Recorded, but carries no information. |
| features | ✅ | `ul.car-feature-list` → JSON list |
| city | ✅ | card + location line |
| area | ⚠️ sometimes | location line; only when the seller entered it |
| posted_date | ❌ | Not shown anywhere. Only "last updated" exists. |
| last_updated | ✅ | spec table (absolute date) + card ("Updated 2 hours ago") |
| seller_type | ⚠️ indirect | **Not on the detail page** (hidden until you reveal the phone). Derived from which search filter found the ad: `seller_1` = private, `seller_2` = dealer. |
| is_featured | ✅ | card class `featured-listing` / ribbon on detail page |
| is_managed | ✅ | `data-managed-by-pakwheels="true"` / card class `managed-pw` |
| has_inspection_report | ✅ | presence of `#scroll_carsure_report` (+ bonus `inspection_score`) |
| image_count | ✅ | count of unique picture IDs (matches the card's gallery JSON) |
| description_text | ✅ | JSON-LD `description` / Seller's Comments → phones/emails stripped |
| **bonus:** is_active | ✅ | `closed-ad-banner` / `SoldOut` |

## 5. Recommended extraction approach

**Two-step crawl, then parse offline:**

1. **Search pages (discovery).** For each model, walk the result pages **separately for `seller_1` and
   `seller_2`**. That gives us every ad's URL plus a reliable `seller_type`, `is_featured` and the relative
   "Updated X ago". Stop when the per-model cap is reached or pages run out.
   - To avoid over-sampling dealers, split each model's cap in proportion to the counts shown in the filter
     sidebar (Corolla: 8,550 vs 808 → of 300 ads, ~274 private + ~26 dealer).
2. **Detail pages.** Fetch each discovered ad once per snapshot.

**Parsing priority per field: JSON-LD first → `data-*` attributes → HTML spec table.** When two sources
disagree (e.g. JSON-LD price vs our parse of the price text), keep the JSON-LD value and set a flag. We don't
silently pick one.

**Library choice:** `requests` + `BeautifulSoup(lxml)`. No browser automation needed, which keeps it fast,
cheap and polite.

**Request budget for a full run:** 10 models × 300 ads ≈ 3,000 detail pages + ~150–250 search pages
≈ 3,200 requests. At a 3–6 s random delay that's **~4–5 hours**. Resumable, so it can run over several sittings.

## 6. Known biases already visible

- **Default sort = most recently updated**, and we can't change it (robots.txt). So a capped sample is the
  *freshest* 300 ads per model, not a random 300. Dealers "bump" ads often, so they surface more.
- **Featured ads** are injected into every page, so they're over-represented unless we de-dup (we will).
- `registered_city` mixes cities and provinces.

## 7. Saved fixtures (`tests/fixtures/`, gzipped)

| File | Why it's included |
|---|---|
| `search_corolla_p1.html.gz` | normal search page with featured + managed cards |
| `search_corolla_dealers_p1.html.gz` | `seller_2` (dealer) filtered search |
| `search_mehran_p1.html.gz` | a second model, cheap/old cars |
| `ad_individual_corolla_12219231.html.gz` | baseline private-seller ad, area missing |
| `ad_dealer_corolla_12095027.html.gz` | dealer ad, has area ("E-11") |
| `ad_managed_corolla_12147205.html.gz` | "Managed by PakWheels" ad |
| `ad_inspected_civic_11841660.html.gz` | has inspection report (7.8/10) |
| `ad_mehran_12226667.html.gz` | 796 cc, small car |
| `ad_imported_sportage_12204748.html.gz` | imported, registered in a province ("Punjab") |
| `ad_expired_sunny_1000.html.gz` | expired ad: SoldOut, Un-Registered, body type N/A |
