#!/usr/bin/env python3
"""
sweep_coverage.py — Fail while a country's sweep still owes an answer.

Compares <dir>/<slug>.coverage.json (written by the country agent) with
<dir>/_inputs/<slug>.json (written by sweep_inputs.py). A country counts as
done only when every owed column, validation item and gem.wiki outside link
has an answer, and every answer that says something was staged has a staged
record behind it.

coverage.json:
  {"fields": [{"terminal_id","unit_id","field","verdict","source","searched"}],
   "wiki_links": [{"url","outcome","note"}],
   "validation": [{"terminal_id","unit_id","item","answer"}],
   "industry_reports": [{"terminal_id","report","outcome","page","note"}],
   "leads": [{"name","outcome","why"}]}            (discovery: <slug>.disc.coverage.json, leads only)
  field verdict:  confirmed (needs source) | staged (needs a record) | unresolved (needs searched) | not_applicable (needs searched, saying why)
  link outcome:   used | no_value | not_this_terminal | dead | blocked
  industry:       report is GIIGNL or IGU; outcome used | agrees | conflicts | not_listed; page is "2026 p. 83"; checked with --industry
  lead outcome:   new_record | matched | monitor | dropped
  discovery also owes "sources": [{"source", "outcome", "note"}], one for each key in SOURCES: outcome searched (note = what was
                  read and what it showed) | blocked (note = what was tried) | none_exists (note = why)
  a confirmed answer's link must have a passing entry in one of the folder's url_verifier_log*.jsonl files (map links excepted)

Usage: python scripts/sweep_coverage.py batches/staging/<scope> [slug ...] [--discovery] [--industry]     exit 1 while anything is owed
"""
import json
import sys
from pathlib import Path

VERDICTS = {"confirmed": "source", "staged": None, "unresolved": "searched", "not_applicable": "searched"}
LINKS = {"used", "no_value", "not_this_terminal", "dead", "blocked"}
LEADS = {"new_record", "matched", "monitor", "dropped"}
INDUSTRY = {"used", "agrees", "conflicts", "not_listed"}
# What a discovery pass must say it looked at, whatever it found. A source nobody opened reads the same as an empty one otherwise.
SOURCES = {
    "regulator": "the energy or gas regulator: licences, tariff decisions, annual report",
    "state_company": "the state gas, oil or LNG company: annual report, project pages, tenders",
    "ministry_plan": "the energy ministry and the current national energy or power plan",
    "ports": "each port authority that could host a terminal",
    "development_banks": "World Bank, IFC, ADB, AIIB, JICA and export credit agency project pages",
    "tenders": "tender and procurement notices for a terminal, a floating unit or its studies",
    "trade_press": "LNG trade press for the last 24 months",
    "local_press": "national press in the local language",
    "industry_reports": "the GIIGNL and IGU report passages for the country",
    "gem_wiki_pages": "the gem.wiki LNG pages for the country, compared with the export",
    "dead_sites": "every cancelled or shelved terminal in the country, searched for a new project at the same site",
    "field_operators": "upstream oil and gas operators with floating LNG or gas export plans",
    "older_proposals": "proposals from before 2020 that were dropped and never entered GEM",
}
SOURCE_OUTCOMES = {"searched", "blocked", "none_exists"}
MAP_LINKS = ("google.com/maps", "maps.app.goo.gl", "openstreetmap.org", "bing.com/maps", "wikimapia.org")
PAIRS = {"Latitude": {"Latitude", "Longitude", "Accuracy"}, "Capacity": {"Capacity", "CapacityUnits"}, "Cost": {"Cost", "CostUnits", "CostYear"}}


# Only these can be answered by a timeline entry; any other field needs its own update record.
ON_TIMELINE = {"Status", "ProposalYear", "ConstructionYear", "ActualFIDYear", "ActualStartYear", "OriginalPlannedStartYear", "LatestPlannedStartYear", "PlannedStopYear", "ShelvedYear", "CancelledYear", "StopYear"}


