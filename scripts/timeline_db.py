"""
Read and reason about LNG unit timelines in the two-table model.

Since the 2026-11-05 migration, an LNG unit's history lives in two tables
(the old `status_timeline` table only holds rows for deleted LNG units and is
not read by the website or the export):

  milestone_timeline         things that HAPPENED. One row per event: status
                             (proposed, FID, construction, operating, idled,
                             mothballed, retired, shelved, cancelled), year
                             (always set), optional part of year, substatus only
                             on shelved / cancelled (confirmed, inferred 2 y,
                             inferred 4 y), sources, notes, `order`, makeCurrent.
  scheduled_events_timeline  things that were PLANNED. One row per stated plan:
                             target status (operating, FID, construction,
                             retired), target year and part, the date of the
                             source that stated the plan (dataSourceYear /
                             dataSourceMonthOrHalfYear), withdrawn + withdrawn
                             date, sources, notes. A slip is a NEW row, never an
                             edit of the old one.

How GEM's Django app orders and reads them (GlobalEnergyMonitor/GEM-project-db,
read 2026-12-03 at main 3827e3a; projects/powerplant_views.py event_timeline_order,
projects/timeline_status.py, projects/project_display.py lng_* functions):
  - `order` is GENERATED on every save, never hand-set. Milestones sort by
    event date: (year, month rank) where a bare year ranks 0, so it sorts BEFORE
    any month, quarter or half of that year (Q1=1, Q2=4, Q3=7, Q4=10, H1=1,
    H2=7). Ties break on the event date, then row id (creation order). There is
    NO lifecycle tie-break between dated rows. Undated rows slot in by the LNG
    lifecycle (proposed, FID, construction, shelved, cancelled, operating, idled,
    mothballed, retired). makeCurrent rows (only ever undated) go last.
  - Scheduled rows sort the same way but by the data source date (when the plan
    was reported), falling back to the planned event date.
  - Current status = the makeCurrent row, else the last milestone by order,
    never FID. So a backfilled milestone that shares a year with the current one
    and has a higher id lands after it and can change the status.
  - Export Original/Latest planned year per status (lng_original_and_latest_plan):
    if ANY plan for that status has a data source year, only those count,
    ordered by (dataSourceYear, order); otherwise all plans, by (planned year,
    id). Original = first, Latest = last not withdrawn.
  - Bulk loads: load.py load_milestone_timeline takes milestone_timeline_table.csv
    (unit_id with a letter prefix, status, substatus, eventYear,
    eventMonthOrHalfYear, makeCurrent, statusDatasource as a JSON list of URLs or
    short names already in data_source, notes) and leaves `order` to a re-save.
    There is no loader for scheduled rows.

This module has two halves: DB readers (need GEM_READONLY_DB_URL, read-only
engine from ../gem-db-ops via paths.py) and pure functions (no DB, unit-tested
in tests/test_timeline_db.py).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

LNG_PROJECT_TYPE = 8

MILESTONE_STATUSES = ("proposed", "FID", "construction", "operating", "idled",
                      "mothballed", "retired", "shelved", "cancelled")
PLAN_STATUSES = ("FID", "construction", "operating", "idled", "mothballed", "retired")
MILESTONE_SUBSTATUSES = {"shelved": ("confirmed", "inferred 2 y"),
                         "cancelled": ("confirmed", "inferred 4 y")}
NOT_A_STATUS = {"FID"}  # FID is an event, never the unit's current status

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")
PARTS = MONTHS + ("Q1", "Q2", "Q3", "Q4", "H1", "H2")

# LNG lifecycle (models.TIMELINE_STATUS_LIFECYCLE_LNG): places UNDATED rows only.
LIFECYCLE_LNG = {"proposed": 1, "FID": 2, "construction": 3, "shelved": 4, "cancelled": 5,
                 "operating": 6, "idled": 7, "mothballed": 8, "retired": 9}
# powerplant_views._MONTH_OR_HALF_YEAR_RANK; a bare year ranks 0.
PART_RANK = {"H1": 1, "H2": 7, "Q1": 1, "Q2": 4, "Q3": 7, "Q4": 10,
             **{m: i + 1 for i, m in enumerate(MONTHS)}}

# Milestones a unit should have, by its current status. FID is looked for but
# never counted as a gap: not every project reports one (methodology).
REQUIRED_MILESTONES = {
    "operating": ("proposed", "construction", "operating"),
    "idled": ("proposed", "construction", "operating"),
    "mothballed": ("proposed", "construction", "operating"),
    "retired": ("proposed", "construction", "operating"),
    "construction": ("proposed", "construction"),
    "proposed": ("proposed",),
    "shelved": ("proposed",),
    "cancelled": ("proposed",),
}
LOOK_FOR_FID = {"construction", "operating", "idled", "mothballed", "retired"}


# ---------------------------------------------------------------- pure helpers

def _date(year, part):
    if year in (None, ""):
        return None
    try:
        return (int(year), PART_RANK.get(part or "", 0))
    except (TypeError, ValueError):
        return None


def event_date(row):
    return _date(row.get("year"), row.get("part_of_year"))


def scheduled_date(row):
    """A plan sorts by when it was reported, else by its planned date."""
    return _date(row.get("source_year"), row.get("source_part")) or event_date(row)


def _creation(row):
    i = row.get("id")
    try:
        return (1, 0) if i in (None, "", 0, "0") else (0, int(i))
    except (TypeError, ValueError):
        return (1, 0)


def _lifecycle(row):
    return (LIFECYCLE_LNG.get(row.get("status"), 0), 0)


def timeline_order(rows, scheduled=False):
    """Port of powerplant_views.event_timeline_order for LNG. Rows without an id
    (new ones) sort after saved rows on a tie, as in Django."""
    real = [r for r in rows if r.get("status")]
    marked = [r for r in real if r.get("make_current")]
    unmarked = [r for r in real if not r.get("make_current")]
    sd = scheduled_date if scheduled else event_date
    dated = sorted((r for r in unmarked if sd(r) is not None),
                   key=lambda r: (sd(r), event_date(r) or (0, 0)) + _creation(r))
    undated = sorted((r for r in unmarked if sd(r) is None),
                     key=lambda r: _lifecycle(r) + _creation(r))
    out, nxt = [], 0
    for r in undated:
        lc = _lifecycle(r)
        while nxt < len(dated) and _lifecycle(dated[nxt]) <= lc:
            out.append(dated[nxt])
            nxt += 1
        out.append(r)
    out.extend(dated[nxt:])
    out.extend(sorted(marked, key=lambda r: _lifecycle(r) + _creation(r)))
    return out


def with_generated_order(rows, scheduled=False):
    """Copies of rows with `order` set the way a save would set it."""
    return [{**r, "order": i} for i, r in enumerate(timeline_order(rows, scheduled))]


def same_year_warnings(rows, scheduled=False):
    """Port of validate_same_year_order: a year-only row sharing its year with a
    month-dated row of an earlier stage is listed first, so it may wrongly
    become the current status. Returns the year-only rows flagged."""
    sd = scheduled_date if scheduled else event_date
    dated = [(r, sd(r)) for r in rows if r.get("status")]
    out = []
    for r, d in dated:
        if d is None or d[1] != 0:
            continue
        if any(od is not None and od[0] == d[0] and od[1] != 0 and _lifecycle(o) < _lifecycle(r)
               for o, od in dated):
            out.append(r)
    return out


def original_and_latest_plan(scheduled, status):
    """Port of project_display.lng_original_and_latest_plan: (original, latest)."""
    ordered = with_generated_order(scheduled, scheduled=True)
    reported = sorted([r for r in ordered if r.get("status") == status and r.get("year")
                       and r.get("source_year")],
                      key=lambda r: (int(r["source_year"]), int(r.get("order") or 0)))
    plans = reported or sorted([r for r in ordered if r.get("status") == status and r.get("year")],
                               key=lambda r: (int(r["year"]),) + _creation(r))
    if not plans:
        return None, None
    live = [p for p in plans if not p.get("withdrawn")]
    return plans[0], (live[-1] if live else None)


def current_milestone(milestones):
    """The export's current-status row: makeCurrent, else the last by order,
    never FID. `milestones` are dicts with order, id, status, make_current."""
    ordered = sorted((m for m in milestones if m.get("status") not in NOT_A_STATUS),
                     key=lambda m: (int(m.get("order") or 0), int(m.get("id") or 0)))
    if not ordered:
        return None
    marked = [m for m in ordered if m.get("make_current")]
    return marked[0] if marked else ordered[-1]


def find_gaps(current_status, milestones, scheduled, jobs, plan_history_statuses=()):
    """Research gaps for one unit. Returns a list of gap dicts (without ids).

    jobs: subset of {"milestones", "source-dates", "plan-history"}.
    """
    gaps = []
    have = {m["status"] for m in milestones}
    if "milestones" in jobs:
        for st in REQUIRED_MILESTONES.get(current_status, ()):
            if st not in have:
                gaps.append({"job": "milestones", "status": st,
                             "what": f"year (and part of year) the unit's {st} milestone happened"})
        if current_status in LOOK_FOR_FID and "FID" not in have:
            gaps.append({"job": "milestones", "status": "FID", "optional": True,
                         "what": "actual FID date, only if a source explicitly reports it"})
    if "source-dates" in jobs:
        for s in scheduled:
            if not s.get("source_year"):
                gaps.append({"job": "source-dates", "status": s["status"],
                             "existing_row_id": s["id"],
                             "what": (f"date of the earliest source stating the planned "
                                      f"{s['status']} target {s.get('year')}"
                                      f"{(' ' + s['part_of_year']) if s.get('part_of_year') else ''}")})
    if "plan-history" in jobs and current_status in plan_history_statuses:
        gaps.append({"job": "plan-history", "status": "",
                     "what": "every dated statement of a target start, FID or construction date"})
    return gaps


def status_after(milestones, new_rows):
    """(current status before, after) once new milestone rows are added and the
    database regenerates `order`."""
    before = current_milestone(with_generated_order(milestones))
    after = current_milestone(with_generated_order(list(milestones) + list(new_rows)))
    return (before or {}).get("status", ""), (after or {}).get("status", "")


def chronology_problems(milestones):
    """Order violations among the FIRST proposed / FID / construction / operating
    milestones: proposed <= FID <= construction <= first operating (by year)."""
    first = {}
    for m in milestones:
        st, y = m.get("status"), m.get("year")
        if st in ("proposed", "FID", "construction", "operating") and y:
            first[st] = min(first.get(st, 9999), int(y))
    seq = [s for s in ("proposed", "FID", "construction", "operating") if s in first]
    probs = []
    for i, a in enumerate(seq):
        for b in seq[i + 1:]:
            if first[a] > first[b]:
                probs.append(f"{a} {first[a]} is after {b} {first[b]}")
    return probs


def same_plan(a, b) -> bool:
    """Two plan rows state the same target (status, year, part of year)."""
    return (a.get("status") == b.get("status") and str(a.get("year")) == str(b.get("year"))
            and (a.get("part_of_year") or "") == (b.get("part_of_year") or ""))


def url_no_query(url: str) -> str:
    """data_source.urlNoQuery form: no scheme, no query or fragment, no trailing slash."""
    u = re.sub(r"^https?://", "", (url or "").strip(), flags=re.I)
    u = re.split(r"[?#]", u, maxsplit=1)[0]
    return u.rstrip("/")


# ---------------------------------------------------------------- DB readers

def get_engine():
    import paths
    return paths.get_engine()


_UNITS_SQL = """
select pu.id as pu_id, p.id as plant_id, p.name as terminal,
       coalesce(nullif(pu.name, ''), '(default)') as unit,
       coalesce(c."gemName", c."isoName", '') as country,
       coalesce(lu.fuel, '') as fuel_type
