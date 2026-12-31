# LNG Terminals QC SOP

Last revised: 2026-10-19 (rev 2 — adds the **pre-release QC pass**: a new §3.0 backend validation-report pass fed from gem-db-ops `gem_validation.py` via `scripts/validation_report.py`, a new §3.5 mechanical release gate (`scripts/release_gate.py` + `data/qc_allowlist.csv`) that codifies the ad-hoc checks the 2026-08-26 and 2026-09-10 passes ran by hand, `coord_country_check.py` folded into §3.1, the citation link-rot sweep (§3.2) made **optional** rather than part of every pass, a concrete sampling rule for §3.3, a release-pass variant of the §4 workflow with a handoff checklist, a §3.6 list of known rendering quirks that are not defects, two new §6 thresholds, and a §8 note on where QC lives relative to `goit-ggit-data-ops`.) Prior: 2026-06 rev 1 (initial draft: four passes, memo-only output, thresholds).

Operational rules for the quality-control pass — the **backward-looking checker** of the workflow family. Where Triage looks forward ("what should we research next?"), QC looks backward: it audits the data already in GEM and the edits already applied, then routes anything that needs fixing into a follow-on Update batch. **QC detects, Update fixes** — the same split as Reconciliation→Update.

QC's output is a **memo** (markdown, not xlsx). QC stages no edits, builds no workbook, and never touches the live database. This is deliberately the second-lightest SOP after Triage: all the actual fixing happens through the Update SOP's normal discipline.

## §1 When to run this SOP

Trigger conditions:
- **Pre-release pass** — the Data Team has a release date for the LNG terminals data. Run the release variant of §4 against a freeze-date export, clear the §3.5 gate, and hand the memo plus the known-issues list to the Data Team. This is the pass that matters most; it has its own workflow variant in §4.
- Periodic data-health check — quarterly is a good default cadence, complementing triage (triage at cycle start to choose work; QC at cycle end to check it)
- **After the user applies a large batch** (especially a regional sweep) — confirm the manual edits landed correctly (§3.4)
- Suspected link-rot debt (old citations failing during unrelated batches, or no citation sweep in recent memory) — this is the one trigger for the optional §3.2 sweep
- User phrases: "qc pass", "pre-release qc", "release gate", "check accuracy", "link-rot sweep", "did my edits land", "audit the data quality", "validation report"

QC is NOT a precondition for any other batch and never blocks one. Update/Discovery/Reconciliation carry their own in-batch verification gates (URL verification, entity lookups, recalc); QC is the periodic audit on top, not a substitute for those gates. The one thing QC does gate is a **data release**: the Data Team should not publish while the §3.5 gate shows an unresolved HIGH finding.

## §2 What QC produces

A single markdown memo with these sections (a targeted run says which passes it skipped):

0. **Backend validation report** — the website's own per-terminal Validation Report, cross-checked against the fresh export: how many items are open, how many the export already shows as fixed, and the worklist by terminal (§3.0)
1. **Mechanical-integrity summary** — counts and notable patterns from `completeness_sweep.py`, `stale_sweep.py`, `dedup_index.py`, and `coord_country_check.py` (§3.1)
2. **Citation link-rot summary** — only when §3.2 ran: dead / blocked / name-miss counts from `citation_rot_summary.py`, by country and by [ref] column. Otherwise one line saying the sweep was not run and when it last was.
3. **Accuracy spot-check findings** — the sampled units and the supported / unsupported / stale verdict per checked cell (§3.3)
4. **Post-apply check results** — applied / not_applied / diverged counts from `apply_check_aggregate.py`, with every diverged edit listed (§3.4)
5. **Release gate** — the `release_gate.py` verdict (CLEAR / NOT CLEAR), the per-check HIGH / MED / LOW table, and every HIGH finding by terminal (§3.5)
6. **Known issues for the release notes** — the defects that will NOT be fixed before the release, in plain language the Data Team can paste into its release notes (unconvertible capacity units, terminals with no coordinates, the §3.6 rendering quirks that affect published columns). Each line names the terminals or the count and says why it stays.
7. **Recommended follow-ups** — concrete batch options, each naming the workflow and (for Update) the tier, e.g. "standard Update, scope = the 59 terminals with open validation items" or "exhaustive Update, Argentina (31% link-rot)"
8. **Handoff checklist** (release pass only; see §4)

