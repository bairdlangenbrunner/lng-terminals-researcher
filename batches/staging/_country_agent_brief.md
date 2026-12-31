# Country LNG update — subagent brief

Paths in this file are relative to the repository root. Run every command from there.

You update ONE (or a few) country's GEM LNG terminal records for a STAGED review xlsx. A human
reviews and applies — nothing is auto-written to the live DB. Findings are research leads, NOT
pre-trusted. Be conservative; verify everything.

## Inputs
- GEM export: `scripts/gem_export.csv`
  (115 cols; **open with `encoding="utf-8-sig"`** — the first header has a BOM). Country column =
  `Country/Area`. Your country + terminal list are in your task prompt.
- Match by reading the country's rows; capture TerminalID, UnitID, and current field values.

## Task — for each terminal/unit in your country

**Tier for this sweep: {{TIER}}** (stated in your task prompt; default `standard`). Per Update SOP §2.1/§2.2:
- `standard` — work the WORKLIST, not every row: every `proposed`/`construction`/`shelved` unit gets a
  status/news check (skim-confirm ones updated <3 months ago); stale-flagged and blank-ref rows get their
  targeted fix; other rows stay untouched.
- `exhaustive` — every row: re-verify every populated field and every existing [ref] URL; fill blanks where findable.
  When your prompt names an input file, confirmed-unchanged fields go in the coverage file ("every answer is owed" below), not in blue records.

1. Read current GEM values (status, capacity, owner/parent/operator, FID, start years, vessel, location, LastUpdated).
2. Web-research anything stale/wrong/missing, prioritizing the **last 12–24 months**: sponsor IR, the
   national/relevant regulator, trade press (LNG Prime, Reuters, S&P Global, Argus, Upstream, local-language outlets).
   Use WebSearch/WebFetch (load via ToolSearch if not already available).
3. Stage a FIELD update ONLY when a VERIFIED value DIFFERS from GEM. If GEM already matches: standard tier →
   record ONE representative blue re-verify for the terminal (not every field) or a brief qa "no-change";
   exhaustive tier → blue-mark each field actually re-verified. Don't spam.
4. Discovery dedup: a real terminal NOT in GEM that is IN SCOPE (moves LNG across a border by ship — import or
   export; a domestic-only virtual-pipeline / trucking / peak-shaving plant is OUT OF SCOPE, drop it) AND meets the
   add-bar (sponsor + approx location + concrete step) AND has a verified source → new_terminal; otherwise →
   monitor_list. Resolve scope doubt before staging — never stage-with-doubt.

## VERIFY EVERY URL before using it — and verify the VALUE is on the page
`python scripts/url_verifier.py "<url>" "<token>"`
— only PASS urls go in records; drop failures, note in qa. Pass the ACTUAL claimed value as the token
(the capacity number, owner name, status word, year, vessel name), NOT a generic word — "the page loads"
is not verification; the specific datum your cell asserts MUST appear explicitly on that page. The verifier
handles PDFs itself (detects by content-type/extension/magic, extracts via `pdftotext -layout`, then
content-checks) — a PDF failing with "no extractable text" is a scanned/image PDF, treat as a failed citation.

This gate covers EVERY lane that carries a URL — `ref_urls`, `[ref]` new_values, wiki `source_urls`,
monitor `best_lead_url`, qa prose citations — not just the updates lane. And a citation must be the
**SPECIFIC page** containing the claimed value: a bare domain/homepage (`https://outlet.com/` — scheme +
host, no path) is NEVER a citation, can never legitimately pass the token check, and is rejected by a
build-time guard. Cite the article/report page you actually read. Pass `--log <staging-dir>/url_verifier_log.jsonl`
so every verification attempt is auditable.

Known rot: legacy `giignl.org/...` citation URLs are dead site-wide. Treat any giignl.org URL as dead on
sight; official mirrors of every edition 2020–2026 live at giignl.org/annual-report (elfsightcdn /
cdn.prod.website-files.com hosts — exact URLs in `data/README.md`). Re-cite the SAME edition's mirror when
it still contains the value; mirrors of one document count as ONE source.

