# Terminal polygons plan (2026-10-15)

Living plan for deriving an outline polygon for every built LNG terminal in the tracker, with automated tracing as the default, model judgment only at named points, a human review page as the final gate, and QGIS or geojson.io as the manual backup for the residual. Nothing here touches the live GEM database. The output is a separate geometry layer keyed by TerminalID.

Status: planned, not started. Decisions still open for Baird are listed in the last section.

## 1. Goal and scope

Produce one polygon per terminal that outlines the facility as built, with provenance that says where the polygon came from and who approved it. Counts below are from the export of 2026-09-10 (850 terminals, 1,281 unit rows) and will shift a little on a fresh pull.

| Terminal class | Terminals | Treatment |
|---|---|---|
| operating | 260 | in scope |
| construction | 67 | in scope, outline the works visible in imagery |
| idle, mothballed, retired | 22 | in scope if the structures still stand |
| proposed, shelved, cancelled | 501 | out of scope for the first pass |

Of the 349 in-scope terminals, roughly 75 are floating (FSRU, FLNG, FSU, by name). The export's FacilityType column only says import or export, so the floating split is a name heuristic until the universe builder classifies them properly.

Conventions, fixed before the pilot and written into the SOP:

- The outline is the facility fence line on land: tanks, liquefaction trains or regasification, utilities, flare, and the trestle out to the berth. The water area of the turning basin is excluded. Whether the jetty head and loading platform are inside the outline is decision A below.
- A floating terminal gets the jetty or berth polygon if a fixed structure exists. The vessel hull is never traced, because the vessel moves. A floating terminal with no fixed structure gets no polygon and a recorded verdict saying so.
- Import and export units that share one site and one fence share one polygon. Two TerminalIDs inside one fence (decision B) are a policy case, not something the pipeline resolves on its own.
- The key is TerminalID. Unit rows do not get their own polygons.
- A terminal whose GEM coordinate is approximate goes through the georeference SOP first. A polygon built around a wrong point is worse than no polygon.

## 2. Pipeline

Everything below is Python in a new `scripts/polygons/` package, with one entry point, per-estimator disk caches under `data/polygons/cache/` (gitignored), and a run record in `batches/run_records/` per run. A rerun after a convention change recomputes only what changed.

### 2.1 Universe builder (deterministic)

Pull a fresh export, roll unit rows up to TerminalID, classify built versus unbuilt by status, classify floating versus onshore from the name, OtherNames, the FSRU vessel fields, and the wiki text, and emit the worklist with the representative coordinate and its accuracy. Terminals with no coordinate or an approximate coordinate are listed separately and routed to the georeference SOP before they enter the estimators.

### 2.2 Four automated estimators

Each estimator yields a candidate polygon around the GEM point, or nothing, plus a score. None is trusted alone.

1. **OpenStreetMap polygon lookup.** Overpass query within 1.5 km for industrial landuse, storage tanks, piers, and harbor features. Keep the polygon containing the point, or the nearest one whose name or tags match the terminal. Highest quality where it exists. Fully automatic. Record the OSM way or relation id and its timestamp.
2. **Building and tank footprints.** Overture Maps buildings (which merge Microsoft, Google Open Buildings, and OSM) queried per bounding box through DuckDB, no bulk download. LNG tanks appear as large round footprints. Cluster footprints near the point, keep the cluster that is the terminal, take a concave hull, and buffer it by about 100 m. This approximates the fence line with no imagery at all.
3. **Built-up land cover component.** ESA WorldCover or Dynamic World at 10 m. Take the connected built-up component containing the point, clipped to the coastline. Coarse, global, and license-clean. Used as a sanity envelope for the other estimators more than as a final answer.
4. **Segment Anything on imagery.** The segment-geospatial package (samgeo) runs SAM or SAM2 on a fetched tile mosaic. A single point prompt tends to return one tank, so the useful modes are text prompts ("storage tank", "industrial facility", "jetty") through its LangSAM wrapper with the hits unioned, or everything-mode masks filtered to those overlapping estimator 2's cluster. Slowest and most fiddly. Run only where estimators 1 and 2 disagree or are missing.

