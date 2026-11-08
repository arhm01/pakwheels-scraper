# Model selection: top 30 models currently sold new in Pakistan

_Recon date: 2026-11-08. Source: PakWheels new-car pricelists (`/new-cars/pricelist/<make>`) and used-car search counts._

## Method

1. **Currently sold new** = the model appears on PakWheels' official new-car pricelist for its brand, with an ex-factory price. 46 brand pricelists → **140 models, 294 variants**. Models only shown under "Discontinued / Imported" are excluded.
2. **Popularity** = number of active used listings on PakWheels (private + dealer), read from each model's used-search sidebar on 2026-11-08. This measures how common a model is in the second-hand market, not new-car sales.
3. Ranked by popularity, kept the top 30. The cutoff is clean: #30 KIA Sorento has 179 listings, #31 Deepal S05 has 169.
4. **Variants** = the versions on the current pricelist. Older trims that are no longer sold (e.g. Corolla GLi, Civic Oriel Turbo of older generations) are not counted, though they will appear in used listings.

Dropped from the original 10 because they are no longer sold new: **Suzuki Wagon R, Suzuki Mehran, Honda BR-V, KIA Sportage** (replaced by the Sportage L, rank 37).

## Caveats to keep in mind

- **Mercedes-Benz C-Class price looks wrong.** The pricelist shows one variant (C250 CDI 4MATIC) at PKR 6,800,000 with no update date. That is far too low for a new C-Class (the E-Class starts at PKR 57.5M), so the entry is probably stale. Treat it as "not reliably sold new" unless confirmed.
- **Interior-colour duplicates.** Corolla Altis Grande (Black vs Dark Chestnut interior) and Yaris ATIV X (Beige vs Black interior) are the same car in different trim colours. Counting each pair once gives **85** distinct trims instead of 87.
- **Used listings span all generations.** "Toyota Corolla" in the used market includes 2005 Corollas, and Prado / Land Cruiser / Mercedes listings are mostly older Japanese imports, not the generation sold new today. For depreciation analysis, compare used prices against the new price only for model years of the current generation, or match on variant.
- **Body types.** Suzuki Every is a microvan and Toyota Hilux is a pickup. Both are sold new from dealerships, so they qualify, but you may want them out of a "cars" analysis.

## Summary

| # | Model | Used listings | Current variants | New price range (PKR) |
|---|---|---|---|---|
| 1 | Toyota Corolla | 9,371 | 6 | 6,099,000 – 7,749,000 |
| 2 | Honda Civic | 7,593 | 3 | 8,499,000 – 10,100,000 |
| 3 | Honda City | 5,531 | 3 | 4,737,000 – 6,149,000 |
| 4 | Suzuki Cultus | 5,026 | 1 | 4,359,160 |
| 5 | Suzuki Alto | 3,913 | 3 | 2,994,861 – 3,326,446 |
| 6 | Suzuki Swift | 1,713 | 3 | 4,460,160 – 4,766,190 |
| 7 | Toyota Yaris | 1,300 | 6 | 4,649,000 – 6,049,000 |
| 8 | Haval H6 | 1,168 | 6 | 8,923,986 – 12,949,000 |
| 9 | Toyota Prado | 1,156 | 2 | 61,500,000 – 68,500,000 |
| 10 | Toyota Land Cruiser | 965 | 1 | 106,000,000 |
| 11 | Toyota Hilux | 925 | 6 | 11,379,000 – 15,839,000 |
| 12 | Toyota Fortuner | 865 | 5 | 12,435,000 – 20,499,000 |
| 13 | MG HS | 799 | 4 | 8,799,999 – 10,199,000 |
| 14 | Hyundai Tucson | 781 | 2 | 12,202,000 – 13,300,000 |
| 15 | Jaecoo J5 | 472 | 2 | 6,699,000 – 7,699,000 |
| 16 | Changan Oshan X7 | 470 | 4 | 7,949,000 – 8,550,000 |
| 17 | Hyundai Elantra | 394 | 1 | 10,761,000 |
| 18 | Suzuki Every | 366 | 1 | 2,965,200 |
| 19 | Changan Alsvin | 350 | 3 | 4,189,000 – 4,999,000 |
| 20 | Hyundai Sonata | 341 | 2 | 11,545,000 – 16,521,000 |
| 21 | Changan Karvaan | 296 | 2 | 2,949,000 – 3,249,000 |
| 22 | Mercedes-Benz E-Class | 286 | 2 | 57,520,000 – 101,500,000 |
| 23 | Mercedes-Benz C-Class | 279 | 1 | 6,800,000 |
| 24 | KIA Stonic | 254 | 2 | 5,499,000 – 5,899,000 |
| 25 | Haval Jolion | 221 | 2 | 7,796,106 – 9,116,216 |
| 26 | Toyota Corolla Cross | 203 | 4 | 7,235,000 – 9,729,000 |
| 27 | Jaecoo J7 | 186 | 1 | 9,999,000 |
| 28 | Tank 500 | 186 | 2 | 20,500,000 – 22,500,000 |
| 29 | Jetour T2 | 181 | 3 | 12,795,000 – 15,590,000 |
| 30 | KIA Sorento | 179 | 4 | 13,649,000 – 16,499,000 |
| | **Total** | | **87** | |

