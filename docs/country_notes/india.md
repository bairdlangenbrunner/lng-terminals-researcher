# India

## Resources
- MOPNG: `mopng.gov.in`
- PNGRB tariff orders: `pngrb.gov.in`
- Petronet LNG IR: `petronetlng.com`
- GAIL IR: `gailonline.com`

## Research Tips
- ~28 India terminals (39 unit-rows) in GEM (2026-07 export); split into west-coast (Gujarat/Maharashtra/Karnataka/Kerala) and east-coast (Andhra/Odisha/Tamil Nadu/Puducherry/West Bengal) for sharding.
- Petronet operates Dahej (largest) and Kochi; expansion proposals frequent. **Dahej Phase 2 commissioned 31-Mar-2026 (17.5→22.5 mtpa)** — confirmed & staged 2026-07-14.
- Adani Group's Dhamra and other terminals — separate IR site. **Watch for [ref] contamination on Dhamra** (Status/StartDate refs were once pointing at unrelated Cyprus Vasiliko articles — fixed 2026-07-14).
- **Crown Kakinada LNG Terminal is the revived Krishna Godavari FSRU project** — Crown LNG appears to use the same "Krishna Godavari LNG Terminal Pvt Ltd" corporate shell as the old cancelled record. GEM keeps them as SEPARATE records (cross-referenced via AssociatedTerminals); whether to merge is an open methodology question flagged to the reviewer, not an automated edit.
- **"LNG Alliance" already exists as a GEM entity** on an India terminal — do NOT re-stage it as new (a `--country`-filtered lookup once false-negatived it into a duplicate).
- Many east-coast FSRUs (GAIL/Crown/H-Energy Kakinada, Gangavaram, Krishnapatnam, Digha/Haldia/Kukrahati) are proposed/uncertain — verify each. GAIL Paradip EoI is dead (withdrawn 2015, no revival).
- Regulator: PNGRB (`pngrb.gov.in`) publishes public notices/authorizations — a solid primary source for east-coast terminal authorizations.
- **Gujarat state companies merged on 1 May 2026.** Gujarat State Petroleum Corporation and Gujarat State Petronet went into Gujarat Gas, renamed Gujarat Energy (`gujarat-energy.com`). GEM's entity table merges both into Gujarat Gas, 100001014916. A bare second record, Gujarat Energy 100002024467, looks like a duplicate. GSPC LNG, the Mundra operator, is now Gujarat Energy LNG, held 36.8% at March 2026.
- **Two different Haldia projects:** Essar's land terminal at the dock (2017, cancelled) and the Invenire and Excelerate floating unit (awarded 2025). H-Energy's terminal is across the river at Kukrahati. Articles are often cited on the wrong one.

## Update notes
- *2026-12-28*: exhaustive update and discovery of all 29 terminals and 40 unit rows, in `batches/staging/warda-india-20261228/`. Findings from the independent check are in its `_review/` folder. Staged, not applied.