from powerplant_unit pu
join plant p on p.id = pu.plant_id
join lng_unit lu on lu.unit_id = pu.id
left join country c on c.id = p.country_id
where p."projectType" = :ptype and not coalesce(p.deleted, false)
  and not coalesce(pu.deleted, false) {where}
order by country, terminal, unit
"""

_MILESTONE_SQL = """
select id, unit_id, "order", status, coalesce(substatus, '') as substatus,
       "eventYear" as year, coalesce("eventMonthOrHalfYear", '') as part_of_year,
       coalesce(notes, '') as notes, "statusDatasource" as ds,
       coalesce("makeCurrent", false) as make_current
from milestone_timeline where unit_id = any(:ids) order by unit_id, "order", id
"""

_SCHEDULED_SQL = """
select id, unit_id, "order", status, coalesce(substatus, '') as substatus,
       "eventYear" as year, coalesce("eventMonthOrHalfYear", '') as part_of_year,
       "dataSourceYear" as source_year,
       coalesce("dataSourceMonthOrHalfYear", '') as source_part,
       coalesce(withdrawn, false) as withdrawn, "withdrawnYear" as withdrawn_year,
       coalesce("withdrawnMonthOrHalfYear", '') as withdrawn_part,
       coalesce(notes, '') as notes, "statusDatasource" as ds