## Variants and ex-factory prices

`price updated` is the date PakWheels shows next to the price; blank means none shown (treat those prices with more caution).

### 1. Toyota Corolla  (`mk_toyota/md_corolla`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Corolla Altis X Manual 1.6 | 6,099,000 | 15-10-2026 |
| Toyota Corolla Altis 1.6 X CVT-i | 6,699,000 | 15-10-2026 |
| Toyota Corolla Altis X CVT-i 1.8 | 7,029,000 | 15-04-2026 |
| Toyota Corolla Altis 1.6 X CVT-i Special Edition | 7,339,000 | 15-04-2026 |
| Toyota Corolla Altis Grande X CVT-i 1.8 Black Interior | 7,709,000 | 15-04-2026 |
| Toyota Corolla Altis Grande X CVT-i 1.8 Dark Chestnut Interior | 7,749,000 | 22-10-2026 |

### 2. Honda Civic  (`mk_honda/md_civic`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Honda Civic Standard | 8,499,000 | 01-01-2026 |
| Honda Civic Oriel | 8,834,000 |  |
| Honda Civic RS | 10,100,000 |  |

### 3. Honda City  (`mk_honda/md_city`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Honda City 1.2L CVT | 4,737,000 |  |
| Honda City 1.5L ASPIRE CVT | 6,069,000 |  |
| Honda City 1.5L ASPIRE S CVT | 6,149,000 |  |

### 4. Suzuki Cultus  (`mk_suzuki/md_cultus`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Suzuki Cultus | 4,359,160 |  |

### 5. Suzuki Alto  (`mk_suzuki/md_alto`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Suzuki Alto VXR Upgraded | 2,994,861 | 23-10-2025 |
| Suzuki Alto VXR AGS Upgraded | 3,166,480 |  |
| Suzuki Alto VXL AGS Upgraded | 3,326,446 |  |

### 6. Suzuki Swift  (`mk_suzuki/md_swift`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Suzuki Swift GL Manual | 4,460,160 |  |
| Suzuki Swift GL CVT | 4,605,600 |  |
| Suzuki Swift GLX CVT | 4,766,190 |  |

### 7. Toyota Yaris  (`mk_toyota/md_yaris`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Yaris GLI MT 1.3 | 4,649,000 |  |
| Toyota Yaris GLI CVT 1.3 | 4,809,000 | 31-03-2026 |
| Toyota Yaris ATIV MT 1.3 | 4,829,000 |  |
| Toyota Yaris ATIV CVT 1.3 | 5,719,000 | 15-10-2026 |
| Toyota Yaris ATIV X CVT 1.5 Beige Interior | 5,999,000 | 15-10-2026 |
| Toyota Yaris ATIV X CVT 1.5 Black Interior | 6,049,000 | 13-05-2026 |

