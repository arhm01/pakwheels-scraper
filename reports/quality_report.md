# Data quality report

_Generated 2026-11-08 22:42 UTC from `data/processed/listings.parquet`._

## Overview

- Rows: **7,361**
- Snapshots: 20261108T170812Z
- Active listings: 7,349 / inactive (expired/sold): 12

## Rows per snapshot

With `only_new_ads`, each snapshot adds only ads not collected before.

| snapshot_id | rows | possible_reposts |
|---|---|---|
| 20261108T170812Z | 7,361 | 77 |

## Rows per source and model

| source | make | model | rows |
|---|---|---|---|
| pakwheels | MG | HS | 300 |
| pakwheels | Hyundai | Tucson | 300 |
| pakwheels | Suzuki | Every | 300 |
| pakwheels | Suzuki | Swift | 300 |
| pakwheels | Toyota | Corolla | 300 |
| pakwheels | Toyota | Fortuner | 300 |
| pakwheels | Toyota | Hilux | 300 |
| pakwheels | Jaecoo | J5 | 300 |
| pakwheels | Toyota | Land Cruiser | 300 |
| pakwheels | Suzuki | Alto | 300 |
| pakwheels | Toyota | Prado | 300 |
| pakwheels | Honda | Civic | 300 |
| pakwheels | Honda | City | 300 |
| pakwheels | Toyota | Yaris | 300 |
| pakwheels | Haval | H6 | 300 |
| pakwheels | Changan | Oshan X7 | 300 |
| pakwheels | Suzuki | Cultus | 300 |
| pakwheels | Changan | Alsvin | 285 |
| pakwheels | Changan | Karvaan | 279 |
| pakwheels | Hyundai | Elantra | 267 |
| pakwheels | Hyundai | Sonata | 206 |
| pakwheels | KIA | Stonic | 198 |
| pakwheels | Mercedes Benz | C Class | 177 |
| pakwheels | Haval | Jolion | 154 |
| pakwheels | Mercedes Benz | E Class | 147 |
| pakwheels | Toyota | Corolla Cross | 131 |
| pakwheels | Jaecoo | J7 | 118 |
| pakwheels | Jetour | T2 | 105 |
| pakwheels | KIA | Sorento | 101 |
| pakwheels | Tank | 500 | 92 |
| pakwheels |  |  | 1 |

## Rows per seller type

| seller_type | rows |
|---|---|
| private | 6,558 |
| dealer | 803 |

## Missing values per field

Fields that are legitimately optional (area, inspection_score, variant on old ads) are expected to have gaps. `price_flag`, `quality_flags` and `repost_of` are left out: for them, empty means "no problem found".

| field | % missing |
|---|---|
| inspection_score | 99.2 |
| area | 30.4 |
| variant | 4.4 |
| body_type | 4.4 |
| features | 2.4 |
| price_pkr | 1.1 |

## Distributions

**Price (PKR)**

| count | min | p5 | p25 | median | p75 | p95 | max |
|---|---|---|---|---|---|---|---|
| 7,277 | 320,000 | 1,489,000 | 3,100,000 | 5,600,000 | 8,450,000 | 17,080,000 | 89,000,000 |

**Mileage (km)**

| count | min | p5 | p25 | median | p75 | p95 | max |
|---|---|---|---|---|---|---|---|
| 7,360 | 1 | 20 | 20,000 | 59,000 | 104,000 | 200,000 | 1,000,000 |

**Model year**

| count | min | p5 | p25 | median | p75 | p95 | max |
|---|---|---|---|---|---|---|---|
| 7360 | 1967 | 2001 | 2014 | 2021 | 2024 | 2026 | 2026 |

**Median asking price by model (PKR)**

| make | model | count | median |
|---|---|---|---|
| Tank | 500 | 88 | 22,300,000 |
| Jetour | T2 | 103 | 13,300,000 |
| Toyota | Fortuner | 297 | 13,100,000 |
| Toyota | Land Cruiser | 280 | 10,250,000 |
| Toyota | Prado | 293 | 9,900,000 |
| Jaecoo | J7 | 116 | 9,800,000 |
| Haval | H6 | 292 | 9,350,000 |
| Toyota | Hilux | 295 | 8,900,000 |
| Toyota | Corolla Cross | 131 | 8,700,000 |
| Hyundai | Sonata | 204 | 8,600,000 |
| Haval | Jolion | 151 | 7,900,000 |
| Jaecoo | J5 | 298 | 7,850,000 |
| Changan | Oshan X7 | 295 | 7,460,000 |
| KIA | Sorento | 98 | 7,437,500 |
| Hyundai | Tucson | 300 | 7,200,000 |
| MG | HS | 299 | 5,900,000 |
| Hyundai | Elantra | 267 | 5,800,000 |
| Mercedes Benz | E Class | 145 | 5,500,000 |
| KIA | Stonic | 196 | 5,200,000 |
| Mercedes Benz | C Class | 173 | 5,000,000 |
| Toyota | Yaris | 296 | 4,449,500 |
| Toyota | Corolla | 299 | 3,650,000 |
| Changan | Alsvin | 285 | 3,585,000 |
| Honda | Civic | 300 | 3,250,000 |
| Honda | City | 300 | 3,225,000 |
| Suzuki | Swift | 300 | 2,490,000 |
| Suzuki | Alto | 299 | 2,375,000 |
| Changan | Karvaan | 279 | 2,300,000 |
| Suzuki | Every | 298 | 2,100,000 |
| Suzuki | Cultus | 300 | 1,307,500 |

**Listings per model year (5-year buckets)**

| years | rows |
|---|---|
| 1965-1969 | 1 |
| 1970-1974 | 1 |
| 1975-1979 | 4 |
| 1980-1984 | 17 |
| 1985-1989 | 40 |
| 1990-1994 | 93 |
| 1995-1999 | 165 |
| 2000-2004 | 243 |
| 2005-2009 | 570 |
| 2010-2014 | 726 |
| 2015-2019 | 782 |
| 2020-2024 | 2,922 |
| 2025-2029 | 1,796 |

## Flagged rows (kept in the data, not deleted)

Thresholds: price < 300,000 or > 150,000,000 PKR; mileage < 100 or > 500,000 km; model year > scrape year + 1; possible_repost = same make/model/variant/year/mileage/colour/registration/city as an EARLIER ad with a different id (any snapshot; price ignored); `repost_of` names that ad.

| flag | rows |
|---|---|
| mileage_below_min | 512 |
| possible_repost | 77 |
| mileage_above_max | 25 |
| missing_core_fields | 1 |

**price_flag values**

| price_flag | rows |
|---|---|
| call_for_price | 83 |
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