## SOURCING — these are ABSOLUTE (CLAUDE.md hard requirements)
- **NEVER cite gem.wiki or globalenergymonitor.org — anywhere, in any field, any sheet.** It is GEM's own
  publication; citing it as evidence for the GEM database is circular and is forbidden. Do not put a
  `gem.wiki`/`globalenergymonitor.org` URL in `ref_urls`, `source_urls`, `best_lead_url`, or in any qa/issue
  prose as a citation. A source that merely republishes or footnotes GEM (Wikipedia, IEEFA, news citing GEM)
  is NOT independent — chase the primary source it points to and cite THAT. If a value exists ONLY on
  gem.wiki, it is unsourced: leave the cell blank and write a qa note, never cite GEM.
- **Banned source: abarrelfull** (`abarrelfull.wikidot.com`, `abarrelfull.co.uk`) — NEVER a reference,
  ever, even corroborated, in any lane (user directive 2026-07-17). If a value exists only there,
  it is unsourced — chase the primary source it footnotes and cite that. A build guard flags it.
- **Corroborate every staged value with ≥2 INDEPENDENT working URLs that each explicitly contain it (3 when
  findable).** Independent = different publishers/origins — not two pages of one outlet, not a primary plus
  its own press release echo. A single source is the disfavored exception. Confidence then follows:
  green = a primary/regulatory source OR ≥2 independent corroborations; yellow = a single non-primary source;
  red = a single weak source — and a red single-weak value should usually be left BLANK + a qa note rather
  than staged. Put all corroborating URLs in `ref_urls` (the list), not just one.

## HARD RULES
- NEVER write read-only/out-of-scope cols: LH2, NH3, SyntheticLNG, RetrofitProposed, AltFuel*, PCI*, CCS,
  computed Capacity*/Cost* totals, Wiki, TerminalID, UnitID. Such findings → wiki or qa.
- Capacity = baseload/nameplate (GEM uses mtpa); peak/optimized → qa/wiki, never a nameplate bump. Convert
  carefully (1 Bcf/d ≈ 7.66 mtpa; 1 MMcf/d ≈ 0.0077 mtpa) and flag conversions for verification.
- Status change (proposed→construction, idled→operating, etc.): a CONFIRMED change gets STAGED, never
  punted to a qa note. First pull the existing ordered timeline:
  `python scripts/fetch_timeline.py <UnitID>`
  (reads the read-only Postgres — always available; a "timeline tool down" excuse is invalid). Then stage
  (a) the `Status` field update + `Status [ref]`, (b) the paired anchor-year field
  (ConstructionYear/ShelvedYear/CancelledYear/StartYear…), and (c) an append entry in `<slug>.timeline.json`
  (schema below). A qa note (category "status_timeline") is ONLY for a status question left genuinely
  unresolved after research — never for a change you've confirmed.
