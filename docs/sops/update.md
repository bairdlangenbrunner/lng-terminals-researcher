# LNG Terminals Update SOP

Last revised: 2026-06 (rev 2, standard/exhaustive tiers + QC integration)

Operational rules for updating existing terminals in the GEM LNG terminals database. This is the bread-and-butter workflow of the annual cycle: refreshing data on terminals already in the database, adding new timeline entries, filling blank `[ref]` citations, and processing stale-sweep flags. It runs at one of two tiers — **standard** (worklist-driven, the default) or **exhaustive** (every row, every field, every ref) — defined in §2.1/§2.2.

The methodology doc (LNG Terminals Manual) is authoritative for the underlying research rules. This SOP is operational — describes how to execute the work, citing the methodology rather than restating it.

## §1 When to run this SOP

Trigger conditions:
- Triage SOP has selected a country/region for update this batch
- A reconciliation batch produced `to_follow_up_on` findings routed to Update
- The user explicitly requests an update batch ("refresh the Japan terminals", "fill blank Capacity refs for the EU rows")
- Stale-sweep flagged units passing dormancy thresholds (inferred shelved at 2y, inferred cancelled at 4y)
- A QC memo (`docs/sops/qc.md`) routed fixes here — dead citations to replace, unsupported values to re-research, not-applied/diverged edits to re-stage ("QC detects, Update fixes")
- A specific news event triggers a known-needed update (a recent FID announcement, a confirmed shelving, a vessel reassignment)

**Scaled execution (regional / full-tracker sweep):** when scope is a whole region or the entire tracker, this SOP runs at scale by fanning out one research subagent per country into the `batches/staging/` tree, then merging per region via `batches/staging/_assemble.py` + `build_review_package.py --inputs-dir`. The per-country research still follows every rule below. See `docs/workflows.md` §5 and `batches/staging/README.md` for the mechanics and the resume ledger (`SWEEP_PROGRESS.md`).

## §2 Confirm parameters at batch start

Before any tool runs, confirm:

1. **Scope** — which terminals are in scope. Options:
   - A country or set of countries (e.g. "all Japan terminals")
   - A status filter (e.g. "all `proposed` units globally with `LastUpdated > 12 months`")
   - A list of specific UnitIDs (from reconciliation routing or user-supplied)
   - A field focus (e.g. "all blank `Capacity [ref]` paired with populated Capacity")
2. **Sub-type focus** — which of the four update sub-types is primary for this batch (see §3). Many batches mix them, but understanding the primary type guides time allocation.
3. **Tier** — `standard` (default) or `exhaustive`, defined in §2.1/§2.2. Standard works a *worklist* (stale flags + every development-pipeline unit + in-scope blank-ref fills) and leaves unlisted rows alone; exhaustive re-verifies every populated field and every existing `[ref]` on every row in scope. **Standard is the default** unless the user (or the triage/QC memo that scoped the batch) says exhaustive.
4. **Whether timeline pulls are anticipated** — any status change requires `fetch_timeline.py` per unit. If many status changes are expected (e.g. processing a backlog of confirmed shelvings), allocate batch time accordingly — this is the slowest part of the workflow.
5. **FSRU handling** — if scope includes FSRU terminals, the FSRU sync rule applies (CLAUDE.md). Cross-check against the carrier project backend at batch end.

These parameters get written into the staging xlsx README sheet.

### §2.1 Standard update (default tier)

A standard update works a **worklist derived at batch start**, not every row in scope. The worklist is the union of:

1. **Stale-sweep flags** — every unit `stale_sweep.py` flags for the scope (inferred shelved/cancelled candidates, routine-refresh-due operating units), processed per §3.4.
2. **Development-pipeline check** — **every unit with Status ∈ {`proposed`, `construction`, `shelved`} in scope, regardless of staleness** (the `dev_pipeline` block of `stale_sweep.py`). These are the statuses that move — proposed/construction toward FID, milestones, and startup; shelved toward revival or cancellation — so each gets a quick status/news search every standard pass (same mechanics as §3.4: verified change → a normal §3.2/§3.3 edit; no change found → one blue re-verify on the Status cell per §6.2). Units annotated `recently_updated` (LastUpdated within ~3 months; `--pipeline-recent-months`) get a fast confirm rather than a full search. Idled/mothballed units ride on the dormancy flags in item 1 rather than this every-pass check. Note the stale flags also annotate which pipeline rows carry an inferred-status candidate action on top of the routine check.
3. **Blank-ref fill targets** — `completeness_sweep.py`'s `blank_ref` rows for the scope, processed per §3.1 ([ref]-fill, Rule F). This excludes **workflow-owned refs** (`WORKFLOW_OWNED_REFS` in `completeness_sweep.py`, e.g. `CaptiveGasPower [ref]`) — those pairs belong to their own SOP (Captive-power SOP owns `CaptiveGasPower`) and are not generic fill targets here, even if blank.

