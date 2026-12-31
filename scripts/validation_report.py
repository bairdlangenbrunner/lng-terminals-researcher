#!/usr/bin/env python3
"""
validation_report.py — Fold the website's Validation Report into the QC pass.

The GEM website validates every terminal when it is saved and stores the
result on the plant (missing data sources, blank required fields, an interim
facility with no planned closure). gem-db-ops `gem_validation.py` exports that
as one row per error; this script classifies each row for the LNG QC pass
(QC SOP 3.0) and cross-checks it against the fresh all-fields export.

Why cross-check: the report is computed at SAVE time, so an item is stale
whenever the data changed through a path that did not re-save the plant.
For every "Please supply a datasource" item the script looks at the mapped
`[ref]` cell in the fresh export; if the cell is now filled the item is marked
`export_now_filled` and treated as already cleared (it drops out of the
to-do list but is still counted, so the memo can say how stale the report is).

Classification (`kind`):
  fix      a value or [ref] a researcher can supply from a source -> Update batch worklist
  person   needs a click in the web UI that the export cannot show (Opposition / Defeated
           data sources, which have no export [ref] column)
  cleared  the fresh export already carries the value the report says is missing

Usage (from scripts/):
    python validation_report.py                       # live DB -> work/validation_lng.{json,md}
    python validation_report.py --input ../../gem-db-ops/lng/validation_lng.csv
    python validation_report.py --out-dir ../batches/staging/qc-<stamp>_ET   # also copy the JSON there
    python validation_report.py --closeout            # exit 1 while any fix/person item remains

Requires GEM_READONLY_DB_URL unless --input is given. Never writes to the DB.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import paths

# Validation item field -> export column the data source lands in.
REF_COLUMN = {
    "Capacity": "Capacity [ref]",
    "Facility Type": "FacilityType [ref]",
    "Location": "Location [ref]",
    "Status Timeline": "Status [ref]",
    "Owner 1": "Owner [ref]",
    "Owner 2": "Owner [ref]",
    "Owner 3": "Owner [ref]",
    "Owner 4": "Owner [ref]",
    "Cost": "Cost [ref]",
    "Fuel Source": "Source [ref]",
    "Pipeline": "Pipelines [ref]",
    "Associated Projects": "AssociatedTerminals [ref]",
    "Financing": "Financing [ref]",
    "Vessel": "FloatingVesselName [ref]",
    "Vessel Owner": "VesselOwner [ref]",
    "Vessel Operator": "VesselOperator [ref]",
}
# Data-source items with no [ref] column in the export (the UI stores the
# source on the record itself). The export cannot show whether they were fixed.
NO_EXPORT_REF = {"Opposition", "Defeated"}

REQUIRED_COLUMN = {
    "Capacity Unit": "CapacityUnits",
    "Cost Unit": "CostUnits",
    "Cost Year": "CostYear",
}


def load_export(path: Path):
    """Index the fresh export by TerminalID and by UnitID."""
    by_terminal, by_unit = defaultdict(list), {}
    with open(path, newline="", encoding="utf-8-sig") as fh:  # export carries a BOM
        for row in csv.DictReader(fh):
            by_terminal[row["TerminalID"]].append(row)
            by_unit[row["UnitID"]] = row
    return by_terminal, by_unit


def rows_for(err, by_terminal, by_unit):
    """The export rows an item applies to: the named unit, else every unit-row."""
    if err["unit_export_id"] and err["unit_export_id"] in by_unit:
        return [by_unit[err["unit_export_id"]]]
    return by_terminal.get(err["plant_export_id"], [])


def classify(err, by_terminal, by_unit) -> dict:
    section, field, msg = err["section"], err["field"], err["message"]
    rows = rows_for(err, by_terminal, by_unit)
    in_export = bool(rows)
    out = {
        "terminal_id": err["plant_export_id"],
        "terminal": err["plant_name"],
        "country": err["country"],
        "unit_id": err["unit_export_id"],
        "unit": err["unit_label"],
        "section": section,
        "item": err["item"],
        "message": msg,
        "report_date": err["plant_modified"],
        "in_export": in_export,
        "export_column": "",
        "export_value": "",
        "kind": "fix",
        "task": "",
    }
    if section == "Data Sources":
        if field in NO_EXPORT_REF:
            out["kind"] = "person"
            out["task"] = (f"Add a data source for {field} in the web UI. The export has no "
                           f"{field} reference column, so this cannot be checked or staged from the export.")
            return out
        col = REF_COLUMN.get(field)
        if col is None:
            out["task"] = f"Add a data source for {field}. No export column mapped for this item; check the record in the web UI."
            return out
        out["export_column"] = col
        filled = [r[col].strip() for r in rows if r.get(col, "").strip()]
        if rows and len(filled) == len(rows):
            out["kind"] = "cleared"
            out["export_value"] = filled[0][:200]
            out["task"] = f"{col} is filled in the fresh export; the report predates the fix. Re-save the terminal in the web UI to clear it."
        else:
            unit = f' on unit "{err["unit_label"]}"' if err["unit_label"] else ""
            out["task"] = f"Find a source for the {field.lower()}{unit} and stage it in {col} (ref edits merge, never replace)."
        return out
    if section == "Required":
        col = REQUIRED_COLUMN.get(field, "")
        out["export_column"] = col
        vals = [r.get(col, "").strip() for r in rows] if col else []
        if col and rows and all(vals):
            out["kind"] = "cleared"
            out["export_value"] = vals[0]
            out["task"] = f"{col} is filled in the fresh export; re-save the terminal to clear the report."
        else:
            out["task"] = f"{msg}. Stage {col or field} (a value the paired numeric cell needs; see unit_conventions.md)."
        return out
    if section == "Interim Facility":
        out["export_column"] = "PlannedStopYear"
        vals = [r.get("PlannedStopYear", "").strip() for r in rows]
        if rows and all(vals):
            out["kind"] = "cleared"
            out["export_value"] = vals[0]
            out["task"] = "PlannedStopYear is filled in the fresh export; re-save the terminal to clear the report."
        else:
            out["task"] = ("Terminal is marked an interim facility with no planned closure. Research the planned "
                           "retirement or replacement year and stage PlannedStopYear plus a planned stop "
                           "timeline entry, or stage TempFacility = permanent replacement if the interim tag is wrong.")
        return out
    out["task"] = f"{section}: {msg}. Unrecognized section; check the record in the web UI."
    return out


def fetch_live():
    gem_query = paths._import_db_ops()  # puts gem-db-ops on sys.path
    import gem_validation  # noqa: PLC0415
    engine = paths.get_engine()
    plants, errors = gem_validation.fetch_validation(engine, gem_query.PROJECT_TYPES["lng"])
    return gem_validation.summarize(plants, errors), errors


def read_csv(path: Path):
    with open(path, newline="", encoding="utf-8") as fh:
        errors = list(csv.DictReader(fh))
    return {"errors": len(errors), "source_csv": str(path)}, errors


def write_md(path: Path, summary: dict, items: list[dict]):
    lines = [f"# Backend validation report, LNG terminals, {date.today().isoformat()}", ""]
    lines.append(f"Plants with errors in the website report: {summary.get('plants_with_errors', '?')} of {summary.get('plants', '?')}; error rows: {summary.get('errors')}. Oldest report still carrying an error: {summary.get('oldest_report_with_errors', '?')}.")
    k = summary["by_kind"]
    lines.append(f"After the export cross-check: {k.get('fix', 0)} to research (fix), {k.get('person', 0)} web-UI clicks (person), {k.get('cleared', 0)} already cleared in the fresh export.")
    lines.append("")
    for kind, heading in (("fix", "To research and stage (Update batch worklist)"),
                          ("person", "Web UI only"),
                          ("cleared", "Already fixed in the export; re-save to clear")):
        sel = [i for i in items if i["kind"] == kind]
        if not sel:
            continue
        lines += [f"## {heading} ({len(sel)})", "", "| Terminal | Country | Unit | Item | Task |", "|---|---|---|---|---|"]
        for i in sorted(sel, key=lambda x: (x["country"], x["terminal"], x["item"])):
            lines.append(f"| {i['terminal']} ({i['terminal_id']}) | {i['country']} | {i['unit']} | {i['item']} | {i['task']} |")
        lines.append("")
    path.write_text("\n".join(lines))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, help="validation CSV from gem-db-ops gem_validation.py (default: query the live read-only DB)")
    ap.add_argument("--export", type=Path, default=paths.gem_export_csv(), help="fresh all-fields export (default scripts/gem_export.csv)")
    ap.add_argument("--out-dir", type=Path, help="also copy validation_report.json into this QC staging dir")
    ap.add_argument("--closeout", action="store_true", help="exit 1 while any fix or person item remains")
    args = ap.parse_args(argv)

    if not args.export.is_file():
        sys.exit(f"error: fresh export not found at {args.export}; pull it first (docs/workflows.md fresh-pull shorthand)")
    by_terminal, by_unit = load_export(args.export)
    summary, errors = read_csv(args.input) if args.input else fetch_live()
    items = [classify(e, by_terminal, by_unit) for e in errors]
    summary["by_kind"] = dict(Counter(i["kind"] for i in items))
    summary["not_in_export"] = sorted({i["terminal_id"] for i in items if not i["in_export"]})
    summary["by_section"] = dict(Counter(i["section"] for i in items))
    summary["terminals_with_open_items"] = len({i["terminal_id"] for i in items if i["kind"] != "cleared"})
    summary["export"] = str(args.export)
    summary["generated"] = date.today().isoformat()

    work = paths.work_dir()
    out_json = work / "validation_lng.json"
    out_json.write_text(json.dumps({"summary": summary, "items": items}, indent=1, ensure_ascii=False))
    write_md(work / "validation_lng.md", summary, items)
    print(f"wrote {out_json} and {work / 'validation_lng.md'}")
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(out_json, args.out_dir / "validation_report.json")
        print(f"copied -> {args.out_dir / 'validation_report.json'}")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("by_field",)}, indent=1, ensure_ascii=False))
    open_items = summary["by_kind"].get("fix", 0) + summary["by_kind"].get("person", 0)
    if args.closeout and open_items:
        print(f"closeout: {open_items} validation items still open", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
