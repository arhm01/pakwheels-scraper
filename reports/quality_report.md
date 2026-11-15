# Data quality report

_Generated 2026-11-15 00:04 UTC from `data/processed/listings.parquet`._

## Overview

- Rows: **11,311**
- Snapshots: 20261108T170812Z, 20261114T234919Z
- Active listings: 11,299 / inactive (expired/sold): 12

## Rows per snapshot

With `only_new_ads`, each snapshot adds only ads not collected before.

| snapshot_id | rows | possible_reposts |
|---|---|---|
| 20261108T170812Z | 7,361 | 77 |
| 20261114T234919Z | 3,950 | 66 |

## Rows per source and model

| source | make | model | rows |
|---|---|---|---|
| pakwheels | MG | HS | 600 |
| pakwheels | Suzuki | Alto | 600 |
| pakwheels | Toyota | Yaris | 600 |
| pakwheels | Honda | City | 600 |
| pakwheels | Honda | Civic | 600 |
| pakwheels | Toyota | Corolla | 600 |
| pakwheels | Suzuki | Swift | 600 |
| pakwheels | Suzuki | Cultus | 600 |
| pakwheels | Toyota | Fortuner | 580 |
| pakwheels | Haval | H6 | 424 |
| pakwheels | Toyota | Hilux | 419 |
| pakwheels | Changan | Oshan X7 | 407 |
| pakwheels | Hyundai | Tucson | 395 |
| pakwheels | Toyota | Land Cruiser | 390 |
| pakwheels | Toyota | Prado | 383 |
| pakwheels | Jaecoo | J5 | 381 |
| pakwheels | Changan | Alsvin | 372 |
| pakwheels | Suzuki | Every | 366 |
| pakwheels | Changan | Karvaan | 346 |
| pakwheels | Hyundai | Elantra | 345 |
| pakwheels | Hyundai | Sonata | 245 |
| pakwheels | KIA | Stonic | 237 |
| pakwheels | Mercedes Benz | C Class | 206 |
| pakwheels | Mercedes Benz | E Class | 187 |
| pakwheels | Haval | Jolion | 183 |
| pakwheels | Toyota | Corolla Cross | 154 |
| pakwheels | Jetour | T2 | 134 |
| pakwheels | Jaecoo | J7 | 133 |
| pakwheels | KIA | Sorento | 115 |
| pakwheels | Tank | 500 | 108 |
| pakwheels |  |  | 1 |

## Rows per seller type

| seller_type | rows |
|---|---|
| private | 10,084 |
| dealer | 1,227 |

## Missing values per field

Fields that are legitimately optional (area, inspection_score, variant on old ads) are expected to have gaps. `price_flag`, `quality_flags` and `repost_of` are left out: for them, empty means "no problem found".

| field | % missing |
|---|---|
| inspection_score | 99.2 |
| area | 29.5 |
| variant | 4.0 |
| body_type | 4.0 |
| features | 2.1 |
| price_pkr | 1.0 |

## Distributions

**Price (PKR)**

| count | min | p5 | p25 | median | p75 | p95 | max |
|---|---|---|---|---|---|---|---|
| 11,197 | 320,000 | 1,319,000 | 2,915,000 | 5,100,000 | 8,150,000 | 16,300,000 | 89,000,000 |

**Mileage (km)**

| count | min | p5 | p25 | median | p75 | p95 | max |
|---|---|---|---|---|---|---|---|
| 11,310 | 1 | 30 | 23,500 | 62,650 | 107,369 | 200,000 | 1,000,000 |

**Model year**

| count | min | p5 | p25 | median | p75 | p95 | max |
|---|---|---|---|---|---|---|---|
| 11310 | 1967 | 2002 | 2014 | 2021 | 2024 | 2026 | 2026 |

**Median asking price by model (PKR)**