from scheduled_events_timeline where unit_id = any(:ids) order by unit_id, id
"""

_SOURCES_SQL = """
select id, url, coalesce("publicationDate", '') as publication_date,
       coalesce("urlArchived", '') as archived_url
from data_source where id = any(:ids)
"""


def _ids(ds):
    if not ds:
        return []
    if isinstance(ds, (list, tuple)):
        return [int(x) for x in ds if str(x).strip().lstrip("-").isdigit()]
    return []


def fetch_units(conn, pu_ids=None):
    from sqlalchemy import text
    where = "and pu.id = any(:ids)" if pu_ids is not None else ""
    params = {"ptype": LNG_PROJECT_TYPE}
    if pu_ids is not None:
        params["ids"] = [int(x) for x in pu_ids]
    rows = conn.execute(text(_UNITS_SQL.format(where=where)), params).mappings().all()
    return [dict(r) for r in rows]


def fetch_timelines(conn, pu_ids):
    """{pu_id: {"milestones": [...], "scheduled": [...]}} with sources resolved."""
    from sqlalchemy import text
    ids = [int(x) for x in pu_ids]
    out = {i: {"milestones": [], "scheduled": []} for i in ids}
    if not ids:
        return out
    ms = [dict(r) for r in conn.execute(text(_MILESTONE_SQL), {"ids": ids}).mappings()]
    ss = [dict(r) for r in conn.execute(text(_SCHEDULED_SQL), {"ids": ids}).mappings()]
    ds_ids = sorted({i for r in ms + ss for i in _ids(r.get("ds"))})
    src = {}
    for i in range(0, len(ds_ids), 5000):
        for r in conn.execute(text(_SOURCES_SQL), {"ids": ds_ids[i:i + 5000]}).mappings():
            src[r["id"]] = {"id": r["id"], "url": r["url"],
                            "publication_date": r["publication_date"],
                            "archived_url": r["archived_url"]}
    for key, rows in (("milestones", ms), ("scheduled", ss)):
        for r in rows:
            r["sources"] = [src.get(i, {"id": i, "url": None}) for i in _ids(r.pop("ds"))]
            out[r.pop("unit_id")][key].append(r)
    return out


def match_data_sources(conn, urls):
    """{url: data_source.id} for URLs already in the DB (matched on urlNoQuery)."""
    from sqlalchemy import text
    keys = {}
    for u in urls:
        k = url_no_query(u)
        if k:
            keys.setdefault(k, []).append(u)
            keys.setdefault(k + "/", []).append(u)
    if not keys:
        return {}
    rows = conn.execute(text('select id, "urlNoQuery" from data_source where "urlNoQuery" = any(:k)'),
                        {"k": list(keys)}).all()
    out = {}
    for i, k in rows:
        for u in keys.get(k, []):
            out.setdefault(u, i)
    return out
