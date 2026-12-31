#!/usr/bin/env python3
"""
sweep_inputs.py — Prepare one input file per country for an exhaustive sweep.

Every terminal gets the live row, the unit timelines, the list of columns the
agent owes an answer on, the website's validation items, what earlier batches
found, and the outside links on its gem.wiki page. scripts/sweep_coverage.py
reads the same file afterwards and fails while any owed answer is missing.
The approach is borrowed from the pipelines sweep (docs/sops/update.md 2.2a).

Usage:
    python scripts/sweep_inputs.py --dir batches/staging/<scope> --country "Sri Lanka" --country Iran \
        [--prior batches/staging/<older scope>] [--qc batches/staging/<qc scope>] [--validation FILE] [--no-wiki]

Writes <dir>/_inputs/<slug>.json. Read-only against GEM.
"""
import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HARVEST = ROOT.parent / "pipelines-researcher" / "scripts" / "harvest_wiki_citations.py"

# column -> its [ref] column. Every filled one of these is owed an answer on every row.
REFS = {
    "FacilityType": "FacilityType [ref]", "Status": "Status [ref]", "Owner": "Owner [ref]", "Operator": "Operator [ref]",
    "Capacity": "Capacity [ref]", "ProposalYear": "ProposalDate [ref]", "ConstructionYear": "ConstructionDate [ref]",
    "OriginalPlannedStartYear": "StartDate [ref]", "LatestPlannedStartYear": "StartDate [ref]", "ActualStartYear": "StartDate [ref]",
    "ShelvedYear": "ShelvedYear [ref]", "CancelledYear": "CancelledYear [ref]", "StopYear": "StopYear [ref]",
    "PlannedStopYear": "StopYear [ref]", "Location": "Location [ref]", "Latitude": "Location [ref]",
    "Cost": "Cost [ref]", "Financing": "Financing [ref]", "ActualFIDYear": "ActualFIDYear [ref]", "LatestPlannedFIDYear": "LatestPlannedFIDYear [ref]",
    "FloatingVesselName": "FloatingVesselName [ref]", "VesselOwner": "VesselOwner [ref]", "VesselOperator": "VesselOperator [ref]",
    "PowerPlantsSupplied": "PowerPlantsSupplied [ref]", "CaptiveGasPower": "CaptiveGasPower [ref]", "Pipelines": "Pipelines [ref]",
    "Source": "Source [ref]", "AssociatedTerminals": "AssociatedTerminals [ref]", "OtherNames": "",
    "Floating": "", "Offshore": "", "FIDStatus": "", "Substatus": "", "State/Province": "",
}
PROJECT = {"FacilityType", "Location", "Latitude", "FloatingVesselName", "VesselOwner", "VesselOperator", "PowerPlantsSupplied",
           "CaptiveGasPower", "Pipelines", "Source", "AssociatedTerminals", "OtherNames", "Floating", "Offshore", "State/Province"}
CARRIERS = ROOT.parent / "lng-carriers-researcher" / "work" / "backend.csv"      # the LNG carriers backend, pulled by that repo
LIVE = {"operating", "construction", "proposed", "idled", "idle", "mothballed", "retired"}
SKIP = {"CapacityinMtpa", "CapacityinBcm/y", "Region", "SubRegion", "CostUSD", "CostEuro"}


def slug(country):
    return country.lower().replace(" ", "-")


def owed_blanks(row):
    """The blank columns this row is expected to have, given its status."""
    s = row["Status"].strip().lower()
    want = {"Owner", "Capacity", "ProposalYear", "Location", "Latitude", "Floating"}
    if s in LIVE:
        want |= {"Operator", "Cost", "PowerPlantsSupplied", "CaptiveGasPower"}
        if row.get("Floating", "").strip().lower() == "true":
            want |= {"FloatingVesselName", "VesselOwner", "VesselOperator"}
    if s in {"proposed", "construction", "shelved"}:
        want |= {"LatestPlannedStartYear"}
    if s in {"operating", "construction"}:
        want |= {"ConstructionYear", "ActualFIDYear", "Financing"}
    if s in {"operating", "idle", "idled", "mothballed", "retired"}:
        want |= {"ActualStartYear"}
    if s == "shelved":
        want |= {"ShelvedYear"}
    if s == "cancelled":
        want |= {"CancelledYear"}
    if s == "retired":
        want |= {"StopYear"}
    return {c for c in want if not row.get(c, "").strip()}


