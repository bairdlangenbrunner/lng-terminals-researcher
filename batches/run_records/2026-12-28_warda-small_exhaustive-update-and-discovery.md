# 2026-12-28 Warda small countries: exhaustive update and discovery, first review page

Asked for: "a sweep of everything currently in the LNG terminals database, another would be a discovery pass", starting with "a handful of small ones" from Warda's Asia countries, shown in "a Warda LNG terminals review app". Added midway: "make sure you're harvesting info from industry reports too (IGU and GIIGNL)".

Scope: Bangladesh, Pakistan, Sri Lanka and Iran. 34 terminals, 38 unit rows. India (40 unit rows) comes next.

Status: review page built and private to its owner. Not yet shared with the reviewer. Nothing applied to the database.

## What ran

- One research agent per country, with Bangladesh and Pakistan split into live and dormant terminals. Each country also got a discovery pass.
- `sweep_inputs.py` gave each agent its rows, open QC findings and industry report lines. `sweep_coverage.py` then checked that every field had an answer. All sweeps and all four discovery passes are complete.
- IGU 2024, 2025 and 2026 and GIIGNL 2026 were searched for every country. GIIGNL has no Iran entry.
- `staging_qc.py` is clean. `audit_ref_drops.py` finds no dropped links.
- Every newly added link has a verifier entry that passed. Two links already in the database could not be verified: the archived Fars News page on Iran LNG and a Scribd page on North Pars.

## Outcome

- 185 updates (99 high, 85 medium and 1 re-verified), 23 timeline entries, 27 wiki notes, 68 questions and notes, 17 watch items, 7 new entities.
- 6 new terminals: Kutubjom FSRU (Bangladesh), GVEP at Port Qasim, Gwadar GasPort, Pakistan Onshore LNG and Bahria Foundation (Pakistan), Golshan LNG (Iran). The last four are cancelled by the inferred rule.
- Review page `warda_small`, listed in `review_app/artifacts.json`. No workbook was built; it is built from the accepted changes with `build_review_package.py --decisions`.

## Calls to check

- RPGC Matarbari: cancelled to proposed, planned start 2030. It may be the same terminal as Summit Matarbari LNG.
- Summit Matarbari FSRU: proposed to cancelled. Summit contests the termination in court.
- Moheshkhali owner: Excelerate 80%, International Finance 20%. The Parent column needs a matching change.
- Iran LNG owners: the match to the oil industry pension bodies is our reading. The 2029 start is 36 months added to late 2026.
- Persian LNG capacity 16.2 rests on Argus alone. Two older sources give 16.
- Golshan: the 2012 announcement cancels the gas field contract and does not name the plant.

## Changes to tools and docs

- New: `sweep_inputs.py`, `sweep_coverage.py`, `industry_reports.py`, `docs/chrome_apply_instructions.md`, and "Copy for Chrome" on the page.
- `staging_qc.py`: the entity recheck reads its result correctly, and a reference is compared with the same unit's row.
- `build_review_package.py`: timeline entries carry the date a plan was stated.
- `ogra.org.pk` is no longer the Pakistani regulator's site. The Pakistan country note and the source roster say so.

## Still open

- `docs/chrome_apply_instructions.md` must be on `main` before "Copy for Chrome" works.
- `review_app/google.json` has no decision store sheet, so decisions stay in the page until they are exported.
- 13 cells on 3 terminals in the live database still hold dead GIIGNL links.

## Where this stands, end of 2026-12-28

This replaces the counts and the India lines above. India was researched in `batches/staging/warda-india-20261228`. The independent check findings are in its `_review/` folder.

Done:
- The four Engro Elengy edits are now on both unit rows. `staging_qc.py` flags a project-level change that is missing on another unit row.
- `review_app/import_log.py` sets aside a decision on a change that was edited later, and imports the rest.
- All 187 tests passed after these changes.

- All staging checks pass on both folders, and all 195 tests pass.
- The review page holds all five countries. 64 terminals have suggestions, 22 new terminals and 50 watch items are listed.
- A practice page with the same content is in `review_app/artifacts.json` as `warda_practice`. Calls made on it are never imported.
- News for July to December 2026 was checked for all five countries. It changed no status, capacity, owner or date. Persian news and paywalled Reuters and S&P stories were not covered well.
- Gwadar: a 14 billion US dollar gas terminal approved by the provincial cabinet in July 2026 is on the watch list. No report from the cabinet says it is an LNG terminal.
- Mundra owner staged after the Gujarat State Petroleum merger. Gujarat State Petronet's share of Jafrabad is now under Gujarat Gas.
- Timeline changes that replace an old entry now say so on the card. The old entry must be deleted by hand.
- `staging_qc.py` now flags a link in a value column, plain text in a link column, and script output inside a note.

- December 31, 2026: decisions are now stored in a Google Sheet, and the owner of BW Integrity was corrected to "BW, Mitsui" in the carriers tracker. The new terminals in Bangladesh, India and Pakistan stay in the batch, on Baird's OK.

Left:
- Share the page with the reviewer.
- The company table holds Gujarat Energy (100002024467) and Gujarat Gas (100001014916), which look like the same company. A person with database access needs to merge them.
- Pakistan proposals from 2007 to 2009 and 2012 to 2014 were not searched year by year.