The memo gets saved to `../batches/qc_<YYYYMMDD>_<HHMM>_ET.md` (stamp via `TZ=America/New_York date "+%Y%m%d_%H%M_ET"`) and its path is given to the user. No xlsx is produced by QC itself.

### §2.1 Structured findings (committed alongside the memo)

QC still stages no edits and the memo is still the deliverable. The *detection evidence* behind the memo is committed as structured JSON in `batches/staging/qc-<stamp>/`, rather than living only as prose in the memo:

- `validation_report.json` — `scripts/validation_report.py --out-dir <qc-dir>` (§3.0): every open website-validation item with its kind (`fix` / `person` / `cleared`) and a plain-language task.
- `release_gate.json` — `scripts/release_gate.py --out-dir <qc-dir>` (§3.5): every gate finding with severity, plus the allowlisted ones.
- `completeness_sweep.json`, `stale_sweep.json`, `coord_country_check.json` — copied from `work/` after the §3.1 run.
- `citation_rot_summary.json` — only when §3.2 ran (`python citation_rot_summary.py --scan <citation_qc output> --csv gem_export.csv --out <qc-dir>/citation_rot_summary.json`).
- `staged_qc_spotchecks.json` — the accuracy spot-check verdicts (§3.3), a list of `{terminal_id, unit_id, field, verdict, checked_ref, note}` records, one per checked cell.
- `apply_check_divergence.json` — `apply_check_aggregate.py` output (§3.4).
- `meta.json` like any other staging dir (`workflow: "qc"`; see `batches/staging/README.md`). For a release pass add `release: {target_date, freeze_export, gate_clear}`.

This is an audit-trail upgrade, not a change to the split: **QC detects, Update fixes.** A follow-on Update batch reads these JSONs directly instead of re-deriving the worklist from the memo's prose. The `validation_report.json` `fix` items and the `release_gate.json` HIGH findings together ARE the pre-release Update worklist.

## §3 The passes

A periodic health check runs §3.0, §3.1, §3.3, §3.4 and §3.5. A release pass runs the same set and treats §3.5 as the exit criterion. §3.2 runs only on its own trigger. A targeted QC run (e.g. "did my edits land") can run a single pass — say which passes ran in the memo.

### §3.0 Backend validation report

The website computes a Validation Report for every terminal when it is saved and stores it on the plant record: data sources missing on a field, blank required fields (capacity unit, cost unit, cost year), and an interim facility with no planned closure. It is the first thing the Data Team and the GEM reviewers look at, so it is the first pass here.

```bash
# from scripts/; needs GEM_READONLY_DB_URL (or --input <csv> from gem-db-ops gem_validation.py)
python validation_report.py --out-dir ../batches/staging/qc-<stamp>_ET
```

The script borrows gem-db-ops `gem_validation.py` (the single home of the export; `python gem_validation.py --tracker lng` there writes the raw CSV) and classifies each item:
- **`fix`** — a value or `[ref]` a researcher can supply from a source. The task names the export column to stage (`Capacity [ref]`, `Status [ref]`, `Owner [ref]`, `CapacityUnits`, `CostUnits`, `CostYear`, `PlannedStopYear`, …). These go straight onto the follow-on Update worklist; ref edits merge, never replace (Update SOP §7.2).
- **`person`** — a click only the web UI can make. Opposition and Defeated data sources have no `[ref]` column in the export, so neither the export nor a staging xlsx can carry them; list them for the user.
- **`cleared`** — the fresh export already holds the value the report says is missing. The report is computed at save time, so an edit made through a path that did not re-save the plant leaves the old error listed. These need a re-save, not research; the memo reports the count so the Data Team knows how stale the website's own report is.

