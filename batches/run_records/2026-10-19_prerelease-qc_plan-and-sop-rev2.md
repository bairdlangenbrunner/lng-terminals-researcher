# 2026-10-19 — pre-release QC: tooling + QC SOP rev 2 (no QC run yet)

## Trigger

The LNG terminals data publishes in late October 2026 (final data to the Data Team by 2026-09-30 per the 2026-09-10 memo, launch window Oct 12–26). Baird asked for a plan for a full pre-release QC pass, an audit of the QC SOP with additions for a release context, and then: "sure, go ahead and draft those things. I also want you to incorporate any validation reports from LNG terminals first too though. you may need to go into the gem-db-ops repo and add functionality to export this first." Also asked whether QC should move to goit-ggit-data-ops, and said the citation link-rot sweep should stay optional and not run today. The QC pass itself is to be run later on a cheaper model.

## What was built

- **gem-db-ops `gem_validation.py`** (new, Baird's repo). Exports the backend `plant.validation` JSON (the website's own Validation Report, computed at save time) for any tracker as a flat CSV or JSON: one row per item with plant export id (`T<id>`), unit export id (`G<id>`), section, field, message, and the plant's last-modified date. Summary counts plants, never-validated (NULL), clean, with-errors, items by section and field, and the oldest report still carrying an error. README, CLAUDE.md and docs/CONSUMERS.md there got one line each. Pre-existing uncommitted diffs in that repo (`docs/ALL_FIELDS_STATUS.md`, `gem_all_fields.py`, `gogpt/pull.py`) were not touched.
- **`scripts/validation_report.py`** (new). Borrows the gem-db-ops exporter through `paths._import_db_ops()`, cross-checks every item against the fresh export, and classifies it `fix` (a value or `[ref]` a researcher can stage, with the export column named), `person` (Opposition / Defeated data sources have no export `[ref]` column, web UI only), or `cleared` (export already has the value; the website report is stale until a re-save). Writes `work/validation_lng.{json,md}`; `--out-dir` drops the JSON into a qc staging dir; `--closeout` exits 1 while fix/person remain.
- **`scripts/release_gate.py`** (new) plus **`data/qc_allowlist.csv`** (header only). The mechanical gate: every export-decidable defect graded HIGH / MED / LOW, minus the allowlist. Clear = zero HIGH on an export pulled after the last fix landed. Tuning notes from the first run: ref cells must be parsed with a URL regex, not a comma split (Google Maps URLs contain commas; the split produced 432 false HIGH); Q1–Q4 / H1 / H2 are valid month labels; Owner / Parent / Operator are mixed-level and are not checked for cross-unit consistency; a status with a set dormant year is LOW (revived projects keep their history); numbered-sibling duplicates are LOW unless coords or name are identical; findings dedupe per (check, key).
- **QC SOP rev 2** (`docs/sops/qc.md`): pre-release trigger; §3.0 validation pass; `coord_country_check.py` in §3.1; §3.2 citation rot marked OPTIONAL; concrete §3.3 sampling rule (2 units per status × region cell, 24 or 30); §3.5 release gate; §3.6 known rendering quirks that are not defects; §4.2 release workflow with fix round, re-run, known-issues section and handoff checklist; two new §6 thresholds; §8 on repo placement. Matching edits in `docs/workflows.md` §6, `docs/reference/sop_pointers.md`, `scripts/README.md`, CLAUDE.md router row, `batches/staging/README.md`.

## Numbers from the first runs (export pulled 2026-10-19, 1,292 rows / 840 terminals / 115 countries)

| Run | Result |
|---|---|
| gem_validation.py --tracker lng | 855 plants, 60 with errors, 192 items, 0 never-validated |
| validation_report.py | 175 fix / 15 person / 2 cleared, on 59 terminals |
| release_gate.py --validation | 77 HIGH / 299 MED / 168 LOW, gate NOT CLEAR, allowlist empty |

HIGH breakdown: 41 abarrelfull-cited cells; 10 Required validation items; 7 values with no unit; 5 CapacityUnits the website cannot convert (gal/day, MWh/d, TJ/d); 5 Capacity cells with no mtpa; 5 blank required fields (Status on T100000130797 and T100000131044, FacilityType on T100000130329 and T100001084826, Country on T100001087638); 2 non-URL `[ref]` cells; 2 months that are not month labels.

## Placement decision

Backend-data QC stays in this repo because every fix needs this repo's tooling (url_verifier, fetch ladder, entity lookup, staging and build). Release-artifact QC (the published xlsx / GeoJSON structure) belongs in goit-ggit-data-ops `releases/qc/`, which is pipelines-only today and would need extending to LNG there. The validation export lives in gem-db-ops as shared tooling. Recorded as QC SOP §8.

## Outcome and open follow-ups

- No QC memo was written and no fix batch was staged; this record covers the tooling and SOP only.
- Next: run QC SOP §4.2 on a cheaper model against a fresh freeze-date export; the validation `fix` items plus the HIGH gate findings become one standard-tier Update batch (`prerelease-<date>`); re-run the gate after Baird applies it.
- The citation link-rot sweep was deliberately not run. Last whole-tracker scan: 2026-08-26.
- `batches/run_records/README.md` index had not been updated since 2026-07-02; only this record's row was added.
