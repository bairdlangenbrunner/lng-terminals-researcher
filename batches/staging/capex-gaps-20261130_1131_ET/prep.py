#!/usr/bin/env python3
"""Build terminal-level research tasks for the capex gap sweep (years + cost).

Reads gem_export.csv (fresh all-fields pull) in this dir, reads each unit's
milestone_timeline + scheduled_events_timeline from the read-only Postgres (the
post-2026-09-01 status tables), and writes tasks.json (one task per terminal),
pilot.json, and shards/shard_NN.json grouped by region.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from sqlalchemy import text

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "gem-db-ops"))
from gem_query import build_engine, get_database_url, DEFAULT_STATEMENT_TIMEOUT_MS  # noqa: E402

BUILT = {"operating", "idled", "mothballed", "retired"}
DEV = {"proposed", "construction"}

d = pd.read_csv(HERE / "gem_export.csv", low_memory=False)
d = d[d.Status.notna()].copy()
num = lambda c: pd.to_numeric(d[c], errors="coerce")
prop, cons, act = num("ProposalYear"), num("ConstructionYear"), num("ActualStartYear")
start = num("LatestPlannedStartYear").fillna(num("OriginalPlannedStartYear"))
nocost = num("Cost").isna() & num("CostUSD").isna()
st = d.Status
recent_built = st.isin(BUILT) & (act >= 2020)

gaps = {
    "P1_proposal_year": (st == "construction") & prop.isna(),
    "P2_planned_start_passed": st.isin(DEV) & (start < 2026),
    "P3_planned_start_missing": st.isin(DEV) & start.isna(),
    "P4_proposal_year_built_2020plus": recent_built & prop.isna(),
    "COST_missing": (st.isin(DEV) | recent_built) & nocost,
}
mask = pd.concat(gaps, axis=1)
d = d[mask.any(axis=1)]
mask = mask.loc[d.index]

ids = [int(u.lstrip("G")) for u in d.UnitID]
eng = build_engine(get_database_url(), DEFAULT_STATEMENT_TIMEOUT_MS)
tl = defaultdict(lambda: {"milestones": [], "scheduled": []})
with eng.connect() as c:
    for r in c.execute(text('SELECT unit_id, id, "order", status, substatus, "eventYear", "eventMonthOrHalfYear", "makeCurrent" FROM milestone_timeline WHERE unit_id = ANY(:u) ORDER BY unit_id, "order", id'), {"u": ids}).mappings():
        tl[r["unit_id"]]["milestones"].append({"id": r["id"], "order": r["order"], "status": r["status"], "substatus": r["substatus"], "year": r["eventYear"], "month": r["eventMonthOrHalfYear"], "current": r["makeCurrent"]})
    for r in c.execute(text('SELECT unit_id, id, status, substatus, "eventYear", "dataSourceYear", withdrawn FROM scheduled_events_timeline WHERE unit_id = ANY(:u) ORDER BY unit_id, id'), {"u": ids}).mappings():
        tl[r["unit_id"]]["scheduled"].append({"id": r["id"], "status": r["status"], "year": r["eventYear"], "source_year": r["dataSourceYear"], "withdrawn": r["withdrawn"]})


def clean(v):
    if pd.isna(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


tasks = {}
for i, r in d.iterrows():
    t = tasks.setdefault(r.TerminalID, {
        "terminal_id": r.TerminalID, "terminal": r.TerminalName, "country": clean(r["Country/Area"]) or "",
        "region": clean(r.Region) or "", "subregion": clean(r.SubRegion) or "", "wiki_for_leads_only": clean(r.Wiki),
        "db_link": f"https://gem-project-db.herokuapp.com/projects/edit/{r.TerminalID.lstrip('T')}",
        "terminal_cost_usd_known": clean(r.TotKnownTerminalCostsUSD), "units": []})
    pu = int(r.UnitID.lstrip("G"))
    t["units"].append({
        "unit_id": r.UnitID, "unit": clean(r.UnitName) or "(default)", "status": r.Status, "substatus": clean(r.Substatus),
        "facility_type": clean(r.FacilityType), "capacity_mtpa": clean(r.CapacityinMtpa),
        "current": {k: clean(r[k]) for k in ["ProposalYear", "ConstructionYear", "OriginalPlannedStartYear", "LatestPlannedStartYear", "ActualStartYear", "FIDYear", "Cost", "CostUnits", "CostYear", "Cost [ref]"]},
        "gaps": [g for g in gaps if mask.at[i, g]],
        "timeline": tl.get(pu, {"milestones": [], "scheduled": []}),
    })

tasks = sorted(tasks.values(), key=lambda t: (t["region"] or "", t["subregion"] or "", t["country"] or "", t["terminal"]))
for t in tasks:
    t["gap_set"] = sorted({g for u in t["units"] for g in u["gaps"]})
(HERE / "tasks.json").write_text(json.dumps(tasks, indent=1, default=str))

# pilot: ~10 terminals covering every gap type, spread across regions
pilot, seen = [], set()
for g in gaps:
    for t in tasks:
        if g in t["gap_set"] and t["terminal_id"] not in seen and len([p for p in pilot if g in p["gap_set"]]) < 2:
            pilot.append(t); seen.add(t["terminal_id"])
            if len([p for p in pilot if g in p["gap_set"]]) >= 2:
                break
(HERE / "shards" / "pilot.json").write_text(json.dumps(pilot, indent=1, default=str))

rest = [t for t in tasks if t["terminal_id"] not in seen]
N = 8
size = -(-len(rest) // N)
for k in range(N):
    chunk = rest[k * size:(k + 1) * size]
    if chunk:
        (HERE / "shards" / f"shard_{k:02d}.json").write_text(json.dumps(chunk, indent=1, default=str))
        print(f"shard_{k:02d}: {len(chunk)} terminals, {sum(len(c['units']) for c in chunk)} units, {sorted({c['country'] for c in chunk})[:6]}...")
print("pilot:", len(pilot), [p["terminal"] for p in pilot])
print("tasks:", len(tasks), "terminals,", sum(len(t["units"]) for t in tasks), "units")
print({g: int(mask[g].sum()) for g in gaps})
print("units with empty timelines:", sum(1 for t in tasks for u in t["units"] if not u["timeline"]["milestones"]))