def owed(rows):
    """[{unit_id, field, ref_field, current, current_ref, ask}] for one terminal; project columns appear once, on the first unit."""
    out = []
    for i, r in enumerate(rows):
        blanks = owed_blanks(r)
        for f, ref in REFS.items():
            if f in PROJECT and i and r.get(f, "") == rows[0].get(f, ""):
                continue
            v, rv = r.get(f, "").strip(), (r.get(ref, "") if ref else "").strip()
            if v or f in blanks or (rv and f not in ("OriginalPlannedStartYear", "LatestPlannedStartYear", "ActualStartYear", "PlannedStopYear", "Latitude")):
                out.append({"unit_id": r["UnitID"], "unit_name": r["UnitName"], "field": f, "ref_field": ref, "current": v,
                            "current_ref": rv, "ask": "confirm" if v else "fill"})
    return out


def wiki_links(url):
    if not url.startswith("http") or not HARVEST.exists():
        return {"ok": False, "reason": "no page or harvester", "citations": []}
    p = subprocess.run([sys.executable, str(HARVEST), "--wiki", url], capture_output=True, text=True, timeout=90)
    try:
        d = json.loads(p.stdout[p.stdout.index("{"):])
        d.pop("html", None)
        for x in d.get("citations", []):
            for k in ("context", "link_text"):
                x[k] = "" if x.get(k) == x.get("url") else str(x.get(k) or "").replace(x.get("url", ""), "").strip()[:160]
        return d
    except ValueError:
        return {"ok": False, "reason": (p.stderr or p.stdout)[-200:], "citations": []}


def carrier_vessels(path):
    """{vessel name, lower case: {name, imo, shipowner, operator, status}} from the LNG carriers backend, or {} when it is not there.
    FSRUs are in both trackers and the vessel name must agree (docs/workflows.md 7)."""
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    hi = next((i for i, r in enumerate(rows) if "Name" in r and "IMO number" in r), None)
    if hi is None:
        return {}
    h = rows[hi]
    col = {k: h.index(c) for k, c in (("name", "Name"), ("other", "Other names"), ("imo", "IMO number"), ("shipowner", "Shipowner"), ("operator", "Operator/charterer"), ("status", "Status")) if c in h}
    out = {}
    for r in rows[hi + 1:]:
        rec = {k: r[i].strip() for k, i in col.items() if i < len(r)}
        for n in [rec.get("name", "")] + [x.strip() for x in rec.get("other", "").split(",")]:
            if n:
                out.setdefault(n.lower(), rec)
    return out


def vessel_match(name, vessels):
    """The carriers record for a GEM vessel name. GEM often puts the owner's name in front ("Excelerate Exquisite" for "Exquisite")."""
    out = []
    for part in [x.strip() for x in name.replace(";", ",").split(",") if x.strip()]:
        words = part.lower().replace("(old name)", "").split()
        hit = next((vessels[" ".join(words[i:])] for i in range(len(words)) if " ".join(words[i:]) in vessels), None)
        out.append({"gem_name": part, "carriers_record": hit or "not in the carriers tracker"})
    return out


