#!/usr/bin/env python3
"""
timeline_backfill.py — extract + build for the timeline backfill workflow.

Replaces refsweep_missing_year.py (the missing-year ref-sweep), which read the
old status_timeline table. That table holds no live LNG rows since the
2026-11-05 migration, and in the new tables every milestone has a year, so
"entries with no year" no longer exist. The gaps now are different:

  milestones    a unit is missing a milestone it must have had (an operating
                unit with no proposed or construction milestone, a construction
                unit with no proposed milestone). FID is looked for too, but is
                never counted as a gap.
  source-dates  a planned date (scheduled_events_timeline row) has no date for
                the source that stated it, so a chain of slipped dates can't
                show when each delay was announced. 1,117 rows from the Nov 5
                bulk load are like this.
  plan-history  (optional, expensive) reconstruct the dated history of a unit's
                planned start / FID / construction targets.

See docs/sops/timeline_backfill.md for the procedure and timeline_db.py for
the two-table model and how the export reads it. Read-only: nothing here
writes to the GEM database.

  extract  Query the DB, find gaps per unit, group them by terminal into
           shards, and write the shared BRIEF.md plus _index.json.

    python timeline_backfill.py extract --output ../batches/staging/timeline-backfill-<stamp> \
        [--jobs milestones,source-dates] [--min-start-year 2015] [--countries "Ghana,Spain"] \
        [--terminals PLANT_ID,...] [--sample 20 --seed 1] [--terminals-per-shard 5]

  build    Merge shards/*_result.json (+ shards_p2/ overlay), re-read the live
           timelines, validate every finding, place backfilled milestones in
           chronological order, and write the load-shaped staging files:
           timeline_changes.csv, sources.csv, conflicts.csv, not_found.csv,
           results.json and timeline_backfill_review.xlsx.

    python timeline_backfill.py build --dir ../batches/staging/timeline-backfill-<stamp>
"""
import argparse
import csv
import glob
import json
import os
import random
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import timeline_db as tdb  # noqa: E402

DEFAULT_JOBS = ("milestones", "source-dates")
DEFAULT_STATUSES = ("operating", "idled", "mothballed", "retired", "construction", "proposed")
OPERATING_CLASS = ("operating", "idled", "mothballed", "retired")
DEV_CLASS = ("proposed", "construction")
OUTCOMES = ("FOUND", "NOT_FOUND", "CONFLICT")
KINDS = ("milestone", "plan", "plan_source_date")
TIERS = ("high", "medium", "low")
EXTRA_BANNED = ("theodora.com", "wikidot.com")


def banned_domains():
    try:
        from build_review_package import BANNED_CITATION_DOMAINS
    except Exception:  # keep build usable if that module's imports break
        BANNED_CITATION_DOMAINS = ("abarrelfull", "gem.wiki", "globalenergymonitor.org")
    return tuple(BANNED_CITATION_DOMAINS) + EXTRA_BANNED