| make | model | count | median |
|---|---|---|---|
| Tank | 500 | 104 | 22,100,000 |
| Toyota | Fortuner | 573 | 13,250,000 |
| Jetour | T2 | 131 | 13,250,000 |
| Toyota | Land Cruiser | 361 | 11,200,000 |
| Jaecoo | J7 | 131 | 9,800,000 |
| Toyota | Prado | 376 | 9,800,000 |
| Haval | H6 | 415 | 9,300,000 |
| Toyota | Hilux | 411 | 8,900,000 |
| Toyota | Corolla Cross | 154 | 8,670,000 |
| Hyundai | Sonata | 243 | 8,550,000 |
| Haval | Jolion | 179 | 7,890,000 |
| Jaecoo | J5 | 379 | 7,850,000 |
| Changan | Oshan X7 | 402 | 7,575,000 |
| KIA | Sorento | 111 | 7,475,000 |
| Hyundai | Tucson | 395 | 7,200,000 |
| MG | HS | 598 | 5,950,004 |
| Hyundai | Elantra | 345 | 5,950,000 |
| Mercedes Benz | E Class | 180 | 5,500,000 |
| KIA | Stonic | 235 | 5,200,000 |
| Mercedes Benz | C Class | 200 | 4,950,000 |
| Toyota | Yaris | 596 | 4,400,000 |
| Toyota | Corolla | 599 | 3,600,000 |
| Changan | Alsvin | 372 | 3,592,500 |
| Honda | Civic | 600 | 3,352,500 |
| Honda | City | 600 | 3,250,000 |
| Suzuki | Swift | 600 | 2,577,500 |
| Suzuki | Alto | 598 | 2,490,000 |
| Changan | Karvaan | 346 | 2,285,000 |
| Suzuki | Every | 363 | 2,200,000 |
| Suzuki | Cultus | 600 | 1,385,000 |

**Listings per model year (5-year buckets)**

| years | rows |
|---|---|
| 1965-1969 | 1 |
| 1970-1974 | 1 |
| 1975-1979 | 5 |
| 1980-1984 | 27 |
| 1985-1989 | 55 |
| 1990-1994 | 112 |
| 1995-1999 | 224 |
| 2000-2004 | 387 |
| 2005-2009 | 930 |
| 2010-2014 | 1,185 |
| 2015-2019 | 1,398 |
| 2020-2024 | 4,459 |
| 2025-2029 | 2,526 |

## Flagged rows (kept in the data, not deleted)

Thresholds: price < 300,000 or > 150,000,000 PKR; mileage < 100 or > 500,000 km; model year > scrape year + 1; possible_repost = same make/model/variant/year/mileage/colour/registration/city as an EARLIER ad with a different id (any snapshot; price ignored); `repost_of` names that ad.

| flag | rows |
|---|---|
| mileage_below_min | 695 |
| possible_repost | 143 |
| mileage_above_max | 40 |
| missing_core_fields | 1 |

**price_flag values**

| price_flag | rows |
|---|---|
| call_for_price | 113 |
| missing | 1 |

**Examples (first 15)**

| listing_id | make | model | model_year | mileage_km | price_pkr | city | quality_flags | repost_of |
|---|---|---|---|---|---|---|---|---|
| 12227963 | Toyota | Corolla | 2005 | 999,998 | 1,400,000 | Islamabad | mileage_above_max |  |
| 12227613 | Toyota | Corolla | 2013 | 1 | 3,100,000 | Peshawar | mileage_below_min |  |
| 12227486 | Toyota | Corolla | 2009 | 1,000,000 | 2,400,000 | Karachi | mileage_above_max |  |
| 12227279 | Toyota | Corolla | 2006 | 595,603 | 1,800,000 | Rawalpindi | mileage_above_max |  |
| 12227226 | Toyota | Corolla | 2022 | 1 | 6,500,000 | Islamabad | mileage_below_min |  |
| 12226124 | Toyota | Corolla | 2004 | 560,000 | 2,200,000 | Sargodha | mileage_above_max |  |
| 12213424 | Toyota | Corolla | 2026 | 2 | 8,225,000 | Karachi | mileage_below_min |  |
| 12227793 | Honda | Civic | 2003 | 1 | 1,925,000 | Lahore | mileage_below_min |  |
| 12226585 | Honda | Civic | 1996 | 1 | 1,100,000 | Sumandari | mileage_below_min |  |
| 12225727 | Honda | Civic | 2011 | 1 | 2,300,000 | Bahawalpur | mileage_below_min |  |
| 12225368 | Honda | Civic | 2022 | 620,000 | 6,550,000 | Hyderabad | mileage_above_max |  |
| 12226282 | Honda | City | 2018 | 1 | 3,990,000 | Rawalpindi | mileage_below_min |  |
| 12226285 | Honda | City | 2006 | 1 | 1,900,000 | Sahiwal | mileage_below_min |  |
| 12225856 | Honda | City | 2025 | 1 | 4,680,000 | Lahore | mileage_below_min |  |
| 12221023 | Honda | City | 2006 | 1 | 1,940,000 | Lahore | mileage_below_min |  |
