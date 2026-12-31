#!/usr/bin/env python3
"""
Build the terminals review page's dataset from one or more staging folders.

    python3 review_app/review_data.py --dirs batches/staging/thailand

One card per terminal. A line is one change to decide (scripts/review_records.py decides which staged records make up one change and what its id is); an item is a question or a note to answer. Current values, current links and the status timeline come from the LNG export (scripts/gem_export.csv, or --export-csv), so pull a fresh one first: a change GEM already holds is marked and does not count as undecided, and a cell that changed since the batch was staged is marked too.

Nothing here reads or writes the GEM database or Google. The satellite tiles are the only network use, and they are cached under work/tiles.
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import math
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import paths  # noqa: E402
import review_app  # noqa: E402,F401  (puts ../gem-review-app on sys.path)
import review_records as rr  # noqa: E402
from normalize import effective_status  # noqa: E402
from review_app import geo  # noqa: E402
from review_core import assets as core_assets  # noqa: E402

ET = ZoneInfo("America/New_York")
LOC_ZOOM = 16
TILE_UA = "Mozilla/5.0 (lng-terminals-researcher review page)"
TIERS = {"green": "high", "blue": "high", "yellow": "medium", "red": "low"}
CAPTIVE_FIELDS = ("captive_category", "hardware_summary", "mechanical", "hybrid_basis", "gogpt_plant_id", "gogpt_plant", "gogpt_wiki_url", "gogpt_match_note")
# export columns shown on the card for each unit
UNIT_COLUMNS = ("UnitName", "Status", "Substatus", "Capacity", "CapacityUnits", "FloatingVesselName", "ActualStartYear", "LatestPlannedStartYear", "LastUpdated", "Researcher")
# a new row's notes explain the row to the reviewer, so the page shows them under "notes" and not as a field to enter (Baird 2026-12-28).
# The staged files keep the export's column names, which the workbook builder needs.
ROW_NOTES = ("notes", "ResearcherNotesProject", "ResearcherNotesUnit")
# bookkeeping in a staged new row that is not a cell to paste
ROW_SKIP = {"confidence_overall", "confidence_per_field", "researcher_initials", "Researcher", "LastUpdated", *ROW_NOTES}


def links(v):
    """Source links of a question or note: a url, a list of urls, or a list of {url, title}."""
    v = v if isinstance(v, list) else [v] if v else []
    return list(dict.fromkeys(u for x in v for u in rr.split_urls(x.get("url") if isinstance(x, dict) else x)))


def rel(path):
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return p.name


def clean(v):
    """A cell as text; the staged "--" and "None" stand for blank."""
    s = rr.norm(v)
    return "" if s in ("--", "None", "null") else s


# ---------------------------------------------------------------- the export

def load_export(csv_path):
    """({unit_id: row}, {terminal_id: [rows]}, header); empty when the file is not there."""
    p = Path(csv_path)
    if not p.exists():
        return {}, {}, []
    with p.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        rows = [{k: rr.norm(v) for k, v in row.items() if k} for row in r]
        header = [h for h in (r.fieldnames or []) if h]
    by_unit, by_terminal = {}, {}
    for row in rows:
        by_unit[row.get("UnitID", "")] = row
        by_terminal.setdefault(row.get("TerminalID", ""), []).append(row)
    return by_unit, by_terminal, header


def timeline_of(row):
    """A unit's status history from the export's StatusTimelineJSON: {"milestones": [...], "scheduled": [...]}."""
    try:
        t = json.loads(row.get("StatusTimelineJSON") or "{}")
    except json.JSONDecodeError:
        return None
    ms = [{"status": m.get("status") or "", "substatus": m.get("substatus") or "", "when": when(m.get("month"), m.get("year"))} for m in t.get("milestones") or []]
    sc = [{"status": s.get("status") or "", "when": when(s.get("plannedMonth"), s.get("plannedYear")), "stated": rr.norm(s.get("reportedYear")), "withdrawn": bool(s.get("withdrawn"))} for s in t.get("scheduled") or []]
    return {"milestones": ms, "scheduled": sc} if ms or sc else None


def when(part, year):
    return " ".join(x for x in (clean(part), clean(year)) if x)


def timelines_for(units, by_unit):
    """The units' histories, with units that share one shown once: [{units: [names], milestones, scheduled}]."""
    out = []
    for u in units:
        row = by_unit.get(u)
        t = timeline_of(row) if row else None
        if not t:
            continue
        name = row.get("UnitName") or ""
        hit = next((o for o in out if o["milestones"] == t["milestones"] and o["scheduled"] == t["scheduled"]), None)
        if hit:
            hit["units"].append(name)
        else:
            out.append({"units": [name], **t})
    return out


# ---------------------------------------------------------------- satellite tiles and location