Imagery for estimator 4 defaults to Sentinel-2 and, in the US, NAIP, both through the Planetary Computer STAC and both open for deriving data. Sentinel-2 at 10 m is coarse for a small import terminal but fine above about 50 ha. Esri World Imagery tiles are already fetched by the figure-georeferencing script and are sharper, but Esri's terms restrict deriving data from them, so Esri stays a flagged option until decision C is made.

### 2.3 Consensus and sanity bounds (deterministic)

- Compute pairwise intersection over union between candidates. If an OSM polygon exists and overlaps the footprint hull by more than about 0.6, accept OSM. If there is no OSM polygon but the hull, the land cover component, and the SAM mask agree, accept the hull. Record which rule fired. The thresholds are tuned on the pilot.
- Sanity bounds every accepted polygon must pass: the GEM point is inside it, the area is between about 2 ha and 20 km², it does not overlap a polygon of a different TerminalID, and it intersects the coastline or lies within 500 m of it. A failure sends the terminal to the model review step, never to the output.

### 2.4 Model review (see section 3 for the model roles)

- A vision grader scores every accepted polygon on a fixed 1 to 5 scale against the convention, with named failure codes: fence line not followed, jetty rule violated, neighbor swallowed, wrong site, offset, imagery too old.
- Contested grades get a second look with the full terminal record and every candidate in context.
- Terminals that still fail get a written diagnosis note that tells the human reviewer what is wrong and what the likely fix is, so the manual step is usually picking a candidate or nudging one, not tracing from scratch.

### 2.5 Human review page (section 4)

Every terminal that reaches this point, including the ones the automation accepted, is shown to a person on the review page with the polygon over satellite imagery. The person accepts, holds, rejects, or suggests. This is the final judgment. Nothing enters the published layer without a human accept.

### 2.6 Manual backup

