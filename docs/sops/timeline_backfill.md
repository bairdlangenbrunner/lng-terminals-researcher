# LNG Terminals Timeline Backfill SOP

Last revised: 2026-12-03 (rev 1). Replaces the missing-year ref-sweep (`ref_sweep.md` and `refsweep_missing_year.py`, both removed), which read the old `status_timeline` table.

A read-only research pass that fills gaps in LNG unit timelines and stages the results in the shape the data team needs for a bulk load. The agent never writes to the live database.

## §1 The timeline model this workflow serves

Since the 2026-11-05 migration, a unit's timeline is two tables. `scripts/timeline_db.py` has the detail; `fetch_timeline.py <UnitID>` shows both for one unit.

- **Milestones** (`milestone_timeline`) are things that happened: proposed, FID, construction, operating, idled, mothballed, retired, shelved, cancelled. Every row has a year. Part of year is a month name, Q1 to Q4, or H1/H2. Only shelved and cancelled carry a substatus (confirmed, inferred 2 y, inferred 4 y). There is no planned substatus any more.
- **Planned dates** (`scheduled_events_timeline`) are things a source said would happen: a target for operating (planned start), FID, construction, or retirement. Each row is one stated plan: the target date, the date of the source that stated it (`dataSourceYear`, `dataSourceMonthOrHalfYear`), a withdrawn flag with its own date, and sources. A slip is a new row. The old row stays.
- The old `status_timeline` table only holds rows for deleted LNG units. Nothing reads it.

How the app orders and reads them. Checked against the GEM-project-db Django code on 2026-12-03 (main `3827e3a`: `powerplant_views.event_timeline_order`, `timeline_status.py`, `project_display.lng_*`, `load.py`). `timeline_db.timeline_order` is a port of it, and it reproduces the stored order of every live LNG unit's milestones (1,297 units) and planned dates (602 units).

1. **`order` is generated on every save, never set by hand.** Milestones sort by event date. A bare year sorts before any month, quarter or half of that year. Rows on the same date sort by row id, which is creation order. There is no stage tie-break between dated rows. Undated rows slot in by the LNG lifecycle (proposed, FID, construction, shelved, cancelled, operating, idled, mothballed, retired), and a `makeCurrent` row (only ever undated) goes last.
2. **The current status is the `makeCurrent` milestone, else the last milestone by `order`, never FID.** A backfilled milestone can change it. The common way is a year-only date in the same year as the current milestone: the new row has the higher id, so it sorts last. A finding can also show that GEM's status is simply out of date. Either way the build keeps the finding and puts it on the conflicts sheet with the status before and after, for a person to decide. It is never dropped.
3. **Planned dates sort by the date of the source that stated them**, falling back to the planned date. A plan is a pair: "on [source date], the developer said [event] would happen in [target date]". The research has to capture both.
4. **The export's original and latest planned years** (start, FID, construction) count only plans with a source year when any plan for that status has one, ordered by source year. Only when none has one do they fall back to the planned year. So dating one plan in a chain drops that status's undated plans out of these columns until they are dated too. The build reports this per change.
5. **Since every migrated milestone has a year, there are no "missing years" left to fill.** The gaps now are missing milestones and undated plans.

## §2 Jobs and default scope

`timeline_backfill.py extract` finds gaps per unit, by the unit's current status:

| Job | Gap | Units |
|---|---|---|
| `milestones` | a proposed, construction or operating milestone the unit must have had; FID is looked for but never counted as a gap, since not every project reports one | operating, idled, mothballed and retired units need proposed, construction and operating. Construction units need proposed and construction. Proposed units need proposed. |
| `source-dates` | a planned date with no source date | every in-scope unit |
| `plan-history` | the dated history of planned start, FID and construction targets | in-scope units, only when asked for (`--jobs …,plan-history`) |

Defaults, agreed with Baird on 2026-12-03:

- **Statuses:** operating, idled, mothballed, retired, construction, proposed. Shelved and cancelled are left out (add them with `--statuses`).
- **Start-year cutoff:** operating, idled, mothballed and retired units that started before 2015 get no milestone or plan-history gaps (`--min-start-year 2015`). Their source-date gaps stay in. Older terminals' proposal dates are often not findable online.
- **Jobs:** `milestones,source-dates`. Plan history is the expensive job; turn it on for a pilot or a chosen scope.

On 2026-12-03 the defaults gave 368 terminals and 543 units: 167 missing proposed milestones, 111 missing construction milestones, 264 optional FID look-ups, and 801 undated plans. Adding plan history brings it to 410 terminals, with 629 units to rebuild.