BRIEF_TEXT = r"""# Timeline backfill brief — LNG terminal milestones and planned dates

You research dated events for a few GEM LNG terminals and stage what you find with
verified sources. Read-and-stage only. You never touch the live database.

Verifier: `python scripts/url_verifier.py "<url>" "<token1>" "<token2>"` from the repo root.

## How GEM stores a unit's timeline (read this first)

Each unit has two lists. Your shard shows both for every unit.

1. **Milestones** are things that happened: `proposed`, `FID`, `construction`,
   `operating`, `idled`, `mothballed`, `retired`, `shelved`, `cancelled`. Each has a
   year, an optional part of year, and sources. The database sorts milestones by
   date, and the LAST one (never FID) is the unit's current status. You never set
   the order. You find dates; the build script works out what each one does to the
   timeline.
2. **Planned dates** are things a source said would happen: a target for `operating`
   (the planned start), `FID`, `construction`, or `retired`. Each plan records the
   target date AND the date of the source that stated it. When a project slips, a new
   plan is added; the old one stays. So a plan is a pair: "on [source date], the
   developer said [target] would happen in [target date]".

Keep the two apart. "Construction began in March 2019" is a milestone.
"Construction is expected to start in 2019", said in a 2017 article, is a plan with
target 2019 and source date 2017.

## Your gaps

Each unit lists `gaps`. Every gap needs exactly one finding in your output, with its
`gap_id`, even when you find nothing (`outcome: "NOT_FOUND"` with a plain reason).

### `job: "milestones"`: find when the milestone happened

- `proposed`: the year the project was first put forward with a sponsor, a location
  and a concrete step (an announced plan, a tender, a permit application, a
  feasibility study that is moving forward). Not a vague government wish list.
- `construction`: the year it was reported under construction, the groundbreaking,
  or the contractor's notice to proceed. Site preparation alone does not count.
- `operating`: commercial operations. If only the first cargo or commissioning is
  dated, use it and say so in the notes.
- `FID` (optional gap): only an explicitly reported final investment decision. Most
  projects never report one. Don't infer it from construction starting.
- For a unit that is one phase or train of a bigger terminal, the date must be for
  THIS phase or train. A terminal's first train opening in 2016 doesn't date train 4.
- If the unit already has a milestone of that status in the database with a
  different year than you find, report `outcome: "CONFLICT"` with your evidence.
  Never stage a second copy.

### `job: "source-dates"`: date a planned date that is already in the database

The gap names an existing plan row (`existing_row_id`), its target, and the sources
already cited for it. Find the date of the EARLIEST source you can verify that states
this same target for this unit. Start with the cited source: check that it states the
target and read its publication date from the page (byline date, dateline, or the
document's own date; for a dead page, the Wayback copy's page date, not the capture
date). Then look briefly for an earlier source stating the same target. Report
`kind: "plan_source_date"` with `announced_year` and `announced_part`. If the cited
source does not state that target at all, say so in the notes and look for one that
does.

### `job: "plan-history"`: rebuild the planned-date history

Find dated statements of target dates for this unit: planned start, planned FID,
planned construction start. Work forward in time from the proposal. Good sources:
company annual reports and investor presentations year by year, SEC filings for US
developers, regulator dockets (in the US, FERC applications and requests to extend
construction deadlines, and DOE export approvals), Wayback captures of the project
page across years, and trade press. Record one `kind: "plan"` finding each time the
stated target CHANGED, plus the first statement of each target. Aim for at least one
dated statement per calendar year the project was active, where one exists. If a
target you find matches an existing plan row that has no source date, report it as a
`plan_source_date` for that row instead of a new plan. Don't repeat a plan already in
the database with the same target and source year.

### If the unit's current status looks wrong

GEM's status can be out of date. If your research shows the unit is really in a
different state (it started operating, construction began, it was shelved or
cancelled, it was idled or retired), report it as an extra milestone finding
(`gap_id: ""`, `kind: "milestone"`) with the status, its date and sources, and say
in the notes that it changes the current status. Never leave it out because it
disagrees with GEM. A shelved or cancelled finding needs a source saying so
(`substatus: "confirmed"`); GEM's own inferred statuses come from the absence of
news and are never researched.

## Dates

- `year` / `announced_year`: 4-digit years. The event year comes from the sentence
  stating the event, never the article's publication date or the date in the URL.
  The announced year IS the publication date of the source stating the plan.
- Parts of year: a full month name (`March`), `Q1`-`Q4`, or `H1`/`H2`. Use the finest
  the source gives. It matters: the database sorts a bare year BEFORE any month of
  that year, so "construction 2019" with no month would sort ahead of "proposed
  March 2019". "First half" is `H1`, "third quarter" is `Q3`. "Early", "mid",
  "late" or "end of" a year: leave the part blank and quote the phrase in
  `date_phrase`.
- Always fill `date_phrase` with the exact words from the source that give the date.

## Sources (non-negotiable)

1. Never cite gem.wiki or globalenergymonitor.org (circular), abarrelfull, theodora.com
   or any wikidot.com page. Anything that only republishes GEM isn't independent.
2. Never invent a URL. No verifiable date means `NOT_FOUND`.
3. Every URL must pass the verifier with the 4-digit year AND one token you saw on
   the page (terminal, company or city name):
   `python scripts/url_verifier.py "<url>" "2019" "Golden Pass"`.
   A page that loads but lacks the year is not a source.
4. Two independent sources (different publishers, not one story reprinted, not two
   copies of one document) = `tier: "high"`. One primary source (company, regulator)
   = `medium`. One weaker or partly conflicting source = `low`.
5. Search in the country's language when English sources are thin. Record
   `language` per source.
6. Record each source's publication date when the page shows one.

## Output

Write `shards/<your shard name>_result.json`: a JSON list of findings. Rewrite the
file every few findings so nothing is lost if you are interrupted. Each finding:

```json
{
  "gap_id": "g0012",               // "" for an extra find (a plan or FID you weren't asked for)
  "pu_id": 100002022702,
  "kind": "milestone",             // milestone | plan | plan_source_date
  "outcome": "FOUND",              // FOUND | NOT_FOUND | CONFLICT
  "status": "construction",        // the milestone status, or the plan's target status
  "substatus": "",                 // only "confirmed" for a dated shelved/cancelled milestone
  "year": 2019, "part_of_year": "",           // event date, or the plan's target date
  "announced_year": null, "announced_part": "",// plans and plan_source_date only
  "existing_row_id": null,         // plan_source_date: the row from the gap
  "date_phrase": "construction began in February 2019",
  "tier": "high",
  "sources": [
    {"url": "https://...", "publication_date": "2019-02-05", "verified": true,
     "tokens": ["2019", "Golden Pass"], "language": "en"}
  ],
  "notes": "Plain sentences. What the date refers to and how you confirmed it."
}
```

Notes are read by researchers, not machines: short sentences, one idea each. Name
sources by what they are ("a Qatar Energy press release from February 2019"). Spell
out abbreviations. No arrows, no em-dashes. When nothing was found, say what you
searched.

When done, confirm the file parses, then reply in two lines: counts by outcome, and
anything the researcher should look at.
"""