Only rejects and suggests that cannot be satisfied by picking an existing candidate reach QGIS or geojson.io. The pipeline writes a GeoJSON per such terminal with every candidate layered and the GEM point marked, and the SOP says how a traced polygon comes back in (a file drop in the staging dir with the reviewer's initials, picked up on the next build).

### 2.7 Output

One GeoPackage and one GeoJSON under `data/polygons/`, keyed by TerminalID, with these columns: geometry, area_ha, source (osm, hull, sam, manual), source_ids, imagery_product, imagery_date, consensus_rule, consensus_scores, grade, grade_codes, diagnosis, review_call, reviewer, reviewed_at, and build_run. A provenance JSONL alongside it carries every model call (section 3). Where the layer is published and under which license is decision D.

## 3. Where model judgment enters, and which tier

Most of the pipeline is deterministic geometry and stays that way, so a rerun gives the same answer. Model judgment enters at the points below. The tiers follow the global dispatch rule: the cheapest model that is genuinely good enough, with the open-ended calls on Opus and nothing on Fable by default.

| Step | Nature of the call | Tier |
|---|---|---|
| Universe build, OSM query, footprint clustering, land cover, SAM, consensus scoring, sanity bounds, output | Deterministic rules | No model |
| Floating versus onshore when the name and vessel fields are silent | Classify from the record text, bounded | Haiku |
| OSM candidate matching when several polygons qualify, or the OSM name is in a local script | Multilingual name matching against the terminal name, OtherNames, owner | Sonnet |
| Picking which footprint cluster is the terminal when a refinery or port sits next door | Vision, labeled candidates A, B, C on one rendered panel | Sonnet |
| Grading each accepted polygon against the convention rubric | Vision, fixed 1 to 5 scale with named failure codes | Sonnet |
| Second look at contested grades, with the full record and all candidates in context | Open reasoning about an ambiguous site | Opus |
| Diagnosing each residual terminal and writing the fix note for the human | Open reasoning, writes prose a person acts on | Opus |
| Recommending a policy when the convention itself breaks (shared fence for two TerminalIDs, terminal inside a petrochemical complex) | Scope judgment, drafts a memo | Opus drafts, Baird decides |
| Orchestration, threshold tuning after the pilot, SOP writing | Session work | Whatever the session runs |

Escalation rules:

- Sonnet to Opus when a grade is 3, when Sonnet emits the neighbor-ambiguity or convention-unclear code, or when two Sonnet calls on the same terminal disagree.
- Opus to human when Opus cannot pick among candidates under the stated convention, or when its recommendation would change the convention. Those land on the review page with the diagnosis note attached.
- Never a model for accepting a polygon outright. A grade of 4 or 5 is necessary but not sufficient. The sanity bounds still have to pass, and the human review page is still the gate.

How the roles are built in:

- One role table in the package maps each judgment role to a model ID and a prompt version. The tiers are `claude-haiku-5-5`, `claude-sonnet-5-5`, and `claude-opus-5-5`. Changing a role's tier is a one-line edit, and the pilot can rerun one role on another tier for comparison.
- Every model call writes the role, model ID, prompt version, inputs hash, raw output, and the rule that consumed it into the terminal's provenance record.
- Calibration before trust. In the pilot a human grades every panel independently, and the run reports agreement per role and per failure code. If the grader's agreement is poor, the first fix is the rubric and the panel rendering, not a tier upgrade.
- Responses are cached by inputs hash, so a rerun after a convention tweak only recomputes what changed. The whole built set is a few hundred Sonnet calls and a few dozen Opus calls.
- When the client code is written, load the Claude API reference skill first so model parameters and image handling come from current docs.

## 4. Review page

**Note, 2026-12-28:** the shared app no longer has a suggest button, its form, or the `suggestPrefill` hook. `suggest` is still a stored decision value, so the candidate pick and polygon editor described below would need their own controls, the way pipelines' "accept candidate" has.

The final judgment phase is a review page on a claude.ai artifact, built on the shared review app in `../gem-review-app`, the same way the GOGPT and pipelines pages are. A reviewer sees the polygon over satellite imagery next to the terminal's record, and calls it accept, hold, reject, or suggest. The core already owns those four calls, the decision log, undo, initials, filters, keyboard map, and the artifact store, so the new work is one tracker config, one page extension, and one dataset builder.

### 4.1 What lives where

- `gem-review-app/trackers/lng_polygons/`: `config.py` (a TrackerConfig with one line kind, `polygon`, the reject reason vocabulary, and the note rules) and `web/ext.js` plus `web/ext.css` (the map panel, candidate toggles, and the suggest editor, registered through the existing hook points: `lineBody`, `lineControls`, `cardContext`, `suggestPrefill`, `keys`, `help`).
- `lng-terminals-researcher/review_app/`: `review_data.py` (builds the dataset from `data/polygons/` and the provenance file), the shims that bind the core to the tracker config, `ledger.py` and `pull.py` for the decision log, `artifacts.json` with the live page entry, and `build_all.py` for the staleness check and the mark-published step. This mirrors the pipelines consumer.
- The core never names the tracker, and nothing in the tracker folder is reachable without the core.

### 4.2 The card

One card per terminal. The context line carries name, TerminalID, country, status, facility type, owner, and capacity. The card body is the map and a side panel:

- **Map.** Leaflet loaded from cdnjs, satellite basemap, the GEM point as a marker, the proposed polygon as the primary layer, and each other candidate (OSM, hull, land cover, SAM) as a toggleable dashed layer in a fixed color per estimator. The map opens zoomed to the proposed polygon with a margin. A scale bar and the polygon area in hectares are always visible.
- **Basemap choices.** Esri World Imagery for the default view, Esri Wayback for dated imagery when the terminal is under construction or recently changed, and the EOX Sentinel-2 cloudless layer as the open alternative. All three are display-only here, with attribution.
- **Side panel.** The unit list from the export, the winning consensus rule and scores, the vision grade with its codes, the Opus diagnosis note if there is one, the imagery product and date behind the SAM candidate, and a link to the OSM feature if one was used. Plain language throughout.
- **Calls.** Accept, hold, reject, suggest, with the core's keyboard shortcuts. Reject requires a reason from the controlled vocabulary (wrong site, swallows neighbor, jetty rule, too small, too large, offset, imagery too old, not a fixed structure) plus a free note. Hold takes an optional note. Suggest offers two forms: pick another candidate layer as the answer, or edit the polygon in place with Leaflet-Geoman (also from cdnjs) and save the edited GeoJSON as the suggested value. A suggest that cannot be done in the browser gets the note and goes to the QGIS residual.

### 4.3 Data flow

- `review_data.py` reads the GeoPackage and provenance, builds one card per terminal with the polygon and candidates as GeoJSON, and the single-file builder embeds the dataset as the usual gzip blob. A few hundred terminals with four candidates each is a few megabytes, well under the artifact size limit.
- Decisions are written to the artifact database through the existing static store adapter, pulled back into `review_app/review_log.jsonl` by `pull.py`, and reduced latest-wins into `review_decisions.json`.
- A consumer script applies decisions to the layer: accept marks the polygon final with reviewer and time; reject records the reason and sends the terminal back through the pipeline with that reason as a hint (a "swallows neighbor" reject, for example, reruns estimator 2 with a tighter cluster radius before any model call); hold leaves it pending; a suggest that picks a candidate promotes that candidate; a suggest with an edited geometry becomes the polygon with source `manual` and the reviewer's initials.
- The page is republished from the work profile after each rebuild, and `artifacts.json` records what it was built from, so the staleness check in `gem-review-app/docs/refresh.md` covers this page too.

### 4.4 Two things to test in the pilot before committing to the design

- Whether live satellite tiles load inside the artifact sandbox. If the sandbox blocks external image hosts, the fallback is pre-rendered imagery chips per terminal, uploaded through the artifact's asset store rather than embedded in the page, and the in-browser suggest editor loses its basemap and falls back to the QGIS residual more often.
- Whether the in-browser editor is pleasant enough to replace QGIS for small nudges. If not, suggest becomes candidate-pick only, and every geometry edit goes to QGIS.

## 5. Tools

- Python: geopandas, shapely, pyproj, rasterio, scikit-image (the repo's `geo` extra already covers the first two); osmnx or raw Overpass requests with a disk cache; duckdb and the overturemaps package; pystac-client and planetary-computer; segment-geospatial with PyTorch and the SAM weights in their own optional extra, since the rest of the pipeline must run without it; matplotlib for contact sheets; the Anthropic SDK for the model roles.
- Shared review app: `../gem-review-app` core, plus Leaflet and Leaflet-Geoman from cdnjs on the page.
- Manual backup: QGIS with the QuickMapServices plugin, or geojson.io.
- Existing repo pieces reused: the Natural Earth loaders in `scripts/coord_country_check.py` for the country and coastline checks, the Esri tile fetching in `scripts/georeference_figure.py` for contact sheets, the georeference SOP for approximate coordinates, and the run record convention.

## 6. Phases

1. **Settle decisions A to D** below and write the conventions into a draft `docs/sops/polygons.md`.
2. **Pilot, about 30 terminals** across Japan, the United States, and China: build the universe, run all four estimators, tune the consensus thresholds, calibrate the Sonnet grader against a human grade on every panel, measure how many terminals each rule accepts, and measure the manual residual. Build the review page for the pilot set and run the two sandbox tests in 4.4.
3. **Georeference pass** on the in-scope terminals with approximate coordinates, through the existing SOP.
4. **Full build** on the built set, model review, review page republished with the full set, human review.
5. **Residual** through QGIS or geojson.io, re-imported, rebuilt, re-reviewed.
6. **Close out**: the SOP finalized, a workflows section and router row added, the run record written, the layer published per decision D.

## 7. Decisions for Baird

- **A. Jetty rule.** Is the jetty head and loading platform inside the outline, or does the outline stop at the shoreline end of the trestle? Pick one; it is the main source of inconsistency between tracers and between estimators.
- **B. Shared fence.** When two TerminalIDs sit inside one fence (co-located import and export recorded as separate terminals, or a terminal inside a petrochemical complex), do both get the same polygon, or does one get the polygon and the other a pointer?
- **C. Imagery for deriving data.** Sentinel-2 and NAIP are open. Esri World Imagery is sharper but its terms restrict deriving data. Google explicitly prohibits it. The review page can display Esri tiles either way; the question is what the SAM estimator and the in-browser editor may trace from.
- **D. License and home of the layer.** OSM-derived polygons are ODbL, with attribution and share-alike. GEM data is CC BY 4.0. The layer probably has to ship separately under ODbL rather than merged into the tracker. Also where it lives: this repo under `data/polygons/` by default, and the maps repo is not ours to write to.