Not research targets: `inferred 2 y` shelved and `inferred 4 y` cancelled milestones (GEM's own inference, with no real event to date), and planned FIDs with no source (the methodology says delete these).

## §3 Steps

1. **Extract.** From `scripts/`, with `GEM_READONLY_DB_URL` set:
   `python timeline_backfill.py extract --output ../batches/staging/timeline-backfill-<stamp>` (stamp via `TZ=America/New_York date "+%Y%m%d_%H%M_ET"`). Narrow it with `--countries`, `--terminals <plant ids>`, or `--sample N --seed S`. It writes one `shard_NN.json` per few terminals (`--terminals-per-shard`, default 5), the shared `BRIEF.md`, `_index.json` with gap counts, and `meta.json` (workflow `timeline_backfill`). Each shard carries every unit's full milestones and plans, with cited sources and their stored publication dates.
2. **Research.** One subagent per shard, reading `BRIEF.md`. Choose the model at dispatch time (Model selection block in `docs/workflows.md`). The source-dates job is mostly reading a date off a cited page; the milestone and plan-history jobs need real searching. Every gap gets exactly one finding (FOUND, NOT_FOUND or CONFLICT); extra finds (an FID, an extra plan) have a blank `gap_id`. Every URL passes `url_verifier.py` with the year plus a token seen on the page. Agents write `shards/<shard>_result.json` incrementally. Resume a stalled agent rather than restarting it.
3. **Build.** `python timeline_backfill.py build --dir ../batches/staging/timeline-backfill-<stamp>` (add `--loader-notes` to copy researcher notes into the load file). It re-reads the live timelines, then for each finding:
   - checks statuses, sub-statuses, parts of year, plausible years, a plan's target not before its announcement, at least one verified source, and no banned sources;
   - drops anything that already happened in the database since extract (a plan row that now has a source date, a milestone that now exists);
   - works out what each new milestone does once the database re-sorts the timeline. If it changes the current status, or puts the years out of order (proposed after construction, construction after operating), it goes on the conflicts sheet with the reason. Otherwise it goes in the load file. A same-year ordering risk is flagged on the change (`same_year_warning`): give it a month if the source has one;
   - turns a "new" plan that matches an existing undated plan into a source-date fill for that row, drops exact duplicates, and records how each plan change moves the export's original and latest planned years;
   - matches every source URL against `data_source` so the loader reuses existing sources.
4. **Second pass (optional).** Put research for the not-found gaps you think are findable in `shards_p2/` with the same `gap_id`s; `build` overlays them.
5. **Review.** A researcher reads `timeline_backfill_review.xlsx`: conflicts first, then a spot check of the changes. Copy the reviewed workbook to `batches/deliverables/`.

## §4 Outputs

| File | What it is |
|---|---|
| `load/milestone_timeline_table.csv` | New milestones in the exact format of `load.py`'s `load_milestone_timeline`: `unit_id` (G-prefixed), `status`, `substatus`, `eventYear`, `eventMonthOrHalfYear`, `makeCurrent`, `statusDatasource` (JSON list of URLs), `notes`. No `order`: the loader's processing pass generates it. |
| `load/data_source_table.csv` | Source URLs not yet in `data_source` (`url`, `publicationDate`, `urlArchived`). The loader only links URLs already in the table, so these load first. |
| `load/scheduled_events_changes.csv` | New plans and source-date fills for existing plans, with `existing_row_id` and a `row_snapshot` of the row as it was. `load.py` has no loader for planned dates, so this needs one from the data team. |
| `changes.csv` | Every change ready to load, with the evidence, the status before and after, same-year warnings, and the export's planned years before and after. |
| `conflicts.csv` | Findings a person must decide, with `conflict` (`status_change`, `order`, `check`, `duplicate`, `researcher`) and `problem`. Status changes are kept here in full. |
| `not_found.csv` | Gaps with no result, with what was searched. |
| `timeline_backfill_review.xlsx` | All of the above as sheets, confidence colored. |
| `results.json` | The agents' raw findings. |

The workflow only adds rows or fills blank fields; it never edits or deletes an existing value.

## §5 Before any bulk load (for the data team)

- **Milestones:** `load/milestone_timeline_table.csv` goes through `load.py` after `load/data_source_table.csv`. Approved conflicts can be moved into it by hand.
- **Planned dates:** there is no loader. It needs one that fills `dataSourceYear` / `dataSourceMonthOrHalfYear` on existing rows (checking `row_snapshot` first) and adds new rows, then re-saves each plant so `order` is regenerated.
- **Batch tag.** Ask whether a load can be tagged so it can be found or reversed later.
- **Pilot first.** Load one small batch, re-pull, and check with `fetch_timeline.py` and the export before loading the rest.

## §6 Open questions (for Baird and Rob)

The methodology doc still describes the old single timeline. Its own to-do list says the timeline instructions need rewriting for the milestone and scheduled tables and the move to ordering events by date. Until it does, these rules are working defaults:

- **Withdrawn.** The workflow does not mark superseded plans as withdrawn. The Django model says the same: withdrawn is "a plan that stopped applying without being replaced", ticked on the existing row, and "a plan with a new year is still a new row". Settled by the model, listed here only so the methodology doc says it too.
- **Which source date.** A source-date fill uses the earliest verifiable source stating the same target, not necessarily the source already cited. Confirm.
- **Vague dates.** "Early", "mid", "late" and "end of" a year get no part of year; the phrase goes in `date_phrase`. Confirm, or pick a mapping.
- **FSRU construction.** Whether construction for an FSRU project means work on the jetty and onshore connection, or the vessel conversion. Agents note which they found.
- **Notes.** Whether timeline `notes` are ever shown publicly, before any are loaded.

## §7 Hard rules

- Read-only. Zero edit footprint on the live database.
- Every URL passes `url_verifier.py` with the year plus an on-page token. Never gem.wiki, globalenergymonitor.org, abarrelfull, theodora.com or any wikidot page.
- Event years come from the sentence stating the event, never the article date or the URL. A plan's source date is the article date.
- A phase or train needs dates for that phase or train, not the terminal's first one.
- Notes are plain sentences for researchers (`BRIEF.md` "Notes" rules).

## §8 Pause and ask

- More than about a third of findings in a batch end up in conflicts: the brief or the rules are probably wrong, not the research.
- A whole class of existing rows looks wrong (for example, plans whose cited source doesn't state the target): that is a data issue for the data team, not a research batch.
- `GEM_READONLY_DB_URL` is unset or unreachable. There is no export fallback for timeline data.