# ---------------------------------------------------------------- extract

def _actual_start(milestones):
    ys = [int(m["year"]) for m in milestones if m["status"] == "operating" and m.get("year")]
    return min(ys) if ys else None


def build_tasks(units, timelines, jobs, statuses, min_start_year, plan_history):
    """Group gap-bearing units by terminal. Pure apart from its inputs."""
    terminals = {}
    n = 0
    for u in units:
        tl = timelines.get(u["pu_id"], {"milestones": [], "scheduled": []})
        cur = tdb.current_milestone(tl["milestones"])
        status = cur["status"] if cur else ""
        if status not in statuses:
            continue
        start = _actual_start(tl["milestones"])
        unit_jobs = set(jobs)
        ph_statuses = ()
        if status in OPERATING_CLASS and min_start_year and (start is None or start < min_start_year):
            unit_jobs.discard("milestones")
            unit_jobs.discard("plan-history")
        if plan_history:
            ph_statuses = DEV_CLASS + OPERATING_CLASS
        gaps = tdb.find_gaps(status, tl["milestones"], tl["scheduled"], unit_jobs, ph_statuses)
        if not gaps:
            continue
        for g in gaps:
            n += 1
            g["gap_id"] = f"g{n:05d}"
        t = terminals.setdefault(u["plant_id"], {
            "plant_id": u["plant_id"], "terminal": u["terminal"], "country": u["country"],
            "units": []})
        t["units"].append({
            "pu_id": u["pu_id"], "unit_id": f"G{u['pu_id']}", "unit": u["unit"],
            "fuel_type": u["fuel_type"], "current_status": status,
            "actual_start_year": start,
            "milestones": tl["milestones"], "scheduled": tl["scheduled"], "gaps": gaps})
    return list(terminals.values())


def cmd_extract(args):
    jobs = tuple(j.strip() for j in args.jobs.split(",") if j.strip())
    bad = set(jobs) - {"milestones", "source-dates", "plan-history"}
    if bad:
        sys.exit(f"unknown job(s): {sorted(bad)}")
    statuses = tuple(s.strip() for s in args.statuses.split(",") if s.strip())
    with tdb.get_engine().connect() as conn:
        units = tdb.fetch_units(conn)
        if args.countries:
            want = {c.strip().lower() for c in args.countries.split(",")}
            units = [u for u in units if (u["country"] or "").lower() in want]
        if args.terminals:
            want = {int(x) for x in args.terminals.split(",")}
            units = [u for u in units if u["plant_id"] in want]
        timelines = tdb.fetch_timelines(conn, [u["pu_id"] for u in units])
    terms = build_tasks(units, timelines, jobs, statuses, args.min_start_year,
                        "plan-history" in jobs)
    if args.sample:
        random.Random(args.seed).shuffle(terms)
        terms = terms[:args.sample]
    if not terms:
        sys.exit("no gaps found for this scope — nothing to extract.")

    out = Path(args.out)
    (out / "shards").mkdir(parents=True, exist_ok=True)
    per = max(1, args.terminals_per_shard)
    shards = []
    for i in range(0, len(terms), per):
        chunk = terms[i:i + per]
        name = f"shard_{len(shards) + 1:02d}"
        (out / f"{name}.json").write_text(json.dumps(
            {"shard": name, "brief": "BRIEF.md", "terminals": chunk},
            indent=2, ensure_ascii=False, default=str))
        ng = sum(len(u["gaps"]) for t in chunk for u in t["units"])
        shards.append({"name": name, "terminals": len(chunk), "gaps": ng})
    (out / "BRIEF.md").write_text(BRIEF_TEXT)
    gap_counts = Counter(g["job"] + (":" + g["status"] if g["status"] else "")
                         for t in terms for u in t["units"] for g in u["gaps"])
    index = {"extracted": date.today().isoformat(), "jobs": jobs, "statuses": statuses,
             "min_start_year": args.min_start_year, "countries": args.countries,
             "sample": args.sample, "seed": args.seed,
             "terminals": len(terms),
             "units": sum(len(t["units"]) for t in terms),
             "gaps": dict(sorted(gap_counts.items())), "shards": shards}
    (out / "_index.json").write_text(json.dumps(index, indent=2))
    meta = out / "meta.json"
    if not meta.exists():
        meta.write_text(json.dumps({
            "scope_slug": out.name, "workflow": "timeline_backfill", "tier": None,
            # global scope: a timeline pass is not a per-country freshness update
            "countries": ["*"],
            "areas": sorted({t["country"] for t in terms if t["country"]}),
            "started": date.today().isoformat(), "built": None, "applied": None,
            "status": "in_progress", "run_record": None,
            "notes": f"jobs={','.join(jobs)} min_start_year={args.min_start_year}"}, indent=2))
    print(f"extracted {index['gaps']} gaps")
    print(f"  {len(terms)} terminals, {index['units']} units -> {len(shards)} shards in {out}")
    for k, v in index["gaps"].items():
        print(f"  {k}: {v}")