def _tile_path(z, x, y):
    return paths.work_dir() / "tiles" / str(z) / str(x) / f"{y}.jpg"


def fetch_tile(zxy):
    z, x, y = zxy
    path = _tile_path(z, x, y)
    for _ in range(2):
        if path.exists():
            return
        try:
            req = urllib.request.Request(geo.tile_url(x, y, z), headers={"User-Agent": TILE_UA})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError:
            continue


def tile_block(lat, lon):
    """The 2 by 2 block of tiles the page draws around a point (the same grid as ext.js locPane)."""
    tx, ty = geo.tile_xy(lat, lon, LOC_ZOOM)
    x0, y0 = math.floor(tx - 0.5), math.floor(ty - 0.5)
    return x0, y0, [(LOC_ZOOM, x0 + dx, y0 + dy) for dy in (0, 1) for dx in (0, 1)]


def embed_tiles(points):
    """Give every point its tiles as data URIs, because an artifact page may not load pictures from other hosts. A point whose tiles cannot be fetched keeps none, and the page says so."""
    jobs = {z for p in points for z in tile_block(p["lat"], p["lon"])[2] if not _tile_path(*z).exists()}
    if jobs:
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(fetch_tile, sorted(jobs)))
    for p in points:
        x0, y0, zs = tile_block(p["lat"], p["lon"])
        files = [_tile_path(*z) for z in zs]
        if all(f.exists() for f in files):
            p["tiles"] = {"z": LOC_ZOOM, "x0": x0, "y0": y0,
                          "uris": ["data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode("ascii") for f in files]}


def point(lat, lon, accuracy):
    lat, lon = geo.parse_coord(lat), geo.parse_coord(lon)
    ok = geo.valid_point(lat, lon)
    return {"lat": lat if ok else None, "lon": lon if ok else None, "accuracy": clean(accuracy), "tiles": {}, **(geo.links_for(lat, lon) if ok else {})}


def georef_folder(recs, scope_dir):
    """(folder or None, figure_placed). The folder is the record's own `georef_dir` (relative to the scope folder), or the scope's only georef_* folder when the note says the point was read off a figure."""
    named = next((r.get("georef_dir") for r in recs if r.get("georef_dir")), None)
    placed = bool(named) or any("georeferenc" in rr.norm(r.get("source_notes")).lower() for r in recs)
    if named:
        d = Path(scope_dir) / named
        return (d if d.is_dir() else None), placed
    found = sorted(p for p in Path(scope_dir).glob("georef_*") if p.is_dir()) if placed else []
    return (found[0] if len(found) == 1 else None), placed


def location_block(current, proposed, recs, scope_dir):
    """The satellite comparison of a coordinate change, with the georeference overlay when the point was read off a figure."""
    a, b = point(*current), point(*proposed)
    loc = {"current": a, "proposed": b, "moved_m": geo.distance_m(a["lat"], a["lon"], b["lat"], b["lon"])}
    folder, placed = georef_folder(recs, scope_dir)
    if placed:
        loc["figure_placed"] = True
        loc["images"] = []
        for name, caption in (("verify_point.png", "the proposed point on the satellite picture"), ("verify_fig.png", "the document's figure with the point marked")):
            f = folder / name if folder else None
            try:
                got = core_assets.prepare(f, ROOT) if f and f.exists() else None
            except ImportError:
                print(f"review_data: Pillow is not installed, so {rel(f)} is left out (python3 -m pip install Pillow)", file=sys.stderr)
                got = None
            if got:
                loc["images"].append({"role": "render", "caption": caption, "path": rel(f), "url": "", **{k: got[k] for k in ("asset", "width", "height")}})
        fit = folder / "fit.json" if folder else None
        if fit and fit.exists():
            loc["fit_m"] = json.loads(fit.read_text(encoding="utf-8")).get("rmse_m")
    return loc


# ---------------------------------------------------------------- lines

def link_checks(scope_dir):
    """{url: latest check} from the batch's url_verifier_log*.jsonl; a pass is kept over a failed later try with other words."""
    out = {}
    for p in sorted(Path(scope_dir).rglob("url_verifier_log*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            u = r.get("url")
            if u and (r.get("ok") or not (out.get(u) or {}).get("ok")):
                out[u] = {"ok": bool(r.get("ok")), "words": [str(x) for x in r.get("expected") or []], "why": clean(r.get("reason")), "when": clean(r.get("ts"))[:10]}
    return out


def base(kind, record_id, card, label, group="lines"):
    o = {"key": f"{label}::{record_id}", "record_id": record_id, "pid": card["pid"], "dir": label, "kind": kind, "reviewed": False}
    if group == "lines":
        o.update(default="hold", decision=None, severity="major")
    else:
        o["call"] = None
    return o


def db_refs(rows):
    """{link: {"X [ref]": [unit ids]}}: every link the database holds now for one terminal, so the page can
    say whether a proposed source is already in the database and where."""
    out = {}
    for row in rows:
        for col, text in row.items():
            if col.endswith("[ref]"):
                for u in rr.split_urls(text):
                    if u.lower().startswith("http"):
                        units = out.setdefault(u, {}).setdefault(col, [])
                        if row.get("UnitID", "") not in units:
                            units.append(row.get("UnitID", ""))
    return out


def unit_text(units, card, by_unit):
    """The unit names a change covers, for the line's small print and for grouping."""
    known = [u["unit_id"] for u in card["units"]]
    if len(units) > 1 and known and set(known) <= set(units):
        return f"all {len(known)} units"
    names = [clean((by_unit.get(u) or {}).get("UnitName")) or (u if len(known) > 1 else "") for u in units]
    return ", ".join(n for n in names if n)


def change_line(c, recs, card, label, by_unit, header, scope_dir):
    """One review line for one change of scripts/review_records.changes."""
    cols, rc = c["columns"], c["ref_col"]
    rows = [by_unit[u] for u in c["units"] if u in by_unit]
    row = rows[0] if rows else {}
    current = {x: row.get(x, c["old"].get(x, "")) for x in cols}
    current_ref = rr.split_urls(row.get(rc, ""))
    refs = c["refs"]
    if refs is None and c["delete"]:
        refs = []                          # the workbook clears the citation with the value
    kind = ("location" if "Latitude" in cols or "Longitude" in cols else "status" if "Status" in cols else
            "captive" if "CaptiveGasPower" in cols else "sources" if not cols else "value")
    ln = base(kind, c["record_id"], card, label)
    confs = [clean(r.get("confidence")) for r in recs]
    worst = next((x for x in ("red", "yellow", "green", "blue") if x in confs), "yellow")
    values_same = bool(rows) and all(rr.same(r.get(x, ""), c["values"][x]) for r in rows for x in cols)
    refs_in = refs is None or (bool(rows) and all(set(refs) <= set(rr.split_urls(r.get(rc, ""))) if not c["delete"] else not rr.split_urls(r.get(rc, "")) for r in rows))
    rechecked = bool(cols) and all(rr.same(c["old"][x], c["values"][x]) for x in cols)
    ln.update(column=c["column"], columns=cols, units=c["units"], unit_text=unit_text(c["units"], card, by_unit), current=current,
              proposed=c["values"].get(cols[0], "") if cols else "", proposed_values=c["values"], ref_col=rc, current_ref=current_ref,
              tier=TIERS.get(worst, "medium"), confidence=worst, delete=c["delete"],
              notes="\n\n".join(dict.fromkeys(clean(r.get("source_notes")) for r in recs if clean(r.get("source_notes")))),
              scope_note=next((clean(r.get("scope_note")) for r in recs if clean(r.get("scope_note"))), ""))
    dead = list(dict.fromkeys(u for r in recs for k in ("dropped_urls_dead", "dropped_urls_banned", "dropped_urls_wrong_project", "dropped_urls_superseded") for u in rr.split_urls(r.get(k) or [])))
    if refs is not None:
        ln["proposed_refs"] = refs
        ln["remove_refs"] = [u for u in current_ref if u not in refs]
        loose = [u for u in ln["remove_refs"] if u not in dead]
        if loose and not c["delete"]:
            ln["warnings"] = [f"This would remove {len(loose)} link{'s' if len(loose) > 1 else ''} GEM has now, and the research does not say why. Keep the old links when you paste, unless you know they are wrong."]
    if rows and values_same and refs_in and (cols or refs is not None):
        ln["in_gem"] = True
    elif rows and values_same and cols:
        ln["value_in_gem"] = True
    elif rows and any(not rr.same(r.get(x, ""), c["old"][x]) for r in rows for x in cols if x in header):
        ln["gem_changed"] = {x: c["old"][x] for x in cols if not rr.same(current[x], c["old"][x])}
    if rechecked:
        ln["rechecked"] = ln["reverified"] = True
    if by_unit and len(rows) < len(c["units"]):
        ln["missing_units"] = [u for u in c["units"] if u not in by_unit]
    if header:
        gone = [x for x in cols + ([rc] if refs else []) if x not in header and not x.startswith("ResearcherNotes")]
        if gone:
            ln["not_in_export"] = gone
    if ln.get("in_gem") or rechecked or kind == "sources":
        ln["severity"] = "minor"
    if kind == "status":
        ln["timelines"] = timelines_for(c["units"], by_unit)
    if kind == "location" and not c["delete"]:
        def cell(col, cur):
            return current.get(col, row.get(col, "")) if cur or col not in cols else c["values"][col]
        ln["location"] = loc = location_block([cell(x, True) for x in ("Latitude", "Longitude", "Accuracy")], [cell(x, False) for x in ("Latitude", "Longitude", "Accuracy")], recs, scope_dir)
        if ln.get("gem_changed") and loc["moved_m"] is not None and loc["moved_m"] < 2 and refs_in:   # the same point, typed with fewer digits
            ln.pop("gem_changed")
            ln.update(in_gem=True, severity="minor")
    if kind == "captive":
        ln["captive"] = {k: next((r[k] for r in recs if r.get(k) not in (None, "")), "") for k in CAPTIVE_FIELDS}
    return ln


def timeline_line(r, card, label, by_unit):
    ln = base("timeline", rr.timeline_id(r), card, label)
    uid = clean(r.get("unit_id"))
    status, year = clean(r.get("status")), clean(r.get("year"))
    text = " · ".join(x for x in (status, when(r.get("part_of_year"), year), clean(r.get("sub_status"))) if x)
    row = by_unit.get(uid)
    t = timeline_of(row) if row else None
    planned = clean(r.get("sub_status")).lower() == "planned"
    held = [m["when"].split()[-1:] for m in ((t or {}).get("scheduled" if planned else "milestones") or []) if m["status"].lower() == status.lower() and not m.get("withdrawn")]
    conf = clean(r.get("confidence"))
    warn = r.get("validation_warnings") or []
    ln.update(column="Status timeline", columns=["Status timeline"], units=[uid], unit_text=unit_text([uid], card, by_unit), current={}, proposed=text,
              proposed_values={"Status timeline": text}, operation=clean(r.get("operation")) or "append", ref_col="source", current_ref=[], proposed_refs=rr.split_urls(r.get("source_url")),
              tier=TIERS.get(conf, "medium"), confidence=conf or "yellow", notes=clean(r.get("notes")),
              warnings=[clean(w) for w in (warn if isinstance(warn, list) else [warn]) if clean(w)], timelines=timelines_for([uid], by_unit))
    # the same entry in parts, for the message that tells Claude in Chrome what to add to the unit's timelines
    sub = clean(r.get("sub_status"))
    ln["event"] = {"status": status, "sub_status": "" if sub.lower() in ("planned", "actual") else sub, "year": year, "part": clean(r.get("part_of_year")), "planned": planned,
                   "stated": clean(r.get("data_source_year")) or clean(r.get("reported_year")), "note": ""}
    if year and [year] in held:
        ln.update(in_gem=True, severity="minor")
    return ln


def new_row_line(r, kind, card, label, header):
    """A whole new terminal or unit as one line: its cells with the links each one cites."""
    ln = base(kind, (rr.new_terminal_id if kind == "new_terminal" else rr.new_unit_id)(r), card, label)
    conf = r.get("confidence_per_field") if isinstance(r.get("confidence_per_field"), dict) else {}
    cells, used = [], set()
    for k, v in r.items():
        if k in ROW_SKIP or rr.is_ref(k) or clean(v) == "" or k.startswith("_"):
            continue
        rc = rr.REF_MAP.get(k, f"{k} [ref]")
        used.add(rc)
        cells.append({"column": k, "value": clean(v) if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False), "refs": rr.split_urls(r.get(rc)), "tier": TIERS.get(conf.get(k), "")})
    for k, v in r.items():
        if rr.is_ref(k) and k not in used and rr.split_urls(v):
            cells.append({"column": k, "value": "", "refs": rr.split_urls(v), "tier": ""})
    overall = clean(r.get("confidence_overall") or r.get("confidence"))
    ln.update(column="new terminal" if kind == "new_terminal" else "new unit", columns=[], current={}, units=[],
              unit_text=clean(r.get("UnitName")), proposed=clean(r.get("TerminalName")), cells=cells, tier=TIERS.get(overall, "medium"), confidence=overall or "yellow",
              notes="\n\n".join(dict.fromkeys(clean(r.get(k)) for k in ROW_NOTES if clean(r.get(k)))))
    if header:
        gone = [c["column"] for c in cells if c["column"] not in header]
        if gone:
            ln["not_in_export"] = gone
    if geo.valid_point(r.get("Latitude"), r.get("Longitude")):
        ln["location"] = {"current": point("", "", ""), "proposed": point(r.get("Latitude"), r.get("Longitude"), r.get("Accuracy")), "moved_m": None}
    return ln


NEARBY_KM = 15
NAME_FILLER = {"lng", "fsru", "flng", "terminal", "terminals", "project", "import", "export", "port", "floating", "gas", "onshore", "offshore", "energy", "the", "of", "and", "ltd", "limited", "company", "new", "north", "south", "east", "west", "phase", "gem", "row"}


def name_words(country, *names):
    """The distinctive words in a terminal's names: filler, the country's own name and single letters dropped."""
    drop = NAME_FILLER | set(re.findall(r"[^\W_]+", rr.norm(country).lower()))
    return {w for n in names for w in re.findall(r"[^\W_]+", rr.norm(n).lower()) if w not in drop and len(w) > 1 and not w.isdigit()}


def duplicate_item(r, card, label, by_terminal, staged_new):
    """One question on a new terminal's card that names every terminal it could already be: those within NEARBY_KM, or in the same country with a distinctive word of the name in common. None when there is no such terminal."""
    def facts(x):
        lat, lon = geo.parse_coord(x.get("Latitude")), geo.parse_coord(x.get("Longitude"))
        country = clean(x.get("Country/Area") or x.get("Country"))
        return country.lower(), (lat, lon) if geo.valid_point(lat, lon) else None, name_words(country, clean(x.get("TerminalName")), clean(x.get("OtherNames")))
    country, at, words = facts(r)
    hits = []
    others = [(t, rows[0], "in GEM as " + ", ".join(dict.fromkeys(clean(u.get("Status")).lower() for u in rows if clean(u.get("Status"))))) for t, rows in by_terminal.items()]
    for t, x, state in others + [("", x, "also new in this batch") for x in staged_new if x is not r]:
        c2, at2, words2 = facts(x)
        km = geo.distance_m(*at, *at2) / 1000 if at and at2 else None
        shared = sorted(words & words2) if country and country == c2 else []
        near = km is not None and km <= NEARBY_KM
        if near or shared:
            why = [f"{km:.0f} km away" if km >= 1 else "less than 1 km away"] if near else []
            why += ["shares the name " + ", ".join(w.capitalize() for w in shared)] if shared else []
            hits.append((not near, km if near else 0, f"- {clean(x.get('TerminalName'))}{f' ({t})' if t else ''}, {state}: {' and '.join(why)}."))
    if not hits:
        return None
    it = base("concern", "duplicate:" + rr.new_terminal_id(r), card, label, "items")
    it.update(title="possible duplicate", finding="These terminals are close to this one or have a similar name. Some locations are approximate, so the distances are too.\n" + "\n".join(h[2] for h in sorted(hits)),
              recommendation="Check that this is a different project before adding it. If it is the same project, reject the new terminal and update the existing one.",
              level="medium", where="new terminal", paste_value="", links=[])
    return it


# ---------------------------------------------------------------- items

def concern_item(r, card, label, by_unit):
    it = base("concern", rr.qa_id(r), card, label, "items")
    field = clean(r.get("gem_field") or r.get("field_name"))
    uid = clean(r.get("unit_id"))
    it.update(title=clean(r.get("category")).replace("_", " ") or "question", finding=clean(r.get("issue")), recommendation=clean(r.get("suggested_action")),
              level=clean(r.get("severity")).lower(), where=", ".join(x for x in (unit_text([uid], card, by_unit) if uid else "", field) if x), paste_value=clean(r.get("paste_value")), links=links(r.get("supporting_urls")))
    return it


def wiki_item(r, card, label):
    it = base("wiki", rr.wiki_id(r), card, label, "items")
    it.update(title=clean(r.get("topic")).replace("_", " ") or "wiki note", finding=clean(r.get("wiki_text")), check=clean(r.get("verification_status")), links=links(r.get("source_urls")))
    return it


def entity_item(r, card, label):
    it = base("entity", rr.entity_id(r), card, label, "items")
    facts = [f"{k}: {clean(r.get(f))}" for k, f in (("type", "entity_type"), ("headquarters", "country_of_hq"), ("parent", "parent_entity")) if clean(r.get(f))]
    look = r.get("lookup_result_summary")
    it.update(title=clean(r.get("entity_name")), where=", ".join(facts), finding=clean(r.get("rationale_for_new_entity")),
              lookup_result=look if isinstance(look, str) else json.dumps(look, ensure_ascii=False) if look else "", links=[])
    return it


def monitor_item(r, card, label):
    it = base("monitor", rr.monitor_id(r), card, label, "items")
    miss = r.get("missing_threshold_elements")
    miss = ", ".join(map(clean, miss)) if isinstance(miss, list) else clean(miss)
    it.update(title=clean(r.get("candidate_name")), where=clean(r.get("country")), finding=clean(r.get("current_state")),
              recommendation=clean(r.get("watch_for")), reason=f"Still missing: {miss}" if miss else "", notes=clean(r.get("notes")), links=links(r.get("best_lead_url")))
    return it


def fsru_items(scope_dir, inputs, card_of, label):
    """One item per FSRU whose vessel fields disagree with the carrier tracker, for the terminals this batch already has a card for."""
    p = next((d / "fsru_sync.json" for d in (inputs, Path(scope_dir)) if (d / "fsru_sync.json").exists()), None)
    if not p:
        return
    for m in json.loads(p.read_text(encoding="utf-8")).get("matched_pairs") or []:
        bad = m.get("disagreements") or []
        card = card_of.get(clean(m.get("gem_terminal_id")))
        if not bad or card is None:
            continue
        imo = clean(m.get("carrier_imo"))
        text = "\n".join(d if isinstance(d, str) else f"- Vessel {clean(d.get('field'))}: this tracker has \"{clean(d.get('gem_value'))}\". The LNG carriers tracker has \"{clean(d.get('carrier_value'))}\"." for d in bad)
        text = f"The two trackers disagree about the vessel {clean(m.get('vessel_name'))}{' (IMO ' + imo + ')' if imo else ''}. One of them needs a fix.\n\n" + text
        it = base("fsru", f"{card['pid']}/fsru/" + rr.digest(clean(m.get("vessel_name")), text), card, label, "items")
        it.update(title=clean(m.get("vessel_name")), finding=text, where=clean(m.get("gem_unit_id")), links=[])
        card["items"].append(it)


def captive_items(inputs, card_of, label):
    p = inputs / "captive_gogpt_candidates.json"
    if not p.exists():
        return
    for r in json.loads(p.read_text(encoding="utf-8")):
        card = card_of.get(clean(r.get("terminal_id")))
        if card is None:
            continue
        it = base("captive", f"{card['pid']}/captive/" + rr.digest(clean(r.get("gogpt_candidate")), clean(r.get("basis"))), card, label, "items")
        it.update(title="gas plant tracker: " + (clean(r.get("gogpt_candidate")).lower() or "check"), where=f"{clean(r.get('electric_mw'))} MW" if clean(r.get("electric_mw")) else "",
                  finding=clean(r.get("basis")), notes=clean(r.get("mechanical_drive_note")), links=links(r.get("basis [ref]")))
        card["items"].append(it)


def unconfirmed_items(d, by_unit, card_of, card, label):
    """One question per terminal listing the values GEM holds that the research found no source for and left alone
    (the "unresolved" answers of the batch's coverage files). Without it a reviewer sees only what was changed and
    cannot tell a confirmed value from one nobody could confirm. Coordinates are left out: an unbuilt site has none to cite."""
    found = {}
    for p in sorted(d.glob("*.coverage.json")):
        if p.name.endswith(".disc.coverage.json"):
            continue
        for r in json.loads(p.read_text(encoding="utf-8")).get("fields") or []:
            col, uid, tid = clean(r.get("field")), clean(r.get("unit_id")), clean(r.get("terminal_id"))
            now = clean((by_unit.get(uid) or {}).get(col))
            if r.get("verdict") != "unresolved" or col in ("Latitude", "Longitude") or not now or tid not in by_unit_terminals(by_unit):
                continue
            found.setdefault(tid, {}).setdefault((col, now, clean(r.get("searched"))), []).append(uid)
    for tid, rows in found.items():
        k = card_of.get(tid) or card(tid)
        text = "\n".join(f"- {col}, now \"{now}\"{(' (' + unit_text(units, k, by_unit) + ')') if len(k['units']) > 1 and unit_text(units, k, by_unit) else ''}: {tried or 'no note on what was searched'}" for (col, now, tried), units in rows.items())
        it = base("concern", f"{k['pid']}/unconfirmed/" + rr.digest(text), k, label, "items")
        it.update(title="not confirmed", finding="The research found no source for these values, which GEM holds now, and proposes no change to them.\n\n" + text,
                  recommendation="Keep a value you know to be right. If you know a source, add it. If the value looks wrong, say so in the note.", level="low", where="", paste_value="", links=[])
        k["items"].append(it)


def by_unit_terminals(by_unit):
    return {clean(r.get("TerminalID")) for r in by_unit.values()}


# ---------------------------------------------------------------- terminals to check

IN_DEVELOPMENT = {"proposed", "construction", "shelved"}      # the statuses an update must always look at (docs/sops/update.md, stale_sweep.py dev_pipeline)


def add_checked(d, meta, by_terminal, card_of, card, label):
    """One "checked" line for every terminal in development the batch suggests no change for, so a reviewer
    looks it over and sets its Last Updated. The batch's coverage files say which terminals the research
    looked at; one in the batch's countries that they do not name is listed too, marked as not looked at.
    A batch without coverage files lists only the terminals it left a question or note on."""
    files = [p for p in sorted(d.glob("*.coverage.json")) if not p.name.endswith(".disc.coverage.json")]
    looked = {}
    for p in files:
        cov = json.loads(p.read_text(encoding="utf-8"))
        for group in ("fields", "validation", "industry_reports"):
            for r in cov.get(group) or []:
                n = looked.setdefault(clean(r.get("terminal_id")), {"confirmed": 0, "unresolved": 0})
                if group == "fields" and r.get("verdict") in n:
                    n[r["verdict"]] += 1
    scope = {clean(c).lower() for c in (meta.get("countries") or [])} if files else set()
    every = clean(meta.get("tier")).lower() == "exhaustive"
    for tid, rows in by_terminal.items():
        k = card_of.get(tid)
        if (k["lines"] if k else tid not in looked and clean(rows[0].get("Country/Area")).lower() not in scope):
            continue
        dev = [r for r in rows if effective_status(clean(r.get("Status")), clean(r.get("Substatus"))).lower() in IN_DEVELOPMENT]
        if not dev and every and tid in looked:
            dev = rows                     # an exhaustive batch looked at every terminal, so each one with no change is listed
        if not dev:
            continue
        k = k or card(tid)
        ln = base("checked", f"checked:{k['pid']}", k, label)
        since = clean(meta.get("started"))[:10]
        done = bool(since) and all(clean(r.get("LastUpdated"))[:10] >= since for r in dev)
        ln.update(severity="check", column="", columns=[], units=[r["UnitID"] for r in dev], check_units=[r["UnitID"] for r in dev],
                  looked_at=tid in looked or not files, research=looked.get(tid), checked_in_db=since if done else "")
        k["lines"].append(ln)


# ---------------------------------------------------------------- the dataset

def build(dirs, export_csv=None, tiles=True):
    csv_path = Path(export_csv or paths.gem_export_csv())
    by_unit, by_terminal, header = load_export(csv_path)
    if not header:
        print(f"review_data: no export at {csv_path}; current values are the ones staged with the batch", file=sys.stderr)
    cards, labels, countries, by_name = [], [], [], {}
    for t, rows in by_terminal.items():
        by_name.setdefault(rr.norm(rows[0].get("TerminalName")).lower(), set()).add(t)
    for d in dirs:
        d = rr.log_dir(d)
        if not d.is_dir():
            raise SystemExit(f"not a staging folder: {d}")
        inputs, label = rr.staged_dir(d), rel(d)
        if label in labels:
            continue
        labels.append(label)
        staged = rr.load(inputs)
        if not any(staged.values()):
            raise SystemExit(f"no staged records in {inputs}. For a regional batch, run scripts/_assemble.py first.")
        meta_p = d / "meta.json"
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
        batch = {"batch": clean(meta.get("scope_slug")) or d.name, "tier_word": clean(meta.get("tier"))}
        card_of = {}

        def card(tid, name="", country=""):
            """The terminal's card; a record with no terminal id goes to a card of its own name, or to the batch's general card."""
            tid, name = clean(tid), re.sub(r"\s*\((?:existing )?GEM row\)$", "", clean(name))
            if re.match(r"^\(?(country|region|batch)[- ](level|wide)", name, re.I):
                name = ""
            if not tid and len(by_name.get(rr.norm(name).lower(), ())) == 1:
                tid = next(iter(by_name[rr.norm(name).lower()]))
            known = tid in by_terminal or tid.startswith("T1")
            pid = tid if tid and known else ("new:" + rr.slug(name).lower() if name else "general")
            if pid in card_of:
                return card_of[pid]
            rows = by_terminal.get(tid, [])
            r0 = rows[0] if rows else {}
            c = {"pid": pid, "terminal_id": tid if known else "", "name": r0.get("TerminalName") or name or "General notes for this batch", "country": r0.get("Country/Area") or clean(country),
                 "area": r0.get("State/Province", ""), "facility_type": r0.get("FacilityType", ""), "floating": r0.get("Floating", ""), "vessel": ", ".join(dict.fromkeys(r["FloatingVesselName"] for r in rows if r.get("FloatingVesselName"))),
                 "wiki": r0.get("Wiki", ""), "owner": r0.get("Owner", ""), "in_export": bool(rows), "dir": label, **batch,
                 "units": [{"unit_id": r.get("UnitID", ""), **{k: r.get(k, "") for k in UNIT_COLUMNS}} for r in rows], "db_refs": db_refs(rows), "lines": [], "items": []}
            card_of[pid] = c
            cards.append(c)
            return c

        ups = staged["updates"]
        for c in rr.changes(ups):
            recs = [ups[i] for i in c["records"]]
            k = card(c["terminal_id"], recs[0].get("terminal_name"), recs[0].get("country"))
            k["lines"].append(change_line(c, recs, k, label, by_unit, header, d))
        for r in staged["status_timeline"]:
            k = card(r.get("terminal_id"), r.get("terminal_name"))
            k["lines"].append(timeline_line(r, k, label, by_unit))
        for r in staged["new_terminals"]:
            k = card("", r.get("TerminalName"), r.get("Country/Area"))
            k.update(new=True, area=clean(r.get("State/Province")), facility_type=clean(r.get("FacilityType")), owner=clean(r.get("Owner")), vessel=clean(r.get("FloatingVesselName")))
            k["lines"].append(new_row_line(r, "new_terminal", k, label, header))
            if k["in_export"]:
                k["lines"][-1].update(in_gem=True, severity="minor")
            elif (dup := duplicate_item(r, k, label, by_terminal, staged["new_terminals"])):
                k["items"].append(dup)
        for r in staged["new_units"]:
            k = card(r.get("terminal_id") or r.get("TerminalID"), r.get("TerminalName") or r.get("terminal_name"), r.get("Country/Area"))
            k["lines"].append(new_row_line(r, "new_unit", k, label, header))
            unit = clean(r.get("UnitName")).lower()
            if unit and any(unit == u["UnitName"].lower() for u in k["units"]):
                k["lines"][-1].update(in_gem=True, severity="minor")
        for r in staged["qa_review"]:
            k = card(r.get("terminal_id"), r.get("terminal_name"), r.get("country"))
            k["items"].append(concern_item(r, k, label, by_unit))
        for r in staged["wiki_updates"]:
            k = card(r.get("terminal_id"), r.get("terminal_name"), r.get("country"))
            k["items"].append(wiki_item(r, k, label))
        for r in staged["entity_additions"]:
            on = r.get("referenced_by_terminals") or []
            on = [on] if isinstance(on, str) else on
            ids = [t for x in on for t in re.findall(r"T\d{6,}", str(x))]
            k = next((card_of[t] for t in ids if t in card_of), None)
            if k is None:
                k = next((c for c in card_of.values() for x in on if c["name"] and c["name"].lower() in str(x).lower()), None) or card("")
            k["items"].append(entity_item(r, k, label))
        for r in staged["monitor_list"]:
            k = card("", r.get("candidate_name"), r.get("country"))
            k["watch"] = True
            k["items"].append(monitor_item(r, k, label))
        fsru_items(d, inputs, card_of, label)
        unconfirmed_items(d, by_unit, card_of, card, label)
        captive_items(inputs, card_of, label)
        add_checked(d, meta, by_terminal, card_of, card, label)
        named = clean(meta.get("country")) or (clean(meta["countries"][0]) if isinstance(meta.get("countries"), list) and len(meta["countries"]) == 1 else "")
        checks = link_checks(d)
        for c in card_of.values():
            for ln in c["lines"]:
                urls = [*(ln.get("proposed_refs") or []), *(u for x in ln.get("cells") or [] for u in x["refs"])]
                ln["link_checks"] = {u: checks[u] for u in urls if u in checks}
            c["country"] = c["country"] or named
            if c["country"] and c["country"] not in countries:
                countries.append(c["country"])
    seen = set()
    for c in cards:                        # a record staged twice word for word is one line, not two with the same key
        for g in ("lines", "items"):
            c[g] = [o for o in c[g] if not (o["key"] in seen or seen.add(o["key"]))]
        c["lines"].sort(key=lambda x: LINE_ORDER.index(x["kind"]))
    if tiles:
        embed_tiles([p for c in cards for ln in c["lines"] if ln.get("location") for p in (ln["location"]["current"], ln["location"]["proposed"]) if p["lat"] is not None])
    cards.sort(key=lambda c: (c["pid"] == "general", not c["lines"] and not c["terminal_id"], c["country"], not c["lines"], c["name"].lower()))
    return {"built": datetime.now(ET).strftime("%Y-%m-%d %H:%M ET"), "scope": ", ".join(sorted(countries)) or ", ".join(labels), "dirs": labels, "countries": sorted(countries),
            "export_date": datetime.fromtimestamp(csv_path.stat().st_mtime, ET).strftime("%Y-%m-%d") if header else "", "columns": header, "terminals": cards}


LINE_ORDER = ("new_terminal", "new_unit", "status", "timeline", "location", "value", "captive", "sources", "checked")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    ap.add_argument("--dirs", nargs="+", required=True, help="staging folders, for example batches/staging/thailand")
    ap.add_argument("--export-csv", default=None, help="fresh LNG export (default scripts/gem_export.csv)")
    ap.add_argument("--no-tiles", action="store_true", help="leave the satellite pictures out")
    ap.add_argument("--out", default=None, help="dataset path (default work/review_data.json)")
    args = ap.parse_args(argv)
    data = build([Path(d) for d in args.dirs], args.export_csv, tiles=not args.no_tiles)
    out = Path(args.out) if args.out else paths.work_dir() / "review_data.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    every = [ln for c in data["terminals"] for ln in c["lines"]]
    lines = [ln for ln in every if ln["kind"] != "checked"]
    print(f"review_data: {out} ({len(data['terminals'])} terminals, {len(lines)} changes, {sum(bool(x.get('in_gem')) for x in lines)} already in GEM, {len(every) - len(lines)} to check, "
          f"{sum(len(c['items']) for c in data['terminals'])} questions and notes)", file=sys.stderr)
    return data


if __name__ == "__main__":
    main()