### 8. Haval H6  (`mk_haval/md_h6`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Haval H6 1.5T | 8,923,986 | 26-10-2026 |
| Haval H6 2.0T | 10,158,617 | 26-10-2026 |
| Haval H6 PHEV FWD | 10,849,000 | 07-09-2026 |
| Haval H6 HEV | 11,523,015 | 16-10-2026 |
| Haval H6 PHEV | 12,895,000 | 26-10-2026 |
| Haval H6 PHEV GT | 12,949,000 | 18-09-2026 |

### 9. Toyota Prado  (`mk_toyota/md_prado`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Prado TX 2.7L | 61,500,000 | 15-10-2026 |
| Toyota Prado VX 2.8L D | 68,500,000 | 15-10-2026 |

### 10. Toyota Land Cruiser  (`mk_toyota/md_land-cruiser`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Land Cruiser ZX Gasoline 3.5L | 106,000,000 | 15-10-2026 |

### 11. Toyota Hilux  (`mk_toyota/md_hilux`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Hilux E | 11,379,000 | 15-04-2026 |
| Toyota Hilux Revo G 2.8 | 12,329,000 | 15-04-2026 |
| Toyota Hilux Revo G Automatic 2.8 | 12,939,000 | 15-04-2026 |
| Toyota Hilux Revo V Automatic 2.8 | 14,279,000 | 15-04-2026 |
| Toyota Hilux Revo Rocco | 14,869,000 | 15-04-2026 |
| Toyota Hilux Revo GR-S | 15,839,000 | 15-04-2026 |

### 12. Toyota Fortuner  (`mk_toyota/md_fortuner`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Fortuner 2.7 G | 12,435,000 | 15-04-2026 |
| Toyota Fortuner 2.7 V | 14,935,000 | 15-04-2026 |
| Toyota Fortuner 2.8 Sigma 4 | 18,539,000 | 15-04-2026 |
| Toyota Fortuner Legender | 19,569,000 | 30-06-2026 |
| Toyota Fortuner GR-S | 20,499,000 | 15-04-2026 |

### 13. MG HS  (`mk_mg/md_hs--2`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| MG HS 1.5 Turbo | 8,799,999 | 04-09-2026 |
| MG HS PHEV | 9,499,000 | 24-06-2026 |
| MG HS Hybrid+ | 9,999,000 | 15-09-2026 |
| MG HS Super Hybrid | 10,199,000 | 25-04-2026 |

### 14. Hyundai Tucson  (`mk_hyundai/md_tucson`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Hyundai Tucson Hybrid Smart | 12,202,000 | 12-08-2026 |
| Hyundai Tucson Hybrid Signature | 13,300,000 | 12-08-2026 |

### 15. Jaecoo J5  (`mk_jaecoo/md_j5`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Jaecoo J5 Comfort | 6,699,000 | 15-09-2026 |
| Jaecoo J5 Premium | 7,699,000 | 15-09-2026 |

### 16. Changan Oshan X7  (`mk_changan/md_oshan-x7`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Changan Oshan X7 Comfort | 7,949,000 | 07-02-2026 |
| Changan Oshan X7 FutureSense | 8,099,000 | 08-07-2026 |
| Changan Oshan X7 FutureSense 7 Seat | 8,449,000 | 08-07-2026 |
| Changan Oshan X7 FutureSense 7 Seat Black Edition | 8,550,000 | 03-10-2026 |

### 17. Hyundai Elantra  (`mk_hyundai/md_elantra`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Hyundai Elantra | 10,761,000 | 12-08-2026 |

### 18. Suzuki Every  (`mk_suzuki/md_every`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Suzuki Every | 2,965,200 | 03-03-2026 |