# ---------------------------------------------------------------- build

def _load_findings(d):
    base = []
    for f in sorted(glob.glob(os.path.join(d, "shards", "shard_*_result.json"))):
        for r in json.load(open(f)):
            r["_file"] = os.path.basename(f)
            base.append(r)
    if not base:
        sys.exit(f"no result files in {d}/shards/ — run the research agents first.")
    over = 0
    by_gap = {r["gap_id"]: i for i, r in enumerate(base) if r.get("gap_id")}
    for f in sorted(glob.glob(os.path.join(d, "shards_p2", "*_result.json"))):
        for r in json.load(open(f)):
            r["_file"] = "p2/" + os.path.basename(f)
            if r.get("gap_id") and r["gap_id"] in by_gap:
                base[by_gap[r["gap_id"]]] = r
                over += 1
            elif not r.get("gap_id"):
                base.append(r)
    return base, over


def _load_gaps(d):
    gaps = {}
    for f in sorted(glob.glob(os.path.join(d, "shard_*.json"))):
        for t in json.load(open(f))["terminals"]:
            for u in t["units"]:
                for g in u["gaps"]:
                    gaps[g["gap_id"]] = {**g, "pu_id": u["pu_id"], "terminal": t["terminal"],
                                         "unit": u["unit"], "country": t["country"]}
    return gaps


def check_finding(f, live, banned, this_year):
    """Validate one FOUND finding against the live timeline. Returns problems."""
    probs = []
    kind, st = f.get("kind"), f.get("status")
    if kind not in KINDS:
        return [f"unknown kind {kind!r}"]
    if kind == "milestone" and st not in tdb.MILESTONE_STATUSES:
        probs.append(f"{st!r} is not a milestone status")
    sub = f.get("substatus") or ""
    if kind == "milestone" and sub and sub not in tdb.MILESTONE_SUBSTATUSES.get(st, ()):
        probs.append(f"substatus {sub!r} is not allowed for {st}")
    if kind in ("plan", "plan_source_date") and st not in tdb.PLAN_STATUSES:
        probs.append(f"{st!r} is not a plan status")
    for fld in ("part_of_year", "announced_part"):
        if (f.get(fld) or "") and f[fld] not in tdb.PARTS:
            probs.append(f"{fld} {f[fld]!r} is not a month, quarter or half")
    y = f.get("year")
    if kind != "plan_source_date":
        if not isinstance(y, int) or not 1950 <= y <= 2070:
            probs.append(f"year {y!r} is not a plausible 4-digit year")
        elif kind == "milestone" and y > this_year:
            probs.append(f"milestone year {y} is in the future")
    if kind in ("plan", "plan_source_date"):
        a = f.get("announced_year")
        if not isinstance(a, int) or not 1950 <= a <= this_year:
            probs.append(f"announced_year {a!r} is missing or implausible")
        elif kind == "plan" and isinstance(y, int) and y < a:
            probs.append(f"target {y} is before the date it was announced ({a})")
    if f.get("tier") not in TIERS:
        probs.append(f"tier {f.get('tier')!r} is not high, medium or low")
    ok = [s for s in f.get("sources") or [] if s.get("verified") and s.get("url")]
    if not ok:
        probs.append("no verified source")
    for s in f.get("sources") or []:
        if any(b in (s.get("url") or "").lower() for b in banned):
            probs.append(f"banned source {s.get('url')}")
    if kind == "plan_source_date":
        row = next((s for s in live["scheduled"] if s["id"] == f.get("existing_row_id")), None)
        if row is None:
            probs.append(f"plan row {f.get('existing_row_id')} is no longer in the database")
        elif row.get("source_year"):
            probs.append(f"plan row {row['id']} already has source year {row['source_year']}")
        elif row["status"] != st:
            probs.append(f"plan row {row['id']} is {row['status']}, not {st}")
    if kind == "milestone":
        same = [m for m in live["milestones"] if m["status"] == st]
        if same and st not in ("operating", "proposed"):
            probs.append(f"unit already has a {st} milestone ({', '.join(str(m['year']) for m in same)})")
        elif same:
            probs.append(f"unit already has a {st} milestone in {same[0]['year']}; "
                         "a second one is only right for a revival or restart")
    return probs