Two coverage caveats go in the memo every time: a plant whose validation column is NULL was never validated (the summary's `plants_unchecked_null_validation`; zero as of 2026-10-19 because every LNG plant was re-saved in May 2026), and the oldest report date still carrying an error (`oldest_report_with_errors`) bounds how stale the list can be.

First run, 2026-10-19: 855 plants, 60 with errors, 192 items → 175 `fix` / 15 `person` / 2 `cleared`, on 59 terminals. Most are missing data sources on Capacity, Facility Type, Location, Status Timeline and Owner.

### §3.1 Mechanical integrity

Existing tools, no web traffic, minutes to run:

- `python completeness_sweep.py` — blank `[ref]` cells with populated data (the [ref]-fill worklist, Update SOP §3.1), orphan refs (citation without data — Rule F violations already in the DB), missing required fields per status, project-level fields inconsistent across unit-rows, enum values outside the schema catalog, the country `coverage_gap` block, plus the `dormant_revival_watch` block (wholly cancelled/shelved sites to revival-check — both route to Discovery, §5)
- `python stale_sweep.py` — dormancy flags (lifecycle thresholds) plus the `dev_pipeline` block (every proposed/construction/shelved unit with recency annotation — sizes the standard-tier Update worklist, Update SOP §2.1)
- `python dedup_index.py` — project-key collisions that could indicate duplicate terminals
- `python coord_country_check.py` — every terminal's coordinates against Natural Earth geometry: country mismatch (with a suggested sign-flip or swap repair when one lands) and inland-beyond-coastline marine-access questions. Its deliberate non-findings (Crimea, Dakhla, Qushan, offshore fields, Gibraltar) are listed in its docstring and must not be "fixed".

The memo reports counts, concentrations (e.g. "orphan refs cluster in pre-2023 Brazil rows"), and deltas vs the previous QC memo where one exists. The value-level checks these tools do not cover (vocabulary, units, year ranges, chronology, URL placement, banned sources, `[TO BE DELETED]` entities, duplicate coordinates) are the §3.5 gate; do not re-derive them by hand.

### §3.2 Citation link-rot sweep (optional)

**Not part of every pass.** Run it on its own trigger (§1: suspected rot debt, or no sweep in recent memory — the last whole-tracker scan was 2026-08-26, summarized 2026-09-10) or as a periodic standalone job, not as a release precondition: a whole-tracker scan takes hours, its findings route to a repair batch that will not land before a release anyway, and a rotten citation is not a published-data defect. When it does not run, the memo's section 2 says so and names the last scan.

`python citation_qc.py [--country "<C>"] [--status <status>] [--max-urls N]` — batch re-verification of EXISTING `[ref]` URLs from the export via `url_verifier.py`. This is the scope-wide, read-side complement to Update SOP §7.2 (which re-verifies only rows a batch touches).

Verdict grading (see the script docstring):
- **dead** — hard link-rot (404/410, DNS failure, malformed URL, soft-404). These count toward the §6 escalation threshold.
- **blocked** — bot-wall/paywall (HTTP 401/403/429, Cloudflare interstitials, members-only) **and any 5xx**. Probably fine for a human; the memo lists them as "verify manually", NOT as rot.
- **unverifiable** — the document loads and a human can read it, but there is no text layer to machine-check (image-only/scanned PDFs: EU PCI fiches, older ministry scans). NOT rot, so it does not count toward §6 — but report it, because a value resting only on such a citation has never been machine-verified.
- **content-gone** — HTTP 200, but the served page contains neither the terminal name nor any word from the URL's own path slug: a lapsed/repurposed domain, a parking page, or a soft-404 redirect to a section landing page. **Real rot — counts toward §6** alongside `dead`, and the §6 percentage is computed on `dead + content_gone`.
- **name-miss** — page is live but doesn't contain the terminal name. Advisory only (names are often suffixed or translated).

**HTTP 200 is not evidence a citation lives** (added 2026-07-29). Two Croatian citations graded `ok` for years on status alone: `croenergo.eu/Download.ashx?FileID=…`, whose host now serves an unrelated "European Environment" blog, and `lngworldshipping.com/news/view,croatia-considers-fsru…`, now a domain-parking page. The `content_gone` check catches this class by testing the page against its own slug words — a live article almost always contains the words its URL was cut from. Two caveats when reading its verdicts: it only fires when the terminal name is ALSO absent (a page that names the terminal is never second-guessed), and it **abstains** on URLs whose path is purely opaque (GUID/hex/ID paths yield no word-like tokens, so no verdict is possible — the croenergo case above was in fact confirmed dead by hand, not by the tool). Treat an abstention as unchecked, not clean.

**A 5xx is never rot** (corrected 2026-07-29): an origin/edge error means the server refused or failed, not that the path is gone. CDN bot-walls routinely answer a scripted UA with 502/503 while serving a browser 200 — offshore-energy.biz did exactly that on 26 citations in the natalia-europe pass, which alone had inflated Montenegro to a bogus 63% "rot" (true value: 0%). Same caution for the `unverifiable` split: those two misclassifications together had put two countries over the §6 threshold that do not belong there. **Before reporting any country as over-threshold, check what the "dead" verdicts actually are** — and re-test a sample through the repo's fetch ladder (`python scripts/fetch.py <url> --head 2000`).

Whole-DB runs are thousands of URLs: shard by country or status band across QC cycles rather than forcing one giant run, and say in the memo which shard ran (`--max-urls` truncation is recorded in the JSON — never report a truncated run as full coverage).

**Never hand-tally the memo numbers from the raw JSON** (added 2026-09-10). The raw `dead` bucket is broader than the rot definition above (it holds 301/302 redirects and bot-challenge interstitials that are live), and the memo needs a per-CELL view the scan does not emit. Run `python citation_rot_summary.py --scan <citation_qc output> --csv gem_export.csv --out <qc-dir>/citation_rot_summary.json` and quote from it: it applies the corrections in this section mechanically, drops citations already repaired since the scan (a whole-tracker scan takes hours and the memo may be issued days later), lists the countries over the §6 threshold, and sizes the follow-on repair as cells whose every citation is rotten, split into mirror-swappable (giignl.org/igu.org → official mirror, `data/README.md`) versus needing real re-sourcing. The 2026-08-26 whole-tracker pass was quoted three different ways (16.3%, 19.9%, 19.3%) before this script existed.

### §3.3 Accuracy spot-check (agent-driven)

A stratified sample of 24 units per QC pass (30 for a release pass), drawn mechanically so two passes are comparable and no stratum is skipped:
- **Status × region:** 2 units from each of operating / construction / proposed, in each of four regions (Americas, Europe, Asia, Africa + Middle East + Oceania) = 24. The release pass adds 6 more from the two strata with the most edits since the last pass.
- Within each cell prefer, in order: the newest `LastUpdated` (our own latest applied work), then the highest `CapacityinMtpa` (the rows external users most depend on), then a `dev_pipeline` unit (where status churn makes stale values likeliest). Record the draw rule used in `staged_qc_spotchecks.json`.

For each sampled unit, re-verify the key fields — `Status`, `CapacityinMtpa`, `Owner`/`Operator`, `ActualStartYear`/`LatestPlannedStartYear` — two ways:
1. **Against the cited `[ref]`** — does the cited source actually contain and support the GEM value (cluster coherence, Update SOP §5)?
2. **One fresh corroboration search** per unit — does a current source agree?

Verdict per checked cell: **supported** (citation backs the value), **unsupported** (citation doesn't contain/support the value — possible transcription or cluster-coherence error), or **stale** (citation supports it but a newer credible source contradicts — a candidate Update finding, not an error). The memo lists every unsupported and stale cell with the evidence.

**A planned year that has passed is supported, not stale** (ruling 2026-10-19). The status timeline keeps every planned and actual entry, so a `LatestPlannedStartYear` of 2025 on a unit that has not started just means the project is delayed. Grade a planned-year cell on whether its citation states that year as the target. Call it **stale** only when a newer source names a different target date; that routes to the planned-start slip edit in Update SOP §3.2 (a new operating/planned timeline entry). "The year has passed" or "no 2026 source repeats the year" is never by itself a reason for stale or unsupported.

This pass is the one that costs web-search budget and judgment. Delegate the per-unit checks to the cheapest model that can read a page and compare a value (one subagent per stratum, with the sample list and the verdict schema in the brief); **the main loop re-reads every `unsupported` verdict against the source before it goes in the memo**, because an unsupported verdict triggers the §6 systemic threshold and a false one is expensive.

### §3.4 Post-apply check

`python apply_check.py --batch ../batches/<applied batch>.xlsx --out work/apply_check/<batch>.json` — reads the applied batch's `updates_summary` sheet and compares each staged edit against the fresh export, classifying applied / not_applied / **diverged** (fresh value matches neither old nor new — the manual-transcription-error catcher) / not_found / reverify_only.

Run this against any batch the user reports having applied since the last QC pass. Caveats: the fresh pull must postdate the user's application; formatting the DB re-renders server-side (dates, rounding) can read as benign diverged — equal-float values are auto-normalized, anything else is reviewer judgment.

For a whole-tracker pass, run it once per current workbook (newest rebuild per scope+mode; always pass `--out work/apply_check/<batch>.json` — the default output path overwrites itself) and then `python apply_check_aggregate.py work/apply_check/ --out <qc-dir>/apply_check_divergence.json` for the totals, the per-batch table and a triaged `review_queue` of every diverged edit (added 2026-09-10; the memo's section 4 is written from that file).

### §3.5 Release gate

`python release_gate.py --validation ../work/validation_lng.json [--previous <older snapshot csv>] --out-dir ../batches/staging/qc-<stamp>_ET` (from `scripts/`; add `--strict` to get a non-zero exit when not clear) — every check a release must pass that can be decided from the export alone, graded HIGH / MED / LOW, with the allowlist in `data/qc_allowlist.csv` applied. It writes `work/release_gate.json` and a readable `work/release_gate.md`. It replaces the ad-hoc one-off scripts the 2026-08-26 pass ran for capacity units, bare domains, `[TO BE DELETED]` entities and duplicate candidates; extend the script, never re-do those by hand.

What it checks (the docstring is the authoritative list): export freshness and row/terminal/country counts with a delta against `--previous`; header drift against gem-db-ops `LNG_EXPECTED_COLUMNS`; controlled vocabularies (Status, Substatus, FacilityType, Accuracy, FIDStatus, ShelvedCancelledStatusType, TempFacility, the True/blank booleans, CapacityUnits); a planned substatus on an advancing status; year ranges (future years capped at this year + 15, except `PlannedStopYear`, which has no ceiling because any year is fine if it can be cited) and month labels; anchor-year chronology (`lifecycle_rules.md`); a value with no unit (Capacity without CapacityUnits, Cost without CostUnits or CostYear); Capacity the website could not convert to mtpa (judged by whether the export's own `CapacityinMtpa` is blank, since the database converts units the gate's `to_mtpa` does not know); implausible unit capacities; coordinate parse/range/zero and blank coordinates on live units; non-URL text in a `[ref]` cell and URLs in value columns; bare-domain refs; gem.wiki / globalenergymonitor.org / abarrelfull citations; `[TO BE DELETED]` entities; project-level fields that disagree across unit-rows; two terminals at identical coordinates or with an identical name and no AssociatedTerminals link; blank or non-gem.wiki Wiki links; blank TerminalName / Status / FacilityType (and Country/Area only when the unit has no coordinates, since a country is derived from them); and the open `validation_report.py` items (Required → HIGH, data sources → MED, web-UI-only → LOW).

**Severity meaning.** HIGH = the published data would be wrong or unusable for that row (a capacity with no unit, a URL where a status should be, a banned source, a blank status). MED = a reviewer should look before release but the row still publishes sensibly (a bare-domain ref, a cost with no year, a possible duplicate). LOW = advisory debt that routes to normal Update work (a status with no anchor year, a convertible off-catalog unit).

**Clear when:** zero HIGH findings after the allowlist, on an export pulled after the last fix was applied. MED findings do not block; each is either fixed, allowlisted, or written into the memo's known-issues section. A re-run after the user applies the fix batch is mandatory — the gate verdict in the memo must come from the post-apply export, not the first one.

**Allowlist discipline.** `data/qc_allowlist.csv` (`check,key,reason,added`) is for findings that are correct as they stand: a terminal that genuinely sits at the same coordinates as a sibling proposal, a legitimately off-catalog unit the methodology accepts, a deliberate divergence documented in `researcher_notes`. The reason is a sentence a reviewer can check. An allowlist entry is never a way to make a real defect go away before a release; if the fix is merely not ready in time, it goes in the known-issues section instead.

First run, 2026-10-19 (no allowlist entries yet): 77 HIGH / 299 MED / 168 LOW. HIGH was 41 abarrelfull-cited cells, 10 Required validation items, 7 values with no unit, 5 CapacityUnits graded unconvertible (gal/day, MWh/d, TJ/d; a gate error, the database converts them and the gate now reads `CapacityinMtpa`), 5 Capacity cells with no mtpa conversion, 5 blank required fields (two blank Status, two blank FacilityType, one blank Country), 2 non-URL `[ref]` cells, 2 months that are not month labels.

### §3.6 Known rendering quirks that are NOT defects

Things the export or the website does that look like data errors and must not be staged as fixes or reported as findings:

- **Cost is project-level on a multi-unit terminal.** The export repeats one `Cost` across every unit-row; the Tot… columns are backend rollups. Do not sum unit-rows and do not stage a per-unit cost.
- **Owner / Parent / Operator differ across unit-rows.** These are mixed-level (`gem_db_schema.md` field classification): phases carry their own owners (Corpus Christi Stage III, Freeport trains). Not an inconsistency. The gate does not check them.
- **The `--` unit placeholder.** A single-unit terminal's unit is named `--` in the validation report and `UnitName` is blank in the export. Not a missing name.
- **Quarter and half labels in month columns.** `ProposalMonth` / `ConstructionMonth` / `ActualStartMonth` accept `Q1`–`Q4` and `H1`/`H2` as well as month names (18 rows as of 2026-10-19).
- **A revived project keeps its ShelvedYear / CancelledYear.** A `proposed` unit with a `ShelvedYear` is usually a revival with its history intact, not a status error. The gate grades it LOW; confirm the status is current, do not blank the year.
- **Plant-JSON blank refs on the website.** The website's cached plant JSON can show a blank `Capacity [ref]` / `Cost [ref]` / `Financing [ref]` on units where the live column is filled (seen on roughly 318 / 151 / 8 units in the 2026-10-19 look). The export reads the live columns, so the export is right and the website display is stale. Django-side; hand it to the website maintainer, not to an Update batch.
- **Validation items already fixed.** A `cleared` item in §3.0 is a stale report, not a missing value.
- **Natural Earth non-findings** in `coord_country_check.py` (Crimea, small-island states, berths inside the coastline tolerance, offshore fields, Gibraltar).

## §4 Workflow

### §4.1 Periodic pass (linear)

1. Fresh pull: `python ../../gem-db-ops/gem_query.py --all-fields lng -o gem_export.csv && python pull_gem_db.py --map-only` (from `scripts/`) — QC against a stale export is meaningless, and §3.4 specifically needs a pull that postdates the user's apply. Archive a snapshot with `add_effective_status.py -o data/gem_export_<stamp>_ET.csv` so the next pass has a `--previous`.
2. Create `batches/staging/qc-<stamp>_ET/` with its `meta.json` (`workflow: "qc"`).
3. `python validation_report.py --out-dir <qc-dir>` (§3.0)
4. `python completeness_sweep.py`, `python stale_sweep.py`, `python dedup_index.py`, `python coord_country_check.py` (§3.1); copy their `work/` JSONs into the qc dir
5. Only on its trigger: `python citation_qc.py` with the cycle's scope shard, then `python citation_rot_summary.py --scan … --csv gem_export.csv` for the memo numbers (§3.2)
6. Accuracy spot-check (§3.3) — draw the sample by the rule, verify cells, record verdicts in `staged_qc_spotchecks.json`
7. `python apply_check.py --batch … --out work/apply_check/<batch>.json` for each batch applied since the last QC pass, then `python apply_check_aggregate.py work/apply_check/` (§3.4); skip if none
8. `python release_gate.py --validation ../work/validation_lng.json --previous <snapshot> --out-dir <qc-dir>` (§3.5)
9. Draft the QC memo with sections per §2
10. Save to `../batches/qc_<YYYYMMDD>_<HHMM>_ET.md` and give the user the path
11. Write the run record (`batches/run_records/`)
12. **Stop and ask the user** which recommended follow-up batch(es), if any, to spin up

QC doesn't run any other batch's workflow. After the user picks, the Update (or Discovery) SOP takes over — at the tier the memo recommended.

### §4.2 Release pass

Same steps, with these differences:

- **Freeze date.** Agree the export date the release will be cut from (the Data Team's "final data due" date). Every gate verdict in the memo is stamped with the export's pull time; a verdict from an older export is not a verdict.
- **Skip §3.2** unless its own trigger fires. Say so in the memo.
- **Fix round.** The `validation_report.json` `fix` items plus every HIGH gate finding become one standard-tier Update batch (scope slug `prerelease-<date>`), built and applied through the normal Update discipline. The pass is not finished when the memo is written; it is finished when the gate re-runs clear on a post-apply export.
- **Re-run after fixes:** fresh pull → `validation_report.py` → `release_gate.py --strict`. Issue the memo at a new stamp with the post-apply verdict; do not edit the old memo's numbers.
- **Known issues** (memo section 6) is the list the Data Team pastes into its release notes. Write it for a data user: what is wrong, which rows, why it stays.
- **Handoff checklist** (memo section 8), one line each with the recipient and what they get:
  - Data Team: the memo path, the `release_gate.md` table, the known-issues list, and the allowlist (so they can see what was deliberately accepted).
  - Website maintainer (Django side): `person` validation items that need a re-save to clear, the plant-JSON blank-ref display quirk, and any schema drift the gate reported.
  - Status-timeline owner: timeline items that need a backend-side edit (a timeline entry the export cannot carry).
  - The summary-sheets run in `goit-ggit-data-ops`: vocabulary decisions the release files must honor (the tracker's `idled` versus the constants package's `Idle`, capacity unit conversions the website could not make), so the release QC there checks the same thing.
  - The user: the Update batch xlsx for the fix round, and the list of MED findings left for the next cycle.

## §5 What QC does NOT do

- **No xlsx output.** The xlsx scaffolding belongs to Update/Discovery/Reconciliation batches.
- **No staged edits and no fixes.** Even a trivially obvious fix (dead URL that should be blanked, a missing capacity unit) routes to an Update batch — that batch's gates (URL verification, confidence labeling, qa_review logging) are what make the fix safe.
- **No live-database writes.** Ever.
- **No external-report reconciliation.** Diffing GEM against GIIGNL/IGU is the Reconciliation SOP — QC checks GEM against *its own citations*, *its own validation report*, and *its own staged batches*.
- **No new-terminal hunting.** A coverage gap *or* a `dormant_revival_watch` hit surfaced by `completeness_sweep.py` is reported and routed to Discovery (§4.0 / §4.0a), not researched in-pass.
- **No release-file QC.** The structure of the published xlsx / GeoJSON (sheet layout, column dictionary, metadata tabs) is checked by `goit-ggit-data-ops` (`releases/qc/data-release-qc.py`); this SOP checks the backend data those files are cut from. See §8.

## §6 Escalation thresholds / pause-and-ask

- **Any unresolved HIGH gate finding at the freeze date** (§3.5) → the release is not clear. Tell the user which findings remain and whether each is a fix, an allowlist candidate with a stated reason, or a known issue for the release notes. Do not quietly allowlist.
- **Validation `fix` items still open after the fix round** (§3.0) → list them by terminal; the Data Team's reviewers will see them on the website regardless of the memo.
- **>10% of sampled spot-check cells come back unsupported** → systemic flag. That error rate suggests a methodology or process problem (cluster-coherence drift, transcription pattern), not isolated mistakes. Stop and discuss before recommending routine follow-ups.
- **>25% link-rot in a single country** (`dead + content_gone` — blocked and unverifiable don't count; only when §3.2 ran) → recommend an **exhaustive** Update for that country; its citation base has decayed past patch-level.
- **apply_check returns multiple `diverged` edits from one batch** → flag a possible apply-process error (e.g. wrong column pasted); list every diverged cell and ask before assuming later-edit explanations.
- **`dedup_index.py` shows new project-key collisions** since the last QC pass, or the gate's `duplicate_terminals` lists a MED pair that was not there last pass → possible duplicate terminal created; surface to the user (entities and terminals are shared across GEM trackers).
- **The export shows obvious schema drift** (the gate's `schema` check fails, colmap derivation fails, enum catalogs full of new values) → stop; data-source issue precedes any QC verdict.

## §7 Hard rules

- **Pull a fresh GEM CSV at the start of every QC run** — every pass compares against current data, and a release verdict is only valid for the export it was computed on.
- **Every URL re-check goes through `url_verifier.py`** (directly or via `citation_qc.py`) — no bare curl checks; the soft-error and PDF handling are the point. A blocked fetch is graded through the fetch ladder (`scripts/fetch.py`) before it is called anything.
- **QC never edits** — not the live DB, not an xlsx, not a staged edit. The memo is the deliverable. It *does* commit its detection evidence as structured findings JSON under `batches/staging/qc-<stamp>/` (§2.1) — that is an audit trail, not an edit, and the follow-on Update batch reads it instead of re-deriving the worklist from prose.
- **Always present the memo and stop** — follow-up batches start only on the user's pick.
- **Never report partial coverage as full** — a truncated or sharded citation sweep says so in the memo; a gate run on a stale export says so too.
- **An allowlist entry carries a checkable reason** and is never used to hide a defect that is simply not fixed yet.

## §8 Where QC lives (this repo vs goit-ggit-data-ops)

The boundary is what is being checked, not who runs it:

- **QC of the backend data** (this SOP) lives here, because every finding that needs a fix needs this repo's tooling to fix it: `url_verifier.py` and the fetch ladder for citations, `entity_lookup.py --pg` for owners, the staging JSON and `build_review_package.py` for the Update batch, `fetch_timeline.py` for status timelines. "QC detects, Update fixes" only works if detection and fix share a repo.
- **QC of the release artifacts** (the published xlsx / GeoJSON: sheet structure, column dictionary, ids, categoricals as published, metadata tabs) lives in `goit-ggit-data-ops/releases/qc/`, which is also where the summary-sheets run that produces the files sits. That script is pipelines-only today; extending it to LNG is a data-ops task, not something to duplicate here.
- **The validation export** lives in `gem-db-ops` (`gem_validation.py`), because it is tracker-agnostic and the GOGPT researcher repo consumes the same column.

So this repo is the research agent **and** the backend-data auditor. That is not scope creep: the audit exists to generate research worklists, and a release pass is the audit with a deadline.

---

## Quick-reference card

| Pass | Tool | QC uses it to... |
|---|---|---|
| Backend validation (§3.0) | `validation_report.py` (over gem-db-ops `gem_validation.py`) | Turn the website's Validation Report into a fix / person / cleared worklist, cross-checked against the fresh export |
| Mechanical integrity (§3.1) | `completeness_sweep.py` + `stale_sweep.py` + `dedup_index.py` + `coord_country_check.py` | Find blank/orphan refs, missing fields, bad enums, project-field inconsistency, dup-key collisions, misplaced coordinates |
| Citation link-rot (§3.2, optional) | `citation_qc.py` → `citation_rot_summary.py` | Grade every existing [ref] URL in scope: dead / blocked / unverifiable / content-gone / name-miss |
| Accuracy spot-check (§3.3) | Agent research on a 24–30 unit stratified sample | Verify key field values against their cited sources + one fresh corroboration |
| Post-apply check (§3.4) | `apply_check.py` → `apply_check_aggregate.py` | Confirm manually-applied batch edits landed (catch transcription errors) |
| Release gate (§3.5) | `release_gate.py` + `data/qc_allowlist.csv` | Grade every export-decidable defect HIGH / MED / LOW; clear = zero HIGH on a post-apply export |

| QC output | Where |
|---|---|
| Markdown memo with findings, known issues, handoff checklist, recommended follow-ups | `../batches/qc_<YYYYMMDD>_<HHMM>_ET.md` |
| Structured findings (validation, gate, sweeps, spot-checks, apply divergence) | `batches/staging/qc-<stamp>/` (committed) |
| Tool JSON artifacts | `work/*.json` (scratch — re-derivable, gitignored) |
| (No xlsx) | QC never produces a workbook; fixes route to an Update batch |