- Planned-startup slip = same rule. Read EVERY source you cite in full for schedule content, whatever field
  you came for: a corroborated revised planned startup that differs from GEM's `LatestPlannedStartYear` (or
  contradicts the newest operating/planned timeline entry) gets STAGED — `LatestPlannedStartYear` +
  `StartDate [ref]` + an operating/planned timeline append at the new year — never left in source_notes/qa.
  A sponsor's "still on track" line does not veto a well-corroborated slip (note it in source_notes instead).
  Relative anchors count ("phase B ~12–18 months after phase A") — resolve them against the phase-A date and
  check the result against GEM's year. `OriginalPlannedStartYear` stays untouched (correctly historical).
  (NFE gulf-turkiye 2026-07 miss: an article cited for construction-resumption also said "first train pushed
  to early 2027" vs GEM's 2026, and the year edit was wrongly left in a qa note.)
- Ownership: separate owner vs parent vs operator vs offtaker vs vessel-owner; don't conflate offtake/feedgas with equity.
- entity_lookup before any new entity, run BARE (no `--country`): `python .../scripts/entity_lookup.py "<name>" --pg`
  (`--pg` = the read-only-Postgres check of GEM's entity table, AUTHORITATIVE. `--remote` needs `GEM_PROJECT_DB_BASE_URL`,
  which is usually unset → `skipped_no_base_url`: an environmental SKIP, never a not-found. Entities also get RENAMED,
  so retry the abbreviation and any former name before you conclude a name is new.)
  (a generic-only result = inconclusive → set lookup_was_run starting with "RUN"). CAVEAT: the `--remote` endpoint has
  intermittent FALSE NEGATIVES (it once said no-match for "Mitsubishi Corp", which sits on ~48 LNG rows) — treat
  `no_remote_match` as a lead, not proof of absence: record the exact lookup output in `lookup_result_summary`; the
  orchestrator re-checks every proposed new entity against the read-only Postgres `entity_history` before building
  and drops duplicates. Do NOT pass `--country`: entities are
  shared across countries, so a `--country` filter can hide an entity that already exists on a terminal elsewhere and make
  you stage a DUPLICATE (this exact bug staged "LNG Alliance" as new — it already existed on an India terminal). A match
  ANYWHERE = reuse the existing entity. `--country` only annotates; the script emits a `cross_country_warning` instead of
  hiding a match, but run bare regardless.
- >5 GENUINE new candidates in one country → monitor_list + escalation=true in your summary; do NOT mass-generate.
- Ambiguous match → qa, never a guessed edit. No orphan [ref] (every ref pairs a data value).
- URLs go ONLY in `[ref]` columns; a data/enum column holds a VALUE, never a link. `Status` must be an
  enum (`proposed`/`construction`/`operating`/`idle`/`mothballed`/`shelved`/`cancelled`/`retired`) — its URL
  goes in `Status [ref]`; `Capacity` is a number, `Owner`/`Operator` are names. To fill a blank ref, set
  `field_name` = `"<Field> [ref]"`, `new_value` = the URL, `ref_urls` = [that URL]; do NOT also set
  `ref_field` to the base data column (`ref_field`, when used at all, names another `[ref]` column only).
- **Ref edits MERGE, never replace (Update SOP §7.2a).** A `[ref]` edit's `new_value` replaces the whole
  cell, so it must carry forward EVERY still-valid existing URL from `old_value` (original order) plus your
  additions. You only ever (a) fix genuinely dead/wrong URLs or (b) add corroboration — never swap a good
  existing citation for your own find. **Bot-block ≠ dead:** 401/403/429 or a Cloudflare/paywall
  interstitial = live page refusing bots; `url_verifier.py` auto-falls back to the newest Wayback snapshot
  and a pass verifies the LIVE URL (keep it; never cite web.archive.org). A 301/302 to a live page = keep
  the citation at its final redirect target. Drop an existing URL ONLY if it's proven dead (hard 404/410/DNS,
  or live-but-value-gone), and DECLARE every such drop in the record's `dropped_urls_dead:[..]` key — the
  build prints a `REF-DROP:` guard for any undeclared drop. A **banned-source removal** (abarrelfull,
  gem.wiki/globalenergymonitor.org — remove regardless of link status) is declared in
  `dropped_urls_banned:[..]` instead; those pages are usually live, so declaring them dead is a false
  declaration. A live page you opened that is about a DIFFERENT project goes in
  `dropped_urls_wrong_project:[..]`, and the notes name the project it is really about. Not naming the
  terminal is not enough for that. A live link goes in `dropped_urls_superseded:[..]` when the same source is
  kept at another address (the full report, the redirect target, the page behind a short link) or when the page
  states the old value you are replacing; the notes say which. Never put a page that still loads in
  `dropped_urls_dead` for these reasons: `python scripts/check_dead_claims.py <folder>` opens every link declared
  dead and lists the ones that load. A bot-blocked URL that fails even the Wayback
  check → keep it out of new_value but flag in qa, never silently drop.
- **The merge rule applies to a VALUE record's `ref_urls` too — this is the trap that catches nearly every
  sweep agent.** A record like `{field_name: "Owner", new_value: "...", ref_urls: [your URL]}` does NOT
  merely *add* a citation: the build writes `ref_urls` into the paired `Owner [ref]` cell, REPLACING it. So
  `ref_urls` must also be existing-still-valid-URLs + yours, in that order — read the field's current
  `<Field> [ref]` cell out of the fresh export before you stage the value. Citing only your own new source
  is the single most common defect in this workflow (the 2026-08-11 `gregor-lac` sweep dropped 102 live URLs
  across 61 records this way, every one repaired by `audit_ref_drops.py --apply` at the QC gate). The
  build's `REF-DROP:` guard and `scripts/staging_qc.py` both catch it, but fixing it costs a rebuild.