def _ms_row(f):
    return {"status": f["status"], "substatus": f.get("substatus") or "", "year": f["year"],
            "part_of_year": f.get("part_of_year") or "", "id": None, "make_current": False}


def milestone_effects(live_ms, new_row):
    """What adding one milestone does once the database regenerates `order`:
    (status_before, status_after, new order problems, same-year warning)."""
    before, after = tdb.status_after(live_ms, [new_row])
    probs = [p for p in tdb.chronology_problems(live_ms + [new_row])
             if p not in tdb.chronology_problems(live_ms)]
    merged = live_ms + [new_row]
    warn = any(r is new_row for r in tdb.same_year_warnings(merged)) or (
        len(tdb.same_year_warnings(merged)) > len(tdb.same_year_warnings(live_ms)))
    # Also: two rows in the same year with no month sort by row id, so a backfilled
    # earlier stage lands after a later one (proposed 2019 listed after operating
    # 2019). Django doesn't warn on that; we do, since a month would fix it.
    order = tdb.timeline_order(merged)
    pos = next(i for i, r in enumerate(order) if r is new_row)
    lc = tdb.LIFECYCLE_LNG.get(new_row["status"], 0)
    for i, r in enumerate(order):
        if r is new_row or r.get("year") != new_row["year"] or r["status"] == "FID" or new_row["status"] == "FID":
            continue
        other = tdb.LIFECYCLE_LNG.get(r["status"], 0)
        if (i < pos and other > lc) or (i > pos and other < lc):
            warn = True
    return before, after, probs, warn


def _plan_years(scheduled, status):
    o, l = tdb.original_and_latest_plan(scheduled, status)
    return (o or {}).get("year") or "", (l or {}).get("year") or ""


def _urls(f):
    return [s["url"] for s in f.get("sources") or [] if s.get("verified") and s.get("url")]