Rows in scope that appear on none of these lists are **left untouched** — no blue marks, no re-verification, no `LastUpdated` bump. Standard is the bread-and-butter tier: high-throughput, keeps the active pipeline current, appropriate as the recurring default.

### §2.2 Exhaustive update

An exhaustive update treats **every unit-row in scope** as the worklist:

- Every populated field is re-verified against current sources (per the §4 field table).
- **Every existing `[ref]` URL on the row is re-verified** — §7.2 applies to every row in scope, not only touched rows.
- Blank `[ref]` cells and missing required fields are filled wherever findable (§3.1).
- Cells confirmed unchanged are blue-marked per §6.2, so the reviewer can scan for non-blue (where something actually changed).

Exhaustive is for: a country triage flags as neglected, a suspected systemic problem, a QC escalation (>25% dead link-rot in a country — QC SOP §6), or a pre-publication accuracy pass. At regional / full-tracker scope it is multi-batch work — shard by country or status band so each staging xlsx stays reviewable; the regional sweep (`docs/workflows.md` §5) runs this tier when the dispatch prompt says so.

#### §2.2a Answering for every field

An exhaustive sweep keeps a record of what was checked, so a field nobody looked at cannot pass as confirmed (added 2026-12-28, after the pipelines and GOGPT sweeps).

1. `python scripts/sweep_inputs.py --dir batches/staging/<scope> --country <X>` writes one input file per country: the live rows, the fields owed an answer, the website's own validation items, findings from earlier batches, and the outside links on GEM's wiki page.
2. `python scripts/industry_reports.py --dir batches/staging/<scope> --country <X>` pulls every GIIGNL and IGU passage on the country, with page numbers and links to cite.
3. The agent answers each owed field, link, validation item and report in `<slug>.coverage.json`.
4. `python scripts/sweep_coverage.py batches/staging/<scope> <slug> --industry` lists what is still unanswered. The country is not done until it says complete. Discovery uses `--discovery`.

## §3 The four update sub-types

Most batches mix these, but it helps to understand each as a distinct recipe.

### §3.1 [ref]-fill (carrier-project parallel)

Direct port of the carrier [ref]-fill workflow. For each row in scope:
- Identify `[ref]` columns that are blank AND have populated paired data values
- Source-search for URLs that contain the value verbatim
- Apply the URL verification gate (§7)
- Stage the fill with appropriate confidence color

Priority columns by yield (from `docs/reference/gem_db_schema.md`):
1. `Capacity [ref]` — 86% blank, paired with `CapacityinMtpa` which is densely populated
2. `ConstructionDate [ref]` — 78% blank, paired with `ConstructionYear`
3. `ProposalDate [ref]` — 49% blank, paired with `ProposalYear`
4. `Operator [ref]` — 66% blank, paired with `Operator`
5. `Cost [ref]` — 88% blank, paired with `Cost`
6. `StartDate [ref]` — 32% blank, paired with `ActualStartYear`
7. `Status [ref]` — 24% blank, paired with `Status`

**Rule F (no orphan citations) applies** — never fill a `[ref]` without a paired data value in the same row. The methodology FAQ confirms: a citation must support a specific data point.

### §3.2 Status / timeline updates

Adding a new timeline entry, changing current status, or correcting a prior entry. **The most rule-bound sub-type** — `docs/reference/lifecycle_rules.md` governs end-to-end.

**Never punt a confirmed status change to a qa note.** If research establishes a status transition happened (e.g. construction broke ground), it gets STAGED as a `Status` update + the paired anchor year + a `status_timeline_additions` entry — not deferred to `qa_review` for someone else to apply. `fetch_timeline.py` reads the ordered timeline from the read-only Postgres, so "the timeline tool is down" is never a reason to defer (that premise was the Quynh Lap miss — construction was found and researched but only written as a qa note). A qa note is correct only when the status question is *genuinely unresolved* — and if the doubt is resolvable with one more source (e.g. "did the terminal component break ground, or just the co-located power plant?"), resolve it first, then stage; a "reviewer should confirm…" hedge in your own note is the signal that you haven't finished the research, not a reason to hand it off.

**A planned-startup slip IS a status-timeline change — same rule, same elevation.** Read every source you cite (for any field) in full for schedule content, not just the fact you came for. If a source states a revised planned startup/in-service date that differs from GEM's `LatestPlannedStartYear` — or contradicts the newest `operating/planned` timeline entry — that is a staged edit, not prose: (a) `LatestPlannedStartYear` update + `StartDate [ref]`, (b) an `operating`/`planned` timeline append at the new year (pull the timeline first as usual), (c) `OriginalPlannedStartYear` untouched (it is correctly historical). Corroborate the new date like any other value (≥2 independent sources; a slip reported by one outlet citing a named original reporter, e.g. MEES, plus a second independent publisher counts). A source's conflicting official line ("the sponsor says still on track") does not veto a well-corroborated slip — record the slip and note the sponsor's claim in `source_notes`; deferring the year edit to a qa/source note because the sponsor disagrees is the same hedge-and-punt failure as the status case. (This rule exists because of the NFE miss, gulf-turkiye 2026-07: the constructionreviewonline article was cited for construction-resumption while its "first train pushed to early 2027" line — a LatestPlannedStartYear 2026→2027 edit — was left buried in a qa note as "not clearly wrong". A relative schedule anchor counts too: the same article's "NFS ~12–18 months after the first NFE train" line is what re-confirms NFS's 2028.)