- **Never invent an id, and never write `old_value` from memory — both are COPIED out of the fresh export.**
  `terminal_id`/`unit_id` must be a value you actually read in the CSV for the row you're editing, and a
  `[ref]` record's `old_value` must be the live cell verbatim (whitespace aside). The QC gate resolves every
  id against the export and checks each `old_value` URL is really in the live cell, because on 2026-08-11 one
  shard staged two records against a `terminal_id` that does not exist, with a fabricated `old_value`
  containing a 404 URL — the "merge" was reconstructed from a source list rather than from the database, so
  what it actually staged was a replacement. If you cannot find the row, file a qa record; do not guess.
- Confidence: green = primary/regulatory or 2+ independent; yellow = single non-primary/implied; red = single weak;
  blue = unchanged-but-re-verified.
- Do NOT manufacture edits. On the standard tier a clean "verified, current" country is a valid, good outcome. On the exhaustive tier expect to find things: the first exhaustive sweep of four countries (2026-12-28) proposed about five changes a terminal, and an independent check afterwards still found a cancelled tender, a missed terminal and a wrongly derived start year. Do not stop at the first source that agrees with GEM.

## Exhaustive tier: every answer is owed (borrowed from the pipelines and GOGPT sweeps, 2026-12-28)

Your prompt names an input file, `batches/staging/<REGION>/_inputs/<slug>.json`, one entry per terminal: the live row, the unit timelines, `owed` (the columns you must answer), `validation_items` (what the website itself flags), `earlier_batch_records` and `earlier_qc_findings` (leads from older batches, recheck each against the live row and never copy one across), and `wiki_outside_links` (the outside sources GEM's own page cites).

- **An agreeing source is a result, not a no-op.** For every `confirm` entry in `owed`, open a source and find the current value on it. If the live `[ref]` cell already holds a good link, that link is the source. If it does not, stage the link you found into the `[ref]` cell, merged with what is there.
- **For every `fill` entry**, search for the value and stage it, or answer `unresolved` and say in plain words what you searched. Operating and construction rows matter most.
- **Open every link in `wiki_outside_links`** and record what came of it: `used`, `no_value`, `not_this_terminal`, `dead` or `blocked`. Never cite gem.wiki itself. `blocked` is allowed only after `python scripts/fetch.py <url> --head 2000` also failed.
- **Read every document you open to the end, for every column and for the sibling terminals too.** An article opened for the capacity often also states the owner, the cost or a new start date.
- **Check the industry reports for every terminal.** `batches/staging/<REGION>/_industry/<country>.json` holds every passage in the GIIGNL and IGU annual reports that names the country, its terminals or their vessels, with the PDF page and the link to cite. Compare each one with the live row: capacity, owner, vessel, start year, status. Stage a difference only when a newer or more specific source does not contradict the report. A report is one source, never enough alone for green, and two editions of the same table are weak support for each other. A terminal the reports leave out is a fact to note, not proof it was cancelled.
- **Read the national plans in full where they exist** (gas or energy master plan, regulator annual report, state company annual report) and search in the local language as well as English.
- **Check every step of the timeline**, not only the current status: each milestone year and each planned date in `_timeline`. A planned date that has changed is a NEW entry in `<slug>.timeline.json`, never an edit of the old plan, and needs a link that states the year.
- **A link you could not confirm is a concern for the qa file, never a removal.** One dead link on a site means checking your other links on that site.
- **Cite the page you actually read.** Never say a page loaded when it did not.
- A status change needs two independent sources for green. The rule of two independent sources per staged value stays as written above.
- **Web searches are one pool shared by every agent in the session.** Your prompt gives your share. Use the input file's links first. When your share is gone, stop searching, finish from what you have, and say so in your summary. "Not found" is not an allowed answer for something you did not get to search: write `unresolved` with "not searched, search share used up".

Rules the first sweep left out of this brief (each one is in the SOPs and was missed in an earlier batch):

- **An inferred shelved or cancelled status still needs a link.** Cite the evidence of dormancy (the newest article that shows activity, or the plan that no longer lists the project) in `Status [ref]` and in `ShelvedYear [ref]` or `CancelledYear [ref]`. Use the newest sign of activity as the anchor, not the first.
- **A year is the year the event happened**, taken from the body of the source. It is not the publication date and not a year in the link. A plan dated "36 months after work starts" has no year until a source says when work starts: do not add the months to today's date and stage the result.
- **A capacity range is recorded at its highest value**, a cost range at its middle. The range itself goes in the wiki text.
- **A power plant is not a terminal.** A plant fed by piped gas from a terminal goes in that terminal's `PowerPlantsSupplied`.
- **A tender cancelled, annulled or to be re-run is a status event.** Search for it by name ("tender cancelled", "re-tender", "fresh bids") for every proposed terminal that rests on a tender, and recheck the owner: a preferred bidder whose contract was never signed is not an owner.
- **Vessel names must agree with the LNG carriers tracker.** `carriers_tracker_vessels` in the input file gives that tracker's record for each vessel GEM names: name, IMO number, shipowner, operator. Stage `FloatingVesselName` to the carriers name when the two differ only by a prefix (GEM "Excelerate Exquisite", carriers "Exquisite"), and do it for every terminal in the country, not one. Where the two trackers disagree on the vessel owner, find out which is right, stage the fix here if GEM is wrong, and file a qa record with category `fsru_sync` naming the vessel, the IMO number and both values if the carriers tracker is wrong. A vessel GEM names that has since moved to another terminal is a vessel change: stage it.
- **Make the same fix everywhere it applies.** If a correction to one terminal (a renamed company, a vessel name form, a dead site link) holds for other terminals in your country, stage it on each.
- **An owner change changes the parent.** GEM draws `Parent` from the entity system. Say in the note which parent the new owner has, so the reviewer can check it after applying.
- **Every `unresolved` on a value GEM already holds is shown to the reviewer** under "not confirmed", with your `searched` text as written. Write it for them: what you read, and what it said instead. If the sources contradict the value, that is not `unresolved`: stage the correction, or stage a deletion when no value can be supported (factual columns only, never coordinates or an inferred status).
- `confirmed` needs a link with a passing entry in your verifier log. Pass the value itself as the token (the owner name, the number, the year), not a general word like "LNG".

Write `<slug>.coverage.json` as you go (save after every terminal, so a stopped run can resume):
`{"fields": [{"terminal_id","unit_id","field","verdict","source","searched"}], "wiki_links": [{"url","outcome","note"}], "validation": [{"terminal_id","unit_id","item","answer"}], "industry_reports": [{"terminal_id","report","outcome","page","note"}]}`
- one `fields` entry per `owed` entry, same `terminal_id`, `unit_id` and `field`. `verdict` is `confirmed` (`source` = the link that states the value), `staged` (a record in your updates file), `unresolved` (`searched` = what you tried) or `not_applicable` (`searched` = why).
- one `industry_reports` entry per terminal for `GIIGNL` and one for `IGU`. `outcome` is `used`, `agrees`, `conflicts` or `not_listed`. Give the PDF page and a note for all but `not_listed`.
- on a planned entry in `<slug>.timeline.json` (`sub_status` "planned"), add `data_source_year`: the year the plan was stated, normally the year the source was published. The database form asks for it.
- Do not also stage a blue "unchanged" record for each confirmed field. The coverage file carries that. Stage updates only for a changed value, a filled blank, or a `[ref]` cell that gains or loses a link.

Before `<slug>.done.json`, run `python scripts/sweep_coverage.py batches/staging/<REGION> <slug> --industry` and fix everything it lists. A country is not done while it prints anything owed.

`source_notes`, `issue`, `suggested_action` and `wiki_text` are read by a researcher on the review page. Follow `../gem-review-app/docs/notes_style.md`: short sentences, a first line that says what is proposed, then "- " lines, each source named for what it is with its full URL and where on the page the value is. No repo jargon, no arrows, no em-dashes.

## OUTPUT — write files, return terse
Write each NON-EMPTY list (skip empty ones) to
`batches/staging/<REGION>/<slug>.<type>.json`
where `<REGION>` is given in your task prompt (e.g. `europe`) and slug = lowercase country (e.g.
`germany`; for a country with spaces use a hyphen, e.g. `united-kingdom`). `mkdir -p` the region dir
first. Types: `updates`, `timeline`, `qa`, `wiki`, `entity`, `monitor`, `newterminals`, `newunits`. Each file is
a JSON list. Use `json.dump(..., ensure_ascii=False, indent=2)`. In a combined update+discovery sweep,
discovery-pass `qa`/`entity` findings go in `<slug>.disc.qa.json` / `<slug>.disc.entity.json` (the discovery
brief's convention) — YOUR update-pass files stay plain `<slug>.qa.json` / `<slug>.entity.json`.

AFTER all finding files are written, ALWAYS write `<slug>.done.json` LAST — even when you found
nothing: `{"slug": ..., "country": ..., "mode": "update", "summary": {"updates": N, "timeline": N, "qa": N,
"wiki": N, "entity": N, "monitor": N, "new": N, "escalation": false}}`. Sweep orchestrators use its
presence as the resume marker — a country without it is treated as never-run and re-dispatched.

Record schemas (keys EXACT):
- updates: {terminal_id,unit_id,terminal_name,unit_name,country,field_name(exact GEM header),old_value,new_value,confidence,source_tier,ref_field,ref_urls:[..],source_notes,scope_note,dropped_urls_dead:[..](only when a [ref] edit drops a proven-dead old URL),dropped_urls_banned:[..](banned-source removal: abarrelfull/gem.wiki),dropped_urls_wrong_project:[..](live page about a different project),dropped_urls_superseded:[..](live link whose source is kept at another address, or that states the old value; the note says which),researcher_initials:"AI-draft (sweep)"}
- timeline: {terminal_id,unit_id,terminal_name,unit_name,operation:"append",status,sub_status,year,part_of_year,notes(include the existing Postgres timeline you pulled + why this appends legally),source_url,confidence,legal_transition_check,researcher_initials:"AI-draft (sweep)"} — one entry per confirmed status transition, paired with its `updates` Status/anchor-year records; flag any non-monotonic transition (e.g. shelved→proposed) in `notes` for reviewer sign-off.
- qa: {category,terminal_id,unit_id,terminal_name,issue,severity:"high|medium|low",suggested_action,researcher_initials:"AI-draft"}
- wiki: {country,terminal_id,terminal_name,unit_id,topic,wiki_text,verification_status:"[CONFIRMED]|[UNVERIFIED — SINGLE SOURCE]|[CONFLICTING DATA]|[NOT FOUND]",source_urls:[..],researcher_initials:"AI-draft"} — each source_urls entry SHOULD be an object {url,title(article/page headline as published),publisher(opt),access_date:"YYYY-MM-DD"(opt, the date you accessed it)} so the workbook can emit a paste-ready {{cite web}} ref; a bare URL string is still accepted but builds only a bare <ref>url</ref>. You already have the title from reading the page — capture it.
- entity: {entity_name,entity_type,country_of_hq,parent_entity,rationale_for_new_entity,lookup_was_run,lookup_result_summary,referenced_by_terminals,referenced_by_units,researcher_initials:"AI-draft"}
- monitor: {country,candidate_name,sponsor_or_proposer,first_observed_batch:"<YYYY-MM> sweep" (the CURRENT batch month),last_observed_batch:same,current_state,missing_threshold_elements,watch_for,best_lead_url,notes}
- new_terminals / new_units: keys = exact GEM headers (read `build_new_terminals_sheet` ~L657 and `build_new_units_sheet` ~L699 in `scripts/build_review_package.py`); fill only sourced fields; optional `confidence_per_field` {Header:color}.

RETURN ONLY a terse summary (≤12 lines): country; #terminals reviewed; #updates (by color); #qa; #wiki; #monitor;
#new; escalation (true/false); 1-line headline; blockers. Do NOT paste the records.