def cmd_build(args):
    d = args.dir
    findings, n_over = _load_findings(d)
    gaps = _load_gaps(d)
    banned = banned_domains()
    this_year = date.today().year
    pu_ids = sorted({int(f["pu_id"]) for f in findings if f.get("pu_id")} |
                    {int(g["pu_id"]) for g in gaps.values()})
    with tdb.get_engine().connect() as conn:
        live = tdb.fetch_timelines(conn, pu_ids)
        units = {u["pu_id"]: u for u in tdb.fetch_units(conn, pu_ids)}
        known = tdb.match_data_sources(conn, [u for f in findings for u in _urls(f)])

    changes, conflicts, not_found, sources = [], [], [], []
    ms_load, sched_load = [], []
    pending_ms, pending_plans = defaultdict(list), defaultdict(list)
    answered = set()

    def base_of(f, gid, pu):
        u = units.get(pu, {})
        return {"gap_id": gid, "unit_id": f"G{pu}", "pu_id": pu, "country": u.get("country", ""),
                "terminal": u.get("terminal", ""), "unit": u.get("unit", ""),
                "kind": f.get("kind"), "status": f.get("status"),
                "substatus": f.get("substatus") or "", "year": f.get("year"),
                "part_of_year": f.get("part_of_year") or "",
                "announced_year": f.get("announced_year"),
                "announced_part": f.get("announced_part") or "",
                "existing_row_id": f.get("existing_row_id") or "",
                "date_phrase": f.get("date_phrase") or "", "tier": f.get("tier") or "",
                "sources": " | ".join(_urls(f)),
                "notes": (f.get("notes") or "").replace("\n", " "), "result_file": f.get("_file")}

    for i, f in enumerate(findings, 1):
        gid = f.get("gap_id") or ""
        answered.add(gid)
        pu = int(f.get("pu_id") or gaps.get(gid, {}).get("pu_id") or 0)
        base = base_of(f, gid, pu)
        if pu not in units:
            conflicts.append({**base, "conflict": "unit", "problem": "unit is no longer a live LNG unit"})
            continue
        outcome = f.get("outcome")
        if outcome == "NOT_FOUND":
            g = gaps.get(gid, {})
            not_found.append({**base, "job": g.get("job", ""), "optional": g.get("optional", False)})
            continue
        if outcome == "CONFLICT":
            conflicts.append({**base, "conflict": "researcher",
                              "problem": "the researcher found a date or status that disagrees "
                                         "with the database"})
            continue
        probs = check_finding(f, live[pu], banned, this_year)
        if probs:
            conflicts.append({**base, "conflict": "check", "problem": "; ".join(probs)})
            continue
        cid = f"c{i:05d}"
        if f["kind"] == "milestone":
            pending_ms[pu].append((cid, f, base))
        else:
            pending_plans[pu].append((cid, f, base))

    # milestones: what each does once the database re-sorts the timeline
    for pu, items in pending_ms.items():
        lm = live[pu]["milestones"]
        for cid, f, base in items:
            row = _ms_row(f)
            before, after, probs, warn = milestone_effects(lm, row)
            rec = {**base, "change_id": cid, "status_before": before, "status_after": after,
                   "same_year_warning": warn}
            kinds, why = [], []
            if before != after:
                kinds.append("status_change")
                why.append(f"adding it changes the unit's current status from {before} to {after}")
            if probs:
                kinds.append("order")
                why += probs
            if kinds:  # kept, for a person to decide; not in the load file
                conflicts.append({**rec, "conflict": "+".join(kinds), "problem": "; ".join(why)})
                continue
            changes.append({**rec, "table": "milestone_timeline", "action": "add"})
            ms_load.append({"unit_id": f"G{pu}", "status": f["status"],
                            "substatus": f.get("substatus") or "", "eventYear": f["year"],
                            "eventMonthOrHalfYear": f.get("part_of_year") or "",
                            "makeCurrent": "", "statusDatasource": json.dumps(_urls(f)),
                            "notes": base["notes"] if args.loader_notes else "",
                            "change_id": cid})
        # all of a unit's ready milestones together must not change the status either
        ready = [_ms_row(f) for cid, f, _b in items if any(c["change_id"] == cid for c in changes)]
        if len(ready) > 1:
            b4, af = tdb.status_after(lm, ready)
            if b4 != af:
                for c in changes:
                    if c["pu_id"] == pu and c["table"] == "milestone_timeline":
                        c["same_year_warning"] = True
                        c["notes"] += f" Together with this unit's other new milestones, the status would change from {b4} to {af}."

    # plans: fills and new plans, and what they do to the export's planned-year columns
    for pu, items in pending_plans.items():
        sched = [dict(r) for r in live[pu]["scheduled"]]
        before = {st: _plan_years(sched, st) for st in tdb.PLAN_STATUSES}
        for cid, f, base in items:
            if f["kind"] == "plan":
                dup = [s for s in sched if tdb.same_plan(s, f)]
                if any(s.get("source_year") == f.get("announced_year") for s in dup):
                    conflicts.append({**base, "conflict": "duplicate",
                                      "problem": "the database already has this plan with the same source year"})
                    continue
                undated = [s for s in dup if not s.get("source_year") and s["id"] not in
                           {c.get("existing_row_id") for c in changes}]
                if undated:  # same target, no source date yet: fill that row instead
                    f = {**f, "kind": "plan_source_date", "existing_row_id": undated[0]["id"]}
                    base = {**base, "kind": "plan_source_date", "existing_row_id": undated[0]["id"]}
            if f["kind"] == "plan_source_date":
                row = next(s for s in sched if s["id"] == f["existing_row_id"])
                snap = json.dumps({k: row.get(k) for k in ("status", "year", "part_of_year",
                                                           "source_year", "withdrawn")})
                row["source_year"], row["source_part"] = f["announced_year"], f.get("announced_part") or ""
                action = "fill_source_date"
            else:
                sched.append({"id": None, "status": f["status"], "year": f["year"],
                              "part_of_year": f.get("part_of_year") or "",
                              "source_year": f["announced_year"],
                              "source_part": f.get("announced_part") or "", "withdrawn": False})
                snap, action = "", "add"
            changes.append({**base, "change_id": cid, "table": "scheduled_events_timeline",
                            "action": action, "row_snapshot": snap})
            sched_load.append({"change_id": cid, "action": action, "unit_id": f"G{pu}",
                               "existing_row_id": f.get("existing_row_id") or "",
                               "status": f["status"],
                               "eventYear": f.get("year") if action == "add" else "",
                               "eventMonthOrHalfYear": (f.get("part_of_year") or "") if action == "add" else "",
                               "dataSourceYear": f["announced_year"],
                               "dataSourceMonthOrHalfYear": f.get("announced_part") or "",
                               "statusDatasource": json.dumps(_urls(f)), "row_snapshot": snap})
        for st in tdb.PLAN_STATUSES:
            after = _plan_years(sched, st)
            if after != before[st]:
                n_und = sum(1 for s in sched if s["status"] == st and not s.get("source_year"))
                note = (f" {n_und} undated plan(s) for {st} stop counting toward these columns "
                        f"until they are dated too." if n_und else "")
                for c in changes:
                    if c["pu_id"] == pu and c["table"] == "scheduled_events_timeline" and c["status"] == st:
                        c["export_original_before"], c["export_latest_before"] = before[st]
                        c["export_original_after"], c["export_latest_after"] = after
                        c["export_note"] = note.strip()

    for c in changes:
        for u in c["sources"].split(" | ") if c["sources"] else []:
            sources.append({"change_id": c["change_id"], "url": u,
                            "existing_data_source_id": known.get(u, "")})
    pub = {s.get("url"): s for f in findings for s in f.get("sources") or []}
    new_ds, seen = [], set()
    for s in sources:
        if not s["existing_data_source_id"] and s["url"] not in seen:
            seen.add(s["url"])
            meta = pub.get(s["url"], {})
            new_ds.append({"url": s["url"], "publicationDate": meta.get("publication_date") or "",
                           "urlArchived": meta.get("archived_url") or ""})

    for gid, g in gaps.items():
        if gid not in answered:
            not_found.append({"gap_id": gid, "unit_id": f"G{g['pu_id']}", "pu_id": g["pu_id"],
                              "country": g["country"], "terminal": g["terminal"], "unit": g["unit"],
                              "kind": "", "status": g["status"], "job": g["job"],
                              "optional": g.get("optional", False),
                              "notes": "no finding returned for this gap (agent slip)"})

    out = Path(d)
    (out / "load").mkdir(exist_ok=True)
    _csv(out / "load" / "milestone_timeline_table.csv", ms_load,
         ["unit_id", "status", "substatus", "eventYear", "eventMonthOrHalfYear", "makeCurrent",
          "statusDatasource", "notes"])
    _csv(out / "load" / "data_source_table.csv", new_ds, ["url", "publicationDate", "urlArchived"])
    _csv(out / "load" / "scheduled_events_changes.csv", sched_load)
    _csv(out / "changes.csv", changes)
    _csv(out / "sources.csv", sources)
    _csv(out / "conflicts.csv", conflicts)
    _csv(out / "not_found.csv", not_found)
    (out / "results.json").write_text(json.dumps(findings, indent=2, ensure_ascii=False, default=str))
    _xlsx(out / "timeline_backfill_review.xlsx", changes, conflicts, not_found, sources, gaps)
    meta = out / "meta.json"
    if meta.exists():
        m = json.loads(meta.read_text())
        m["built"], m["status"] = date.today().isoformat(), "built"
        meta.write_text(json.dumps(m, indent=2))

    req = [g for g in gaps.values() if not g.get("optional")]
    filled = {c["gap_id"] for c in changes}
    print(f"built from {len(findings)} findings (second pass overlaid: {n_over})")
    print(f"  ready {len(changes)} ({dict(Counter(c['action'] for c in changes))}) | "
          f"conflicts {len(conflicts)} ({dict(Counter(c['conflict'] for c in conflicts))}) | "
          f"not found {len(not_found)}")
    print(f"  required gaps filled: {len(filled & {g['gap_id'] for g in req})} of {len(req)}")
    print(f"  load/: {len(ms_load)} milestone rows, {len(sched_load)} planned-date changes, "
          f"{len(new_ds)} new sources")
    print(f"  -> {out}/changes.csv, conflicts.csv, not_found.csv, load/, timeline_backfill_review.xlsx")