Workflow:
1. `python fetch_timeline.py <UnitID>` — pull the existing timeline (reads the read-only Postgres; mandatory, the export doesn't contain it). Since the 2026-11-05 migration it returns two lists: `milestones` (things that happened, in order; the last non-FID one is the current status) and `scheduled` (planned dates, each with the date of the source that stated it). A new actual event is a milestone; a new or slipped target date is a new scheduled row with its source date, never an edit of the old one. Always available — not gated on the retired web scraper.
2. Verify the proposed change is a legal state transition (`docs/reference/lifecycle_rules.md` "Legal state transitions")
3. If adding a planned entry, locate the correct insertion point (typically after the most recent matching actual)
4. If adding an actual entry, append to the bottom of the timeline
5. Backfill the corresponding anchor year column if it's blank (e.g. confirming construction start → populate `ConstructionYear` if blank)
6. Backfill the paired `[ref]` column for the anchor year
7. Stage in `status_timeline_additions` sheet AND update the unit row in `updates_summary` sheet

Special cases per `docs/reference/lifecycle_rules.md`:
- **Inferred shelved/cancelled additions** — substatus `inferred 2 y` or `inferred 4 y`; datasource can re-use the source for the latest active entry per methodology FAQ
- **Shelved → cancelled escalation** — substatus `confirmed` (not `inferred`) per methodology FAQ; same datasource as the prior shelved entry
- **Dead-and-revived** — same unit (new `proposed` entry) if same fundamental proposal; new unit if significantly different
- **FID milestone** — separate timeline entry with substatus `actual` or `planned`; does NOT change unit Status

### §3.3 Value updates (capacity, cost, ownership, etc.)

Most source-search-intensive sub-type. Adding or changing data values where the change isn't a status transition. Common cases:

- **Capacity revision** — debottlenecking, expansion of a single train, restatement of nameplate. Use `capacity_normalize.py` for any unit conversion. Per methodology, range values store the max in the spreadsheet with the range in the wiki Background section.
- **Cost addition or update** — new cost figure published, or year-stamp + currency conversion to USD/EUR. Methodology requires `CostYear` to be the publication year of the source for FX conversion purposes.
- **Ownership change** — new operator, equity stake change, JV restructuring. Run `entity_lookup.py` for every new entity name; if creating a new entity, add to `entity_additions` sheet.
- **FSRU vessel change** — vessel swap-out at an FSRU terminal. Triggers FSRU sync rule (CLAUDE.md). The prior vessel typically gets a status timeline entry on its associated terminal row (idled/retired); the new vessel gets entered on the receiving terminal row.
- **Location refinement** — coordinates becoming more precise (e.g. from `approximate` to `exact`). Always update `Accuracy` along with lat/lng.

For each value update:
- Source-search per §4
- URL-verify per §7
- Apply confidence color per §6
- Stage in `updates_summary` sheet

### §3.4 Stale-driven sweeps

Processing `stale_sweep.py` output. Mechanical compared to the others — the rule is in `docs/reference/lifecycle_rules.md`, the work is mostly verification + entry.

For each flagged unit:
1. Quick news search to confirm genuine dormancy (sometimes units are stale because of researcher capacity, not because the project is dormant). The date of the most recent article found drives the call — <2y stays proposed, 2–4y → inferred shelved, ≥4y → inferred cancelled, with that article as the ref (news-recency test, `lifecycle_rules.md` §Dormancy thresholds)
2. If genuinely dormant, follow the §3.2 timeline-update workflow with substatus `inferred 2 y` or `inferred 4 y`
3. If active development is found, the result is a regular value/status update (§3.2 or §3.3), and the stale flag is incidentally cleared by virtue of `LastUpdated` becoming current

Batches that are dominated by stale-sweep tend to be high-throughput, low-research-depth.

The standard tier's development-pipeline check (§2.1) uses these same mechanics — quick search, then escalate to §3.2/§3.3 on a verified change or blue-confirm the Status cell on no change — applied to **every** proposed/construction/shelved unit in scope, not only the dormancy-flagged ones.

## §4 Source-search strategy by field

Different fields have different best-source-tiers. Use `docs/reference/source_roster.md` for the full ranked list; this is the field-specific quick reference.

| Field | Best primary | Best corroborator | Caution |
|---|---|---|---|
| Status (sponsor announcement) | Sponsor IR / press release | Reuters, Bloomberg, S&P Global | Trade press sometimes leads sponsor IR by hours-days |
| Capacity (nameplate) | Sponsor IR + project filings (FERC/DOE/EU PCI) | GIIGNL annual report, sponsor presentations | Operational capacity ≠ nameplate; methodology says use nameplate |
| Construction start | Sponsor PR + ground-breaking news | Trade press, regulator approval dates | "Site prep" vs "active construction" is fuzzy — see methodology |
| FID | Sponsor IR (definitive) | S&P Global, Reuters | "Pre-FID with funding lined up" ≠ FID; methodology says only mark FID with explicit announcement |
| Cost | Sponsor IR + regulatory filings (FERC, EU PCI portal) | Trade press estimates | Always record `CostYear` = publication year of source; FX conversion needs this |
| Ownership | Sponsor IR + regulatory filings + entity registries | Trade press, recent annual reports | Immediate owner vs ultimate parent — keep distinct per schema |
| Operator | Sponsor IR + regulatory filings | Trade press | Sometimes Owner ≠ Operator for FSRUs |
| Location coordinates | Regulator approval docs (FERC, EU PCI), satellite imagery | Sponsor maps | Wiki coordinates are sometimes stale; verify against satellite |
| FSRU vessel name | Marine traffic services (marinetraffic.org, vesselfinder), sponsor PR | Trade press | Vessel reassignments happen mid-year; check timeline carefully |
| FSRU vessel IMO | Marine traffic services | Class society registries (DNV, ABS, LR, KR, ClassNK) | FSRU sync rule cross-check |
| Pipelines / PowerPlantsSupplied | Operator IR, regulatory filings | Trade press, country regulator | Often missing from primary sources; secondary sources fill gaps |
| CCS | Sponsor sustainability reports, sponsor PR | Trade press | New priority for 2026; data is sparse |

For country-specific sources, consult `docs/country_notes/`. Contribute findings back to that file as part of the batch.

## §5 Cluster coherence (Rule E from the carrier project, adapted)

When a single URL is used as the citation for multiple `[ref]` cells across a project (or across multiple units within a project), the URL must be **cluster-coherent**: it must verifiably reference the project AND contain the specific values being cited.

A URL that mentions "Sabine Pass" and "23 MTPA" supports citing capacity for Sabine Pass. It does NOT support citing capacity for the adjacent Cameron LNG terminal, even if the article briefly mentions Cameron.

For multi-unit projects:
- A project-level URL (covering all units) is fine for project-level fields
- A unit-specific URL (covering only Train 3, say) is only valid for that unit's data
- The build script should track which URLs cite which units to catch over-attribution

This is operationally identical to Rule E from the carrier [ref]-fill SOP, and `url_verifier.py` enforces it via the expected-content check.

## §6 Confidence labeling

Per CLAUDE.md, the color scheme is:

- **Green** — High confidence: primary/regulatory source (sponsor IR, FERC, DOE, EU PCI portal, national regulator) OR two independent corroborating Tier 1 sources agreeing on the value
- **Yellow** — Entity-level confirmation but value implied, contested, or from a single non-primary source
- **Red** — Single weak source. **Prefer leaving the cell blank** and logging in `qa_review` rather than staging red. Per the carrier project convention, red is a signal that work is needed, not that the work is done.
- **Blue** — Value unchanged from existing DB value but re-verified this batch. The "no changes" outcome at cell granularity.

Confidence applies per cell, not per row. A row might have a green Status update, a yellow Capacity revision, and blue confirmations on Owner and Location.

### §6.1 GIIGNL and IGU as sources

GIIGNL and IGU are Tier 1 but not authoritative. Per the methodology FAQ: "if we find a more specific or current source on a terminal that conflicts with the report, that source/data should take priority." A value supported by GIIGNL alone is yellow; supported by GIIGNL + a sponsor IR confirmation is green. An exhaustive sweep checks both reports for every terminal, through `scripts/industry_reports.py` (§2.2a).

### §6.2 The blue convention specifically

Blue is more important for terminals than for carriers. The methodology has a "no changes" outcome in the Record of Full Updates field, and many terminal updates are confirmations rather than changes. Using blue to mark "checked, no change" makes the staging xlsx review faster: the reviewer can scan for non-blue cells (where actual work happened) rather than reading every row.

A cell is colored blue when:
- The agent searched for current information
- The current sources confirm the existing DB value
- The `[ref]` is already populated (or got populated in this batch)
- The unit's `LastUpdated` will be bumped to the batch date

If the agent searched but did NOT find a confirming source, the cell stays uncolored — that's a research gap, not a confirmation.

## §7 URL verification gate (mandatory)

Every URL staged in the xlsx must pass `url_verifier.py` before the batch is presented. No exceptions, even for URLs that worked in prior batches — URLs decay, paywalls change, soft-errors happen.

```bash
python url_verifier.py <url> <expected_string_1> <expected_string_2> ...
```

Export `URL_VERIFIER_LOG=<path into the batch's staging dir>` (or pass `--log`) before running verifications for the batch — it appends every attempt, pass and fail with reason, to a JSONL log alongside the staged JSON.

The verifier checks:
1. HTTP 200 (not 4xx/5xx)
2. Not a soft-error page (title doesn't contain "404", "429", "Just a moment" (Cloudflare), etc.)
3. Body contains every `expected_string` (case-insensitive)

The gate covers **every URL in every lane** — updates `ref_urls`/`[ref]` new_values, wiki `source_urls`, monitor `best_lead_url`, qa citations — not just the updates sheet. And a citation must be the **specific page** that contains the claimed value: a bare domain/homepage (`https://outlet.com/` — scheme + host, no path) is never a citation, can never legitimately pass the token check, and is flagged by `build_review_package.py`'s bare-domain guard (`warn_bare_domain_urls`, all lanes, both modes). If you read an article, cite the article URL, not the outlet (gulf-turkiye Dörtyol wiki-row miss, 2026-07-17).

`expected_string` arguments should include the **terminal name**, the **value being cited**, and ideally the **owner or country** for cluster coherence per §5. Examples:
- For a capacity citation: `<url> "Sabine Pass" "23 MTPA"`
- For a status update: `<url> "Cameron LNG" "construction" "Train 4"`
- For an ownership change: `<url> "Plaquemines" "Venture Global" "Excelerate"`

Verification failures result in the URL being dropped from the citation. If the cell would be left blank as a result, the build script flags it in `qa_review` for human attention.

### §7.1 Specific source patterns and soft errors

Common soft-error patterns the verifier catches:
- **Paywalled sources** (Reuters, S&P Global, Wall Street Journal): often return 200 with a stub body that says "Subscribe to read more" — the verifier catches this if the `expected_string` includes the value (which won't be in the stub)
- **Cloudflare interstitials** (Riviera Maritime, sometimes LNG Prime): "Just a moment..." page with 200 status — caught by title check
- **GIIGNL members-only links**: redirect to login with 200 — caught by absence of expected content
- **Government archive pages** (regulator FOI archives, EU PCI portal): URL structure changes between portal redesigns; older URLs may 404 silently or redirect to a search page

When the verifier flags a paywall stub for a Tier 1 source like Reuters, the workaround is to find an alternative source (often Reuters' free wire copy on a syndicated site) rather than to cite the paywall.

### §7.2 Pre-existing URL re-verification

Before staging any update that touches a row with existing `[ref]` URLs in unchanged cells, **re-verify the existing URLs** (whether or not the batch is editing them). This is the equivalent of the carrier project's §3.8a 404 sweep. Rationale: a row that's getting a blue "re-verified" treatment on some cells should have its other citations confirmed too, since the reviewer will assume the row was checked in its entirety.

**Bot-block ≠ dead.** A 401/403/429 (or a 200 Cloudflare/paywall interstitial) means the page is live but refusing bots, NOT gone. `url_verifier.py` automatically falls back to the newest Wayback Machine snapshot on these and runs the same content check against it — a pass means the LIVE URL is verified and stays citable (never cite the web.archive.org address itself). Only a hard 404/410/DNS failure, or a live page that no longer contains the cited value, is a genuinely failed citation. A 301/302 to a live page is a host/path move, not rot — the citation survives as the redirect target (e.g. hydrocarbons-technology.com → offshore-technology.com); record the final URL.

Existing URLs that genuinely fail re-verification (dead, or content gone — not merely bot-blocked) go in `qa_review` with proposed action: either find a replacement URL or blank the `[ref]` cell (and the paired data if Rule F requires it).

**Exhaustive tier: run a mechanical dead-domain sweep, don't rely on per-row diligence.** Some rot is systematic, not per-URL — legacy `giignl.org/...` citations are dead site-wide (discovered Türkiye/Kuwait 2026-07-14; the gulf-turkiye Qatar/UAE cells were then missed because only some country subagents swept for it). At the start of an exhaustive batch, grep the fresh export's in-scope rows for known-dead domains (`giignl.org` at minimum) and put every hit on the worklist mechanically. GIIGNL repairs re-cite the **same edition** at its official mirror (giignl.org/annual-report → elfsightcdn / cdn.prod.website-files.com; exact per-edition URLs in `data/README.md`) after confirming the value is in that edition; if the value isn't in the cited edition, that's a miscitation — find the real provenance instead of rehosting.

### §7.2a Ref edits use MERGE semantics — never drop a surviving URL

When an update record targets a `[ref]` column, its `new_value` **replaces the whole cell**, so it must carry forward **every still-valid existing URL** in addition to any new citations: `new_value` = (surviving existing URLs, in their original order) + (new URLs). The point of a ref edit is only ever to (a) fix genuinely dead/wrong URLs or (b) supplement with more corroboration — never to swap a good existing citation for the agent's own find. Dropping a live existing ref was the Al Zour / gulf-turkiye miss (2026-07-17): a bot-blocked 403 was misread as dead and a correct, live existing citation was overwritten.

**Merge semantics apply to BOTH record shapes.** A `<field> [ref]` record carries the existing cell in its `old_value`, so the merge is visible in the record itself. A **value** record that carries its citations in `ref_urls` (the captive-power / §9 shape: `field_name = CaptiveGasPower`, `ref_urls = [...]`) writes the same ref cell without ever showing its old contents — so its `ref_urls` must ALSO carry forward every surviving URL already in `<field> [ref]`. Check the fresh export's ref cell before staging; don't assume a value record can't drop anything. This shape was invisible to the `REF-DROP:` guard until 2026-07-27, which is how three undeclared drops (Alaska LNG, CP2, Delfin) reached built captive-power workbooks; the guard now reads the target ref cell from the fresh CSV for value records too.

Rules:
- An existing URL may be dropped ONLY if it is proven dead per §7.2 (hard 404/410/DNS, or live-but-content-gone; a bot-block that fails even the Wayback check goes to `qa_review`, not a silent drop) — **or if it is a banned/circular source** (abarrelfull, gem.wiki/globalenergymonitor.org), which must be removed whatever its link status.
- **A banned-source removal is declared in `dropped_urls_banned`, NOT `dropped_urls_dead`.** The banned page is usually still live, so calling it dead would be a false declaration (same principle as the Mugardos case below). The `REF-DROP:` guard accepts either key. `audit_ref_drops.py` classifies these `dropped_banned_domain` and — critically — never restores them even when the probe finds them live, because restoring one would reintroduce a forbidden citation. Removing a banned URL still obeys merge semantics: keep every other existing URL, and if the banned URL was the ONLY support for the value, find a replacement or leave the value with a `qa_review` note rather than orphaning it.
- **A live page about a different project is declared in `dropped_urls_wrong_project`.** Use it only after opening the page, and name in the notes the project the page is really about. Example: a Telegraph article on H-Energy's Kukrahati terminal was cited on the Essar Haldia terminal. A page that merely does not name the terminal does not qualify (see below).
- **A live link whose source is kept elsewhere, or which states the old value, is declared in `dropped_urls_superseded`.** This covers a summary page replaced by the full report, an old address replaced by the one it redirects to, a short link replaced by its target, and a page that states the value the change replaces. The notes say which one applies.
- **Check every "dead" claim.** `python scripts/check_dead_claims.py batches/staging/<folder>` opens every link in `dropped_urls_dead` and lists the ones that still load or only refuse robots. On 28 December 2026 it found about ten live pages declared dead in one batch, which a reviewer would have deleted.
- A deliberate drop is **declared** by listing the dead URL(s) in the record's `dropped_urls_dead` key. `build_review_package.py` prints a `REF-DROP:` guard warning for any `[ref]` record whose `new_value` drops an `old_value` URL without that declaration. The guard treats an old URL whose exact path survives in `new_value` at a different host as KEPT (the 301-rehost case, e.g. hydrocarbons-technology → offshore-technology) — no declaration needed; a redirect the guard can't see offline (e.g. a bit.ly shortlink to a kept page) still needs a `dropped_urls_superseded` entry with a `source_notes` disposition.
- Same-document re-hosting (a dead giignl.org PDF replaced by the same edition at GIIGNL's CDN; a domain migration with the same path) counts as keeping the URL, not dropping it — cite the live host.
- **A live page that doesn't contain the TERMINAL NAME is not a drop candidate.** "Live-but-content-gone" above means the page no longer contains the **cited value**; name-absence is advisory only (QC SOP §3.2 — GEM names are routinely suffixed or translated relative to how sources write them), and an owner's/operator's own corporate page legitimately never names the terminal while being the primary source for the very fact cited. Declaring such a URL in `dropped_urls_dead` is also a false declaration. Caught 2026-07-29 on Mugardos `Owner [ref]`, where a sweep agent dropped Reganosa's own live shareholder-disclosure page for lacking the token "Mugardos" — reversed, and the record went red-on-one-URL back to yellow-on-two. When re-verifying a ref, test the **claimed value**, not the terminal name.
- Audit/repair tool: `scripts/audit_ref_drops.py <staging-dir>` classifies every dropped URL (report), and `--apply` merges live ones back and stamps `dropped_urls_dead`. Since 2026-07-27 it audits BOTH record shapes like the guard — value records' target ref cell is read from the fresh export (`--gem-csv`, default `scripts/gem_export.csv`) — and skips URLs already declared in `dropped_urls_dead` or `dropped_urls_banned`.

## §8 Entity discipline

Per the methodology, GEM's entity system is shared across all trackers. Creating a duplicate entity is real cleanup work for the Ownership Team. Before staging any new Owner, Parent, Operator, VesselOwner, VesselParent, or VesselOperator:

1. `python entity_lookup.py "<entity name>" --pg` — searches the local export AND GEM's entity table (`company`) in the read-only Postgres (never `entity_history`, which has no row for an entity that was never edited after it was created). **`--pg` is the authoritative check**; a `skipped_no_db_url` or `pg_lookup_failed` result is an environmental SKIP, never a not-found, and never grounds to stage a new entity. **Entities get renamed**, so also try the abbreviation and any former name before concluding absence (the 2026-08-11 case: "Barbados National Energy Company" → no match, but it already existed under its pre-2025 name as `Barbados National Oil Company` / BNOCL, id 100002005362). **Run it bare — do NOT pass `--country`.** Entities are shared across countries, so the developer of a project in one country routinely already exists on a project in another; `--country` only *annotates* matches (in-country vs. elsewhere) and never hides one, but running bare keeps the result unambiguous. (A real 2026 case: `entity_lookup.py "LNG Alliance" --country Singapore` was read as not-found and the entity was wrongly staged as new — it already existed on an India terminal. The script now refuses to hide such a match, but run bare regardless.)
2. If a match is found *anywhere* (note the `cross_country_warning` if it only matches outside a `--country` filter), use its existing entity ID (the schema's `Parent GEM Entity ID` column) — do NOT stage a new entity
3. If no match is found locally **or in the entity table**, add to `entity_additions` sheet with the lookup attempts logged (record that both the bare-local and `--pg` checks ran)
4. The user reviews `entity_additions` before applying the batch; they create the new entity via the GEM UI and link it

For entity *name* variants (e.g. "TotalEnergies" vs "Total Energies" vs "Total"):
- `docs/reference/entity_canonical_map.md` maps known variants to canonical names
- New variants encountered in a batch get added to that file
- The build script uses the canonical name when staging, with the original-as-found preserved in a `qa_review` log entry

## §9 Project-level vs unit-level edits

Per `docs/reference/gem_db_schema.md`, fields fall into three classes: project-level (apply to all unit-rows), unit-level (apply only to the target unit-row), and mixed/context-dependent (decide per case).

The build script enforces:
- **Project-level field edits** are applied to every unit-row of the project automatically. The staging xlsx shows the edit on one representative row in `updates_summary` with a note "project-level: applies to N unit-rows".
- **Unit-level field edits** are applied only to the targeted UnitID.
- **Mixed-class field edits** trigger a read-before-write: the script checks current consistency across unit-rows.
  - If currently consistent → apply to all unit-rows
  - If currently inconsistent → apply only to the targeted unit-row and flag in `qa_review` for human review

For Owner specifically (one of the most common mixed-class fields), the inconsistency check should distinguish JV-structure cases (where different units genuinely have different owners, e.g. a project where Phase 2 added a new equity partner) from data-entry cases (where one unit's Owner is stale or wrong). Use the timeline + datasource dates to triage.

## §10 Out-of-scope fields (read-only)

Per the methodology and `docs/reference/gem_db_schema.md`, these fields are **never written** by the build script:

**Computed / rollup columns** (DB regenerates from underlying data):
- `CapacityinMtpa`, `CapacityinBcm/y`
- `TotImportLNGTerminalCapacityinMtpa`, `TotImportLNGTerminalCapacityinBcm/y`
- `TotExportLNGTerminalCapacityinMtpa`, `TotExportLNGTerminalCapacityinBcm/y`
- `CostUSD`, `CostEuro`
- `TotKnownTerminalCostsUSD`, `TotTerminalCost [ref]`
- `TerminalID`, `UnitID`, `Wiki`

**Out-of-scope per methodology** (no longer updated as of 2026):
- `PCINotes`, `PCI3`, `PCI4`, `PCI5`, `PCI6`
- `LH2`, `NH3`, `SyntheticLNG`, `RetrofitProposed`
- `AltFuelPrelimAgreement`, `AltFuelCallMarketInterest`

If a batch would otherwise want to write one of these (e.g. a source confirms a planned LH2 retrofit), record the finding in `qa_review` with a note that the field is out-of-scope — don't stage the edit.

## §11 Workflow (linear)

Putting it together, an update batch looks like:

1. **Confirm parameters** (§2) — including the tier (§2.1/§2.2). Write `meta.json` in the batch's staging dir now — every staging dir carries one (`batches/staging/README.md`).
2. **Materialize scripts** per CLAUDE.md
3. `python pull_gem_db.py` → fresh CSV, column-index map. **Mandatory every batch.**
4. `python dedup_index.py` → project + unit indexes
5. **Derive the worklist for the tier:** `python stale_sweep.py` (dormancy flags + the `dev_pipeline` block) and `python completeness_sweep.py` (in-scope `blank_ref` targets). Standard tier: the worklist = flags ∪ dev_pipeline ∪ blank_ref (§2.1). Exhaustive tier: the worklist is every unit-row in scope — still run both sweeps; they seed the [ref]-fill and stale work (§2.2).
6. **For each unit in the worklist (standard) or in scope (exhaustive):**
   a. Pull existing timeline with `fetch_timeline.py` if any status changes anticipated
   b. Source-search per §4 using `docs/reference/source_roster.md` and `docs/country_notes/`
   c. Apply lifecycle rules from `docs/reference/lifecycle_rules.md`
   d. Identify [ref]-fill targets per §3.1
   e. Identify value updates per §3.3
   f. Resolve any cluster-coherence questions per §5
   g. **Standard tier:** a development-pipeline unit with no verified change gets one blue re-verify on the Status cell (§6.2) — don't touch unrelated cells
   h. **Exhaustive tier:** re-verify every populated field and every existing `[ref]` on the row (§7.2 applies to every row), blue-marking confirmed-unchanged cells (§6.2)
7. `python url_verifier.py` on every staged URL (§7)
8. `python url_verifier.py` re-check on pre-existing URLs — touched rows for a standard update; **every row in scope for an exhaustive update** (§7.2)
9. `python entity_lookup.py` for every new entity reference (§8)
10. `python capacity_normalize.py` for any capacity edits with unit conversion
11. **If batch touches any FSRU terminal:** `python fsru_sync_check.py` (CLAUDE.md FSRU sync rule)
12. `python build_review_package.py --mode update --inputs-dir ../batches/staging/<scope-slug> --output ../batches/lng_terminals_batch_<YYYYMMDD>_<HHMM>_ET_<scope>_update.xlsx` → staging xlsx (Eastern timestamp via `TZ=America/New_York date "+%Y%m%d_%H%M_ET"`; staged `staged_*.json` inputs live in `../batches/staging/<scope-slug>/`, and the filename carries the scope slug + mode per `docs/workflows.md`)
13. `python recalc.py` → confirm zero formula errors
14. `present_files`

## §12 Hard rules (these override anything below)

- **Never modify the live GEM database.** Outputs are always staging xlsx for human review.
- **Every URL passes the §7 verification gate** — no exceptions.
- **Pull a fresh GEM CSV at the start of every batch** (§11.3).
- **Re-derive the column-index map** from the fresh header row.
- **No orphan `[ref]` cells** — never fill a `[ref]` without a paired data value (Rule F from the carrier project, methodology FAQ).
- **Status timeline edits require pulling the existing timeline first** via `fetch_timeline.py` (§3.2).
- **Don't create duplicate entities** — run `entity_lookup.py` before staging any new owner/operator/parent (§8).
- **Out-of-scope fields are read-only** (§10).
- **Project-level field changes apply to ALL unit-rows of a multi-unit project** (§9).
- **Cluster coherence on every URL** — a URL must verifiably reference the project AND contain the value being cited (§5).
- **Never auto-apply values from GIIGNL or IGU** — they're Tier 1 sources but not authoritative (§6.1). Methodology FAQ is explicit.
- **FSRU edits trigger sync check** (§11.11).

## §13 Pause-and-ask triggers

Stop and consult the user when:

- A whole class of GEM values looks systematically wrong (suggests methodology misunderstanding or schema drift, not a research finding)
- Source corroboration is too thin to support even yellow for a key field, even after Tier 1 + Tier 2 sources searched
- A status change is proposed but the existing timeline shows the same transition was already entered (possible duplicate, possible legitimate restart)
- A capacity update would change the project total by more than 20% (possible debottlenecking — but also possible source error)
- An ownership update would change the controlling parent (possible acquisition — verify with regulatory filings before staging)
- The FSRU sync check surfaces a reassignment that doesn't have a matching event on the carrier side
- A unit's existing URLs all fail re-verification and no replacement sources are found (suggests the project may no longer be active)
- An `entity_lookup` returns no match for an entity name that obviously should exist (suggests a search issue or a genuine gap requiring user judgment)

---

## Quick-reference card

| Sub-type | Primary action | Required scripts |
|---|---|---|
| [ref]-fill | Fill blank refs paired with data | `url_verifier.py`, `build_review_package.py` |
| Status / timeline | Add timeline entry, change Status | `fetch_timeline.py`, `status_timeline.py`, `build_review_package.py` |
| Value update | Add/change data values | `url_verifier.py`, `entity_lookup.py`, `capacity_normalize.py` (if applicable), `build_review_package.py` |
| Stale sweep | Process inferred shelved/cancelled | `stale_sweep.py`, `fetch_timeline.py`, `build_review_package.py` |

| Tier | Scope worked | When |
|---|---|---|
| Standard (default) | Worklist = stale flags ∪ dev pipeline (every proposed/construction/shelved unit) ∪ in-scope blank-refs (§2.1) | Routine refresh; keeps the active pipeline current |
| Exhaustive | Every row in scope; every field + every existing [ref] re-verified, blue-marked (§2.2) | Neglected country, systemic suspicion, QC link-rot escalation, pre-publication pass |

| Color | Meaning | When to use |
|---|---|---|
| Green | Primary source or 2+ corroborating Tier 1 | Default for sponsor IR, regulator filings |
| Yellow | Single non-primary, or value implied | GIIGNL alone, single trade press article |
| Red | Single weak source | Prefer blank; log in qa_review |
| Blue | Re-verified, unchanged | The "no changes" outcome at cell level |
| (none) | Searched but no confirming source found | Research gap, not confirmation |