### 19. Changan Alsvin  (`mk_changan/md_alsvin`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Changan Alsvin 1.3L MT Comfort | 4,189,000 | 23-06-2026 |
| Changan Alsvin 1.5L DCT Lumiere | 4,499,000 | 18-02-2026 |
| Changan Alsvin Black Edition | 4,999,000 | 23-06-2026 |

### 20. Hyundai Sonata  (`mk_hyundai/md_sonata`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Hyundai Sonata 2.5 | 11,545,000 |  |
| Hyundai Sonata N Line 2.5 Turbo | 16,521,000 |  |

### 21. Changan Karvaan  (`mk_changan/md_karvaan`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Changan Karvaan Comfort | 2,949,000 | 23-06-2026 |
| Changan Karvaan Plus 1.2 | 3,249,000 | 23-06-2026 |

### 22. Mercedes-Benz E-Class  (`mk_mercedes-benz/md_e-class`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Mercedes Benz E Class E200 | 57,520,000 | 14-07-2026 |
| Mercedes Benz E Class E 300 e | 101,500,000 | 29-01-2026 |

### 23. Mercedes-Benz C-Class  (`mk_mercedes-benz/md_c-class`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Mercedes Benz C Class C250 CDI 4MATIC | 6,800,000 |  |

### 24. KIA Stonic  (`mk_kia/md_stonic`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| KIA Stonic Turbo X | 5,499,000 | 01-10-2026 |
| KIA Stonic Turbo S | 5,899,000 | 01-10-2026 |

### 25. Haval Jolion  (`mk_haval/md_jolion`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Haval Jolion 1.5T | 7,796,106 | 26-10-2026 |
| Haval Jolion HEV | 9,116,216 | 26-10-2026 |

### 26. Toyota Corolla Cross  (`mk_toyota/md_corolla-cross`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Toyota Corolla Cross | 7,235,000 |  |
| Toyota Corolla Cross 1.8 X | 7,935,000 |  |
| Toyota Corolla Cross 1.8 HEV | 9,299,000 | 25-09-2026 |
| Toyota Corolla Cross 1.8 HEV X | 9,729,000 | 25-09-2026 |

### 27. Jaecoo J7  (`mk_jaecoo/md_j7`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Jaecoo J7 | 9,999,000 | 15-09-2026 |

### 28. Tank 500  (`mk_tank/md_500`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Tank 500 HEV | 20,500,000 | 20-01-2026 |
| Tank 500 PHEV | 22,500,000 | 20-01-2026 |

### 29. Jetour T2  (`mk_jetour/md_t2`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| Jetour T2 PHEV | 12,795,000 | 06-07-2026 |
| Jetour T2 2.0 XWD | 13,590,000 | 27-08-2026 |
| Jetour T2 2.0 XWD Dominator Kit | 15,590,000 | 27-08-2026 |

### 30. KIA Sorento  (`mk_kia/md_sorento`)

| Variant | Ex-factory price (PKR) | Price updated |
|---|---|---|
| KIA Sorento 3.5 FWD | 13,649,000 | 22-10-2025 |
| KIA Sorento 1.6T HEV FWD | 15,499,000 | 07-10-2026 |
| KIA Sorento 1.6T HEV AWD | 15,499,000 | 07-10-2026 |
| KIA Sorento 1.6T AWD PHEV | 16,499,000 | 07-10-2026 |

## Next 10 (ranks 31–40), in case you want to swap any in

| # | make/model slug | Used listings |
|---|---|---|
| 31 | deepal/s05 | 169 |
| 32 | peugeot/2008 | 156 |
| 33 | mg/zs | 149 |
| 34 | toyota/hiace | 141 |
| 35 | honda/hr-v | 139 |
| 36 | jac/t9 | 128 |
| 37 | kia/sportage-l | 122 |
| 38 | byd/shark | 100 |
| 39 | hyundai/santa-fe | 90 |
| 40 | suzuki/fronx | 90 |