def _csv(path, rows, cols=None):
    """Write rows. With `cols` the file has exactly those columns (a loader's
    format); without, every key any row has."""
    if not cols:
        cols = list(rows[0].keys()) if rows else ["(none)"]
        for r in rows:
            for k in r:
                if k not in cols:
                    cols.append(k)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _xlsx(path, changes, conflicts, not_found, sources, gaps):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    # 8-digit ARGB: 6-digit fills get a transparent alpha in some viewers.
    fills = {"high": PatternFill("solid", fgColor="FFC6EFCE"),
             "medium": PatternFill("solid", fgColor="FFFFEB9C"),
             "low": PatternFill("solid", fgColor="FFFFC7CE")}
    hdr = Font(bold=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "summary"
    req = [g for g in gaps.values() if not g.get("optional")]
    by_job = Counter(g["job"] for g in req)
    filled = Counter(gaps[c["gap_id"]]["job"] for c in changes if c["gap_id"] in gaps
                     and not gaps[c["gap_id"]].get("optional"))
    rows = [("Timeline backfill review", ""), ("", ""),
            ("Changes ready to load", len(changes)),
            ("Conflicts for a researcher to decide", len(conflicts)),
            ("Gaps not found", len(not_found)), ("", "")]
    for job, n in sorted(by_job.items()):
        rows.append((f"{job}: required gaps filled", f"{filled.get(job, 0)} of {n}"))
    rows += [("", ""), ("Confidence colors on the changes sheet:", ""),
             ("green = two independent sources", ""), ("yellow = one primary source", ""),
             ("red = one weaker source", ""), ("", ""),
             ("The database sorts milestones by date when they are saved. A new milestone "
              "that would change a unit's current status is not dropped: it is on the "
              "conflicts sheet (conflict = status_change) with the status before and after, "
              "for a person to decide.", ""),
             ("load/ holds the files for the data team: milestone_timeline_table.csv in "
              "load.py's format, data_source_table.csv for sources not yet in the database, "
              "and scheduled_events_changes.csv, which has no loader yet.", "")]
    for r in rows:
        ws.append(r)
    ws["A1"].font = Font(bold=True, size=12)
    ws.column_dimensions["A"].width = 90
    for name, data in (("changes", changes), ("conflicts", conflicts),
                       ("not_found", not_found), ("sources", sources)):
        s = wb.create_sheet(name)
        cols = list(data[0].keys()) if data else ["(none)"]
        s.append(cols)
        for c in s[1]:
            c.font = hdr
        for r in data:
            s.append([r.get(c) if not isinstance(r.get(c), (list, dict)) else json.dumps(r.get(c))
                      for c in cols])
            if r.get("tier") in fills and "tier" in cols:
                s.cell(s.max_row, cols.index("tier") + 1).fill = fills[r["tier"]]
        for i, c in enumerate(cols, 1):
            s.column_dimensions[get_column_letter(i)].width = 60 if c in (
                "researcher_notes", "notes", "problem", "url", "date_phrase") else 16
            if c in ("researcher_notes", "notes", "problem"):
                for cell in s[get_column_letter(i)][1:]:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
        s.freeze_panes = "A2"
    wb.save(path)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    pe = sub.add_parser("extract", help="find gaps and write shards + BRIEF")
    pe.add_argument("--output", "--out", dest="out", required=True)
    pe.add_argument("--jobs", default=",".join(DEFAULT_JOBS),
                    help="milestones, source-dates, plan-history (comma list)")
    pe.add_argument("--statuses", default=",".join(DEFAULT_STATUSES),
                    help="current statuses in scope (default leaves out shelved and cancelled)")
    pe.add_argument("--min-start-year", type=int, default=2015,
                    help="operating, idled, mothballed and retired units that started before "
                         "this year get no milestone or plan-history gaps (default 2015; 0 = none)")
    pe.add_argument("--countries", help="comma list of country names")
    pe.add_argument("--terminals", help="comma list of plant ids (a hand-picked pilot)")
    pe.add_argument("--sample", type=int, help="keep a random sample of this many terminals")
    pe.add_argument("--seed", type=int, default=1)
    pe.add_argument("--terminals-per-shard", type=int, default=5)
    pe.set_defaults(func=cmd_extract)
    pb = sub.add_parser("build", help="validate findings and write load-shaped staging files")
    pb.add_argument("--dir", required=True)
    pb.add_argument("--loader-notes", action="store_true",
                    help="copy researcher notes into the load file's notes column "
                         "(off until it's settled whether timeline notes are public)")
    pb.set_defaults(func=cmd_build)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