def load(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def passed_links(folder):
    """Links with a passing check in any of the folder's verifier logs, or None when the folder has no log."""
    logs = sorted(Path(folder).glob("url_verifier_log*.jsonl"))
    if not logs:
        return None
    ok = set()
    for p in logs:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                j = json.loads(line)
            except ValueError:
                continue
            if j.get("ok"):
                ok.add(str(j.get("url")).strip())
    return ok


def check(folder, slug):
    folder = Path(folder)
    passed = passed_links(folder)
    inp = load(folder / "_inputs" / f"{slug}.json", None)
    if inp is None:
        return [f"no _inputs/{slug}.json; run sweep_inputs.py first"]
    cov = load(folder / f"{slug}.coverage.json", None)
    if cov is None:
        return [f"{slug}.coverage.json is missing"]
    bad = []
    staged = {(r.get("terminal_id"), r.get("unit_id"), r.get("field_name")) for r in load(folder / f"{slug}.updates.json", [])}
    lined = {(r.get("terminal_id"), r.get("unit_id")) for r in load(folder / f"{slug}.timeline.json", [])}
    got = {(f.get("terminal_id"), f.get("unit_id"), f.get("field")): f for f in cov.get("fields", [])}
    links = {x.get("url"): x for x in cov.get("wiki_links", [])}
    vals = {(v.get("terminal_id"), v.get("unit_id", ""), v.get("item")): v for v in cov.get("validation", [])}
    for t in inp["terminals"]:
        tid, name = t["terminal_id"], t["terminal_name"]
        for o in t["owed"]:
            f = got.get((tid, o["unit_id"], o["field"]))
            where = f"{name} {o['unit_id']} {o['field']}"
            if not f:
                bad.append(f"{where}: no answer")
                continue
            v = f.get("verdict")
            if v not in VERDICTS:
                bad.append(f"{where}: verdict {v!r} is not one of {sorted(VERDICTS)}")
            elif VERDICTS[v] and not str(f.get(VERDICTS[v]) or "").strip():
                bad.append(f"{where}: {v} needs {VERDICTS[v]!r}")
            elif v == "confirmed" and not str(f["source"]).startswith("http"):
                bad.append(f"{where}: confirmed needs the link that states the value")
            elif v == "confirmed" and passed is not None and not any(m in f["source"] for m in MAP_LINKS) and not any(u.strip(",;") in passed for u in str(f["source"]).split()):
                bad.append(f"{where}: confirmed, but the link has no passing check in the verifier log: {str(f['source'])[:90]}")
            elif v == "staged":
                names = PAIRS.get(o["field"], {o["field"]}) | ({o["ref_field"]} if o["ref_field"] else set())
                units = {u["UnitID"] for u in t["units"]} | {"", None}
                if not any((tid, u, n) in staged for u in units for n in names) and not (o["field"] in ON_TIMELINE and any(k[0] == tid and (not k[1] or k[1] in units) for k in lined)):
                    bad.append(f"{where}: says staged, but no record in {slug}.updates.json")
        for w in t["wiki_outside_links"]:
            x = links.get(w["url"])
            if not x or x.get("outcome") not in LINKS:
                bad.append(f"{name}: wiki link not accounted for: {w['url']}")
        for i in t["validation_items"]:
            if not (vals.get((tid, i["unit_id"] or "", i["item"])) or {}).get("answer"):
                bad.append(f"{name}: validation item not answered: {i['item']}")
    return bad


def check_industry(folder, slug):
    """Every terminal needs an answer for the GIIGNL and the IGU reports (scripts/industry_reports.py)."""
    inp = load(Path(folder) / "_inputs" / f"{slug}.json", None)
    if inp is None:
        return [f"no _inputs/{slug}.json; run sweep_inputs.py first"]
    got = {(x.get("terminal_id"), x.get("report")): x for x in load(Path(folder) / f"{slug}.coverage.json", {}).get("industry_reports", [])}
    bad = []
    for t in inp["terminals"]:
        for rep in ("GIIGNL", "IGU"):
            x = got.get((t["terminal_id"], rep), {})
            if x.get("outcome") not in INDUSTRY:
                bad.append(f"{t['terminal_name']}: no answer for the {rep} reports")
            elif x["outcome"] != "not_listed" and not (x.get("page") and x.get("note")):
                bad.append(f"{t['terminal_name']}: {rep} answer needs the edition, page and a note")
    return bad


def check_leads(folder, slug):
    cov = load(Path(folder) / f"{slug}.disc.coverage.json", None)
    if cov is None:
        return [f"{slug}.disc.coverage.json is missing"]
    ls = cov.get("leads", [])
    bad = ([] if ls else ["no leads recorded"]) + [f"lead {x.get('name')!r}: needs an outcome and why" for x in ls if x.get("outcome") not in LEADS or not str(x.get("why") or "").strip()]
    got = {x.get("source"): x for x in cov.get("sources", [])}
    for key, what in SOURCES.items():
        x = got.get(key) or {}
        if x.get("outcome") not in SOURCE_OUTCOMES or len(str(x.get("note") or "").strip()) < 20:
            bad.append(f"source not answered: {key} ({what})")
    return bad


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    args = sys.argv[2:]
    disc = "--discovery" in args
    slugs = [a for a in args if not a.startswith("--")] or (
        sorted(p.name[:-len(".disc.coverage.json")] for p in folder.glob("*.disc.coverage.json")) if disc else
        sorted(p.stem for p in (folder / "_inputs").glob("*.json") if p.stem not in ("validation_report", "fsru_sync")))
    fail = 0
    for s in slugs:
        bad = (check_leads if disc else check)(folder, s)
        if "--industry" in args:
            bad += check_industry(folder, s)
        print(f"{s}: {'complete' if not bad else str(len(bad)) + ' owed'}")
        for b in bad[:40]:
            print("  - " + b)
        if len(bad) > 40:
            print(f"  ... and {len(bad) - 40} more")
        fail |= bool(bad)
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