def records(folder, tids):
    """Earlier batch records by terminal: {tid: [{file, ...}]}."""
    out = {}
    for p in sorted(Path(folder).glob("*.json")) if folder else []:
        d = json.loads(p.read_text(encoding="utf-8"))
        d = d.get("findings", []) if isinstance(d, dict) else d
        for r in d if isinstance(d, list) else []:
            if isinstance(r, dict) and r.get("terminal_id") in tids and str(r.get("verdict", "")).lower() not in ("ok", "blocked"):
                out.setdefault(r["terminal_id"], []).append({"file": p.name, **{k: v for k, v in r.items() if v not in ("", None, []) and k not in ("terminal_id", "country", "researcher_initials", "terminal_name")}})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--country", action="append", required=True)
    ap.add_argument("--export", type=Path, default=ROOT / "scripts" / "gem_export.csv")
    ap.add_argument("--prior", type=Path)
    ap.add_argument("--qc", type=Path)
    ap.add_argument("--validation", type=Path)
    ap.add_argument("--no-wiki", action="store_true")
    ap.add_argument("--chunk", type=int, default=0, help="split a country with more terminals than this into <slug>-1, <slug>-2 ... (live terminals first), one agent each")
    ap.add_argument("--carriers", type=Path, default=CARRIERS, help="LNG carriers backend csv; skipped when the file is not there")
    a = ap.parse_args(argv)
    with open(a.export, encoding="utf-8-sig") as fh:
        rows = [r for r in csv.DictReader(fh) if r["Country/Area"] in a.country]
    tids = {r["TerminalID"] for r in rows}
    val = {}
    if a.validation:
        for i in json.loads(a.validation.read_text())["items"]:
            if i["terminal_id"] in tids:
                val.setdefault(i["terminal_id"], []).append({k: i[k] for k in ("unit_id", "section", "item", "message", "kind", "task")})
    prior, qc = records(a.prior, tids), records(a.qc, tids)
    vessels = carrier_vessels(a.carriers)
    if not vessels:
        print(f"no LNG carriers backend at {a.carriers}; vessel names are not compared", file=sys.stderr)
    out = a.dir / "_inputs"
    out.mkdir(parents=True, exist_ok=True)
    for c in a.country:
        terms = []
        for t in dict.fromkeys(r["TerminalID"] for r in rows if r["Country/Area"] == c):
            rs = [r for r in rows if r["TerminalID"] == t]
            live = [{k: v for k, v in r.items() if v.strip() and k not in SKIP and k != "StatusTimelineJSON"} for r in rs]
            for l, r in zip(live, rs):
                l["_timeline"] = json.loads(r["StatusTimelineJSON"] or "{}")
            w = {"citations": []} if a.no_wiki else wiki_links(rs[0]["Wiki"])
            terms.append({"terminal_id": t, "terminal_name": rs[0]["TerminalName"], "units": live, "owed": owed(rs),
                          "validation_items": val.get(t, []), "earlier_batch_records": prior.get(t, []), "earlier_qc_findings": qc.get(t, []),
                          "carriers_tracker_vessels": vessel_match(rs[0].get("FloatingVesselName", ""), vessels) if vessels else [],
                          "wiki_page_ok": w.get("ok"), "wiki_outside_links": w.get("citations", [])})
        parts = [(slug(c), terms)]
        if a.chunk and len(terms) > a.chunk:
            terms.sort(key=lambda t: not any(u.get("Status", "").lower() in LIVE for u in t["units"]))
            n = -(-len(terms) // a.chunk)
            size = -(-len(terms) // n)
            parts = [(f"{slug(c)}-{i + 1}", terms[i * size:(i + 1) * size]) for i in range(n)]
        for sl, terms in parts:
          p = out / f"{sl}.json"
          p.write_text(json.dumps({"country": c, "slug": sl, "terminals": terms}, ensure_ascii=False, indent=1), encoding="utf-8")
          print(f"{p.name}: {len(terms)} terminals, {sum(len(t['units']) for t in terms)} units, {sum(len(t['owed']) for t in terms)} owed, "
              f"{sum(len(t['validation_items']) for t in terms)} validation items, {sum(len(t['wiki_outside_links']) for t in terms)} wiki links, "
              f"{sum(1 for t in terms if not t['wiki_page_ok'])} wiki pages not read, {p.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
