#!/usr/bin/env python3
"""
release_gate.py — Mechanical release gate over the fresh all-fields export.

Runs every check a data release must pass that can be decided from the export
alone (QC SOP 3.5), grades each finding HIGH / MED / LOW, drops the ones in
data/qc_allowlist.csv, and reports whether the gate is clear: clear means
zero HIGH findings after the allowlist. It never edits anything; findings
route to an Update batch (fixes that need research) or to the release notes
(known issues the Data Team must be told about).

Checks (name -> what it flags):
  export_fresh       export older than --max-age-hours; row/terminal/country counts; delta vs --previous
  schema             header differs from the canonical 115-column map (missing / unknown columns)
  vocab              a value outside the enum catalog (Status, Substatus, FacilityType, Accuracy,
                     FIDStatus, ShelvedCancelledStatusType, TempFacility); a boolean column with
                     anything other than True/blank; a CapacityUnits value the website cannot convert
                     (HIGH, judged by the export's own CapacityinMtpa). Units beyond mtpa and bcm/y
                     are standard practice: the data team adds them with a conversion rate
  substatus_planned  advancing status whose substatus is planned (effective status is proposed)
  years_range        a year outside [1900, this year + 15] (no upper limit on PlannedStopYear: any year is fine if citeable); a month that is not a month, quarter or half label
  chronology         anchor-year order violations (lifecycle_rules.md invariants) MED;
                     status => required-year gaps and a dormant year on a live status LOW (advisory)
  value_units        Capacity without CapacityUnits; Cost without CostUnits or CostYear
  capacity_mtpa      Capacity present but CapacityinMtpa blank (the website could not convert)
  capacity_plausible per-unit capacity above --max-mtpa (default 40) once converted
  coordinates        unparseable / out-of-range / (0,0) coordinates HIGH; blank on an
                     operating or construction unit MED
  url_columns        a [ref] token that is not an http(s) URL HIGH; an http(s) URL in a value
                     column (not a [ref], not Wiki, not free-text notes) HIGH
  bare_domain_refs   a [ref] URL with no path (a homepage is never a citation) MED
  banned_refs        gem.wiki / globalenergymonitor.org / abarrelfull in any [ref] HIGH
  tbd_entities       "[TO BE DELETED]" in Owner / Parent / Operator / VesselOwner / VesselOperator
  project_fields     a project-level field (name, country, region, wiki, interim tag, opposition)
                     that differs across the unit-rows of one terminal; owners are mixed-level and skipped
  duplicate_terminals two terminals in one country within --dup-km (1 km), or sharing a name stem
                     within --dup-name-km (25 km); MED only for identical coordinates or an identical
                     name with no AssociatedTerminals link, otherwise LOW (numbered siblings, neighbors)
  wiki_url           Wiki column blank or not a gem.wiki URL
  required_blank     TerminalName / Country/Area / Status / FacilityType blank
  validation         (with --validation) open items from validation_report.py: Required HIGH,
                     data-source and interim MED, person LOW

Usage (from scripts/):
    python release_gate.py                                   # -> work/release_gate.json + .md
    python release_gate.py --validation ../work/validation_lng.json --out-dir ../batches/staging/qc-<stamp>_ET
    python release_gate.py --previous ../data/gem_export_20260910_2030_ET.csv --strict   # exit 1 unless clear

Allowlist: data/qc_allowlist.csv with columns check,key,reason,added. `key` is the finding's
key as printed in the JSON (usually "<TerminalID>" or "<TerminalID>|<column>"); a key ending
in "*" matches by prefix. Allowlisted findings are kept in the JSON under "allowlisted".
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import paths
from completeness_sweep import ENUM_CATALOGS
from normalize import effective_status, to_mtpa
from build_review_package import BANNED_CITATION_DOMAINS

MONTHS = {"January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December",
          "Q1", "Q2", "Q3", "Q4", "H1", "H2"}  # the form accepts a quarter or half year too
YEAR_COLS = ["ProposalYear", "ConstructionYear", "OriginalPlannedStartYear", "LatestPlannedStartYear",
             "ActualStartYear", "ActualStartYear2", "ActualStartYear3", "ShelvedYear", "CancelledYear",
             "StopYear", "PlannedStopYear", "CostYear",
             "OriginalPlannedConstructionYear", "LatestPlannedConstructionYear",
             "OriginalPlannedFIDYear", "LatestPlannedFIDYear", "ActualFIDYear"]  # FIDYear left the export 2026-11-24
# planned stop years carry no ceiling: any year is acceptable as long as it can be cited
NO_CEILING_COLS = {"PlannedStopYear"}
MONTH_COLS = ["ProposalMonth", "ConstructionMonth", "ActualStartMonth"]
BOOL_COLS = ["Offshore", "Floating", "CaptiveGasPower", "ImportExportOnly", "Defeated", "CCS", "Opposition",
             "LH2", "NH3", "SyntheticLNG", "RetrofitProposed", "AltFuelPrelimAgreement", "AltFuelCallMarketInterest"]
EXTRA_ENUMS = {"TempFacility": {"interim facility", "permanent replacement"}}
# Known capacity units the website converts (normalize.to_mtpa knows them); anything else is HIGH.
ENTITY_COLS = ["Owner", "Parent", "Operator", "VesselOwner", "VesselOperator"]
FREE_TEXT_COLS = {"ResearcherNotesUnit", "ResearcherNotesProject", "ESJNotes", "PCINotes", "CCSNotes",
                  "AltFuelNotes", "Financing", "Source", "Wiki", "OtherNames", "LocalNames"}
REQUIRED_COLS = ["TerminalName", "Country/Area", "Status", "FacilityType"]
# Project-level fields are duplicated across unit-rows by the export; disagreement is a data defect.
# Owner / Parent / Operator / cost are MIXED-level (phases carry their own owners), so they are not checked here.
PROJECT_COLS = ["TerminalName", "Country/Area", "Region", "SubRegion", "Wiki", "OtherNames",
                "TempFacility", "Opposition", "Defeated"]
# Anchor-year order (earlier, later) pairs from lifecycle_rules.md "Anchor year invariants".
CHRONOLOGY = [("ProposalYear", "ConstructionYear"), ("ConstructionYear", "ActualStartYear"),
              ("ProposalYear", "ActualStartYear"), ("ConstructionYear", "LatestPlannedStartYear"),
              ("ActualStartYear", "StopYear"), ("OriginalPlannedStartYear", "LatestPlannedStartYear"),
              ("ShelvedYear", "CancelledYear")]
STATUS_REQUIRES = {"proposed": "ProposalYear", "construction": "ConstructionYear",
                   "operating": "ActualStartYear", "shelved": "ShelvedYear", "cancelled": "CancelledYear",
                   "retired": "StopYear"}
_URL = re.compile(r"https?://\S+", re.I)
_WORD = re.compile(r"[a-z0-9]+")
_NAME_NOISE = {"lng", "terminal", "fsru", "flng", "project", "import", "export", "regasification",
               "regas", "liquefaction", "plant", "facility", "phase", "expansion", "the", "of", "and",
               "floating", "storage", "unit", "port", "de", "la", "el"}


def _f(x):
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _year(x):
    s = str(x).strip()
    return int(float(s)) if re.fullmatch(r"\d{4}(\.0+)?", s) else None


def _haversine(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (0.5 - math.cos((lat2 - lat1) * p) / 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2)
    return 12742 * math.asin(math.sqrt(a))


def _name_stem(name):
    return " ".join(w for w in _WORD.findall(name.lower()) if w not in _NAME_NOISE and not w.isdigit())


class Gate:
    def __init__(self, rows, header, args):
        self.rows, self.header, self.args = rows, header, args
        self.findings = []
        self.stats = {}
        self.ref_cols = [c for c in header if c.endswith(" [ref]")]
        self.lng = [r for r in rows if r.get("Fuel", "").strip() == "LNG"]
        self.by_terminal = defaultdict(list)
        for r in self.lng:
            self.by_terminal[r["TerminalID"]].append(r)

    def add(self, check, severity, key, detail, **extra):
        f = {"check": check, "severity": severity, "key": key, "detail": detail}
        f.update(extra)
        self.findings.append(f)

    # ----- checks -------------------------------------------------------
    def export_fresh(self):
        p = self.args.export
        age_h = (datetime.now() - datetime.fromtimestamp(p.stat().st_mtime)).total_seconds() / 3600
        self.stats["export"] = {"path": str(p), "age_hours": round(age_h, 1), "rows": len(self.rows),
                                "lng_rows": len(self.lng), "terminals": len(self.by_terminal),
                                "countries": len({r["Country/Area"] for r in self.lng})}
        if age_h > self.args.max_age_hours:
            self.add("export_fresh", "HIGH", "export", f"export is {age_h:.0f} h old (limit {self.args.max_age_hours} h); re-pull before gating")
        if self.args.previous:
            prev = load_rows(self.args.previous)[0]
            pids = {r["TerminalID"] for r in prev if r.get("Fuel", "").strip() == "LNG"}
            puids = {r["UnitID"] for r in prev}
            cur_u = {r["UnitID"] for r in self.rows}
            self.stats["delta_vs_previous"] = {
                "previous": str(self.args.previous), "terminals_added": sorted(set(self.by_terminal) - pids),
                "terminals_removed": sorted(pids - set(self.by_terminal)),
                "units_added": len(cur_u - puids), "units_removed": len(puids - cur_u)}
            if len(puids - cur_u) > 0:
                self.add("export_fresh", "MED", "units_removed", f"{len(puids - cur_u)} unit rows present in the previous export are gone; confirm each was a deliberate deletion", units=sorted(puids - cur_u)[:50])

    def schema(self):
        expected = list(paths.colmap_expected_columns().values())
        missing = [c for c in expected if c not in self.header]
        unknown = [c for c in self.header if c not in expected]
        self.stats["schema"] = {"columns": len(self.header), "expected": len(expected), "missing": missing, "unknown": unknown}
        if missing or unknown:
            self.add("schema", "HIGH", "header", f"header drift: missing {missing} unknown {unknown}; update gem_colmap.LNG_EXPECTED_COLUMNS in gem-db-ops and re-derive the colmap")

    def vocab(self):
        cats = {**{k: v for k, v in ENUM_CATALOGS.items() if k != "CapacityUnits"}, **EXTRA_ENUMS}
        for r in self.lng:
            tid, uid = r["TerminalID"], r["UnitID"]
            for col, allowed in cats.items():
                v = r.get(col, "").strip()
                if v and v not in allowed:
                    self.add("vocab", "HIGH", f"{tid}|{col}", f'{col} = "{v}" is not in the catalog {sorted(allowed)}', terminal=r["TerminalName"], unit=uid)
            for col in BOOL_COLS:
                v = r.get(col, "").strip()
                if v and v != "True":
                    self.add("vocab", "HIGH", f"{tid}|{col}", f'{col} = "{v}" (booleans render as True or blank)', terminal=r["TerminalName"], unit=uid)
            cu, cap = r.get("CapacityUnits", "").strip(), _f(r.get("Capacity"))
            if cu and cu not in ENUM_CATALOGS["CapacityUnits"]:
                # the export's own CapacityinMtpa is ground truth: the database converts units to_mtpa does not know
                # Other units are standard practice (the data team adds each one with its conversion
                # rate), so only a unit that did not convert is a finding.
                convertible = bool(r.get("CapacityinMtpa", "").strip()) or (cap is not None and to_mtpa(cap, cu) is not None)
                if not convertible:
                    self.add("vocab", "HIGH", f"{tid}|CapacityUnits",
                             f'CapacityUnits = "{cu}" cannot be converted; the website shows a blank CapacityinMtpa',
                             terminal=r["TerminalName"], unit=uid, capacity=r.get("Capacity"))

    def substatus_planned(self):
        for r in self.lng:
            s = r.get("Status", "").strip()
            if s and effective_status(s, r.get("Substatus")) != s:
                self.add("substatus_planned", "HIGH", f"{r['TerminalID']}|Status", f'Status {s} with Substatus "{r.get("Substatus")}" reads as proposed in the published data; set the substatus to actual or the status to proposed', terminal=r["TerminalName"], unit=r["UnitID"])

    def years_range(self):
        hi = date.today().year + 15
        for r in self.lng:
            for col in YEAR_COLS:
                v = r.get(col, "").strip()
                if not v:
                    continue
                y = _year(v)
                if col in NO_CEILING_COLS:
                    if y is None or y < 1900:
                        self.add("years_range", "HIGH", f"{r['TerminalID']}|{col}", f'{col} = "{v}" is not a plausible year (1900 or later)', terminal=r["TerminalName"], unit=r["UnitID"])
                    continue
                if y is None or y < 1900 or y > hi:
                    self.add("years_range", "HIGH", f"{r['TerminalID']}|{col}", f'{col} = "{v}" is not a plausible year (1900..{hi})', terminal=r["TerminalName"], unit=r["UnitID"])
            for col in MONTH_COLS:
                v = r.get(col, "").strip()
                if v and v not in MONTHS:
                    self.add("years_range", "HIGH", f"{r['TerminalID']}|{col}", f'{col} = "{v}" is not a month name', terminal=r["TerminalName"], unit=r["UnitID"])

    def chronology(self):
        for r in self.lng:
            tid, uid = r["TerminalID"], r["UnitID"]
            ys = {c: _year(r.get(c, "")) for c in YEAR_COLS}
            for a, b in CHRONOLOGY:
                if ys[a] is not None and ys[b] is not None and ys[a] > ys[b]:
                    self.add("chronology", "MED", f"{tid}|{a}>{b}", f"{a} {ys[a]} is after {b} {ys[b]}", terminal=r["TerminalName"], unit=uid)
            s = effective_status(r.get("Status", "").strip(), r.get("Substatus"))
            need = STATUS_REQUIRES.get(s)
            if need and ys.get(need) is None:
                self.add("chronology", "LOW", f"{tid}|{need}", f"status {s} but {need} is blank (lifecycle_rules.md status => year; historical debt, backfill when researched)", terminal=r["TerminalName"], unit=uid)
            if s in ("proposed", "construction"):
                for c in ("ActualStartYear", "StopYear", "ShelvedYear", "CancelledYear"):
                    if ys.get(c) is not None:
                        self.add("chronology", "LOW", f"{tid}|{c}", f"status {s} but {c} = {ys[c]} is set (a revived project keeps its shelved/cancelled history; confirm the status is current)", terminal=r["TerminalName"], unit=uid)

    def value_units(self):
        for r in self.lng:
            tid, uid = r["TerminalID"], r["UnitID"]
            if _f(r.get("Capacity")) is not None and not r.get("CapacityUnits", "").strip():
                self.add("value_units", "HIGH", f"{tid}|CapacityUnits", f"Capacity {r['Capacity']} has no CapacityUnits; the website cannot convert it and the published mtpa is blank", terminal=r["TerminalName"], unit=uid)
            if _f(r.get("Cost")) is not None:
                if not r.get("CostUnits", "").strip():
                    self.add("value_units", "HIGH", f"{tid}|CostUnits", f"Cost {r['Cost']} has no CostUnits (currency)", terminal=r["TerminalName"], unit=uid)
                if not r.get("CostYear", "").strip():
                    self.add("value_units", "MED", f"{tid}|CostYear", f"Cost {r['Cost']} has no CostYear; the USD/EUR conversion is undated", terminal=r["TerminalName"], unit=uid)

    def capacity_mtpa(self):
        for r in self.lng:
            if _f(r.get("Capacity")) is not None and _f(r.get("CapacityinMtpa")) is None:
                self.add("capacity_mtpa", "HIGH", f"{r['TerminalID']}|CapacityinMtpa", f"Capacity {r['Capacity']} {r.get('CapacityUnits')} but CapacityinMtpa is blank in the export", terminal=r["TerminalName"], unit=r["UnitID"])

    def capacity_plausible(self):
        for r in self.lng:
            m = _f(r.get("CapacityinMtpa"))
            if m is not None and m > self.args.max_mtpa:
                self.add("capacity_plausible", "MED", f"{r['TerminalID']}|Capacity", f"unit capacity {m:g} mtpa exceeds {self.args.max_mtpa} mtpa; check units and whether a project total was entered on one unit", terminal=r["TerminalName"], unit=r["UnitID"])
            m0 = _f(r.get("Capacity"))
            if m0 is not None and m0 <= 0:
                self.add("capacity_plausible", "HIGH", f"{r['TerminalID']}|Capacity", f"Capacity {r['Capacity']} is zero or negative", terminal=r["TerminalName"], unit=r["UnitID"])

    def coordinates(self):
        for r in self.lng:
            tid, uid = r["TerminalID"], r["UnitID"]
            la, lo = r.get("Latitude", "").strip(), r.get("Longitude", "").strip()
            s = effective_status(r.get("Status", "").strip(), r.get("Substatus"))
            if not la and not lo:
                sev = "MED" if s in ("operating", "construction") else "LOW"
                self.add("coordinates", sev, f"{tid}|Latitude", f"no coordinates (status {s})", terminal=r["TerminalName"], unit=uid)
                continue
            fla, flo = _f(la), _f(lo)
            if fla is None or flo is None:
                self.add("coordinates", "HIGH", f"{tid}|Latitude", f'coordinates "{la}", "{lo}" do not parse', terminal=r["TerminalName"], unit=uid)
            elif not (-90 <= fla <= 90 and -180 <= flo <= 180):
                self.add("coordinates", "HIGH", f"{tid}|Latitude", f"coordinates {fla}, {flo} out of range", terminal=r["TerminalName"], unit=uid)
            elif fla == 0 and flo == 0:
                self.add("coordinates", "HIGH", f"{tid}|Latitude", "coordinates are 0, 0", terminal=r["TerminalName"], unit=uid)
            if (fla is not None) and not r.get("Accuracy", "").strip():
                self.add("coordinates", "MED", f"{tid}|Accuracy", "coordinates present but Accuracy blank", terminal=r["TerminalName"], unit=uid)

    def url_columns(self):
        value_cols = [c for c in self.header if not c.endswith(" [ref]") and c not in FREE_TEXT_COLS]
        for r in self.lng:
            tid, uid = r["TerminalID"], r["UnitID"]
            for col in self.ref_cols:
                cell = r.get(col, "").strip()
                if not cell:
                    continue
                residual = _URL.sub("", cell).replace(",", " ").replace(";", " ").strip()
                if residual:
                    self.add("url_columns", "HIGH", f"{tid}|{col}", f'{col} holds text that is not an http(s) URL: "{residual[:80]}" (multi-URL cells are comma-space separated)', terminal=r["TerminalName"], unit=uid)
            for col in value_cols:
                v = r.get(col, "")
                if "http" in v.lower() and _URL.search(v):
                    self.add("url_columns", "HIGH", f"{tid}|{col}", f"value column {col} contains a URL: {v[:100]}", terminal=r["TerminalName"], unit=uid)

    def bare_domain_refs(self):
        for r in self.lng:
            for col in self.ref_cols:
                for u in _URL.findall(r.get(col, "")):
                    u = u.rstrip(",;")
                    parts = urlsplit(u.rstrip("/"))
                    if not parts.path.strip("/") and not parts.query:
                        self.add("bare_domain_refs", "MED", f"{r['TerminalID']}|{col}", f"{col} cites a bare domain: {u}", terminal=r["TerminalName"], unit=r["UnitID"])

    def banned_refs(self):
        for r in self.lng:
            for col in self.ref_cols:
                for u in _URL.findall(r.get(col, "")):
                    u = u.rstrip(",;")
                    host = urlsplit(u).netloc.lower()
                    hit = next((d for d in BANNED_CITATION_DOMAINS if d in host), None)
                    if hit:
                        self.add("banned_refs", "HIGH", f"{r['TerminalID']}|{col}", f"{col} cites {hit}: {u}", terminal=r["TerminalName"], unit=r["UnitID"])

    def tbd_entities(self):
        for r in self.lng:
            for col in ENTITY_COLS:
                if "TO BE DELETED" in r.get(col, "").upper():
                    self.add("tbd_entities", "HIGH", f"{r['TerminalID']}|{col}", f"{col} names a [TO BE DELETED] entity: {r[col][:120]}; fix lane is the entity system, not an LNG field edit", terminal=r["TerminalName"], unit=r["UnitID"])

    def project_fields(self):
        for tid, rs in self.by_terminal.items():
            if len(rs) < 2:
                continue
            for col in PROJECT_COLS:
                vals = {r.get(col, "").strip() for r in rs}
                if len(vals) > 1:
                    self.add("project_fields", "MED", f"{tid}|{col}", f"project-level {col} differs across unit-rows: {sorted(vals)[:4]}", terminal=rs[0]["TerminalName"])

    def duplicate_terminals(self):
        info = []
        for tid, rs in self.by_terminal.items():
            r = rs[0]
            la, lo = _f(r.get("Latitude")), _f(r.get("Longitude"))
            assoc = " ".join(x.get("AssociatedTerminals", "") for x in rs)
            info.append((tid, r["TerminalName"], r["Country/Area"], _name_stem(r["TerminalName"]), la, lo, assoc))
        by_country = defaultdict(list)
        for t in info:
            by_country[t[2]].append(t)
        seen = set()
        for country, ts in by_country.items():
            for i in range(len(ts)):
                for j in range(i + 1, len(ts)):
                    a, b = ts[i], ts[j]
                    km = _haversine(a[4], a[5], b[4], b[5]) if None not in (a[4], a[5], b[4], b[5]) else None
                    same_stem = a[3] and a[3] == b[3]
                    near = km is not None and km <= self.args.dup_km
                    stem_near = same_stem and (km is None or km <= self.args.dup_name_km)
                    if not (near or stem_near):
                        continue
                    linked = (b[1] in a[6]) or (a[1] in b[6]) or (b[0] in a[6]) or (a[0] in b[6])
                    key = f"{a[0]}|{b[0]}"
                    if key in seen:
                        continue
                    seen.add(key)
                    why = f"{km:.1f} km apart" if km is not None else "no coordinates on one side"
                    if same_stem:
                        why += f', same name stem "{a[3]}"'
                    same_name = _WORD.findall(a[1].lower()) == _WORD.findall(b[1].lower())
                    identical_coords = km is not None and km < 0.05
                    # Numbered siblings and neighbors at one site are expected; identical coordinates or an identical name are not.
                    sev = "LOW" if linked or not (identical_coords or same_name) else "MED"
                    self.add("duplicate_terminals", sev, key,
                             f"{a[1]} and {b[1]} ({country}): {why}" + ("; already cross-linked in AssociatedTerminals" if linked else "; no AssociatedTerminals link"),
                             terminal=a[1], other=b[1], km=None if km is None else round(km, 2), cross_linked=linked)

    def wiki_url(self):
        for tid, rs in self.by_terminal.items():
            w = rs[0].get("Wiki", "").strip()
            if not w:
                self.add("wiki_url", "MED", f"{tid}|Wiki", "Wiki is blank; the public page has no link target", terminal=rs[0]["TerminalName"])
            elif "gem.wiki" not in w:
                self.add("wiki_url", "MED", f"{tid}|Wiki", f"Wiki is not a gem.wiki URL: {w[:100]}", terminal=rs[0]["TerminalName"])

    def required_blank(self):
        for r in self.lng:
            for col in REQUIRED_COLS:
                # a unit with coordinates does not need a country (it is derived from the location)
                if col == "Country/Area" and _f(r.get("Latitude")) is not None and _f(r.get("Longitude")) is not None:
                    continue
                if not r.get(col, "").strip():
                    self.add("required_blank", "HIGH", f"{r['TerminalID']}|{col}", f"{col} is blank", terminal=r.get("TerminalName", ""), unit=r["UnitID"])

    def validation(self):
        if not self.args.validation:
            return
        d = json.loads(Path(self.args.validation).read_text())
        self.stats["validation"] = d.get("summary", {}).get("by_kind", {})
        for i in d["items"]:
            if i["kind"] == "cleared":
                continue
            sev = "LOW" if i["kind"] == "person" else ("HIGH" if i["section"] == "Required" else "MED")
            self.add("validation", sev, f"{i['terminal_id']}|{i['item']}", f"website validation: {i['item']}: {i['task']}", terminal=i["terminal"], unit=i.get("unit_id", ""))

    CHECKS = ["export_fresh", "schema", "vocab", "substatus_planned", "years_range", "chronology", "value_units",
              "capacity_mtpa", "capacity_plausible", "coordinates", "url_columns", "bare_domain_refs", "banned_refs",
              "tbd_entities", "project_fields", "duplicate_terminals", "wiki_url", "required_blank", "validation"]

    def run(self):
        for name in self.CHECKS:
            getattr(self, name)()
        return self.findings


def load_rows(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rd = csv.DictReader(fh)
        return list(rd), list(rd.fieldnames)


def dedupe(findings):
    """One finding per (check, key): a project-level defect repeats on every unit-row of a terminal."""
    out, seen = [], {}
    for f in findings:
        k = (f["check"], f["key"])
        if k in seen:
            seen[k]["unit_rows"] += 1
            continue
        f = {**f, "unit_rows": 1}
        seen[k] = f
        out.append(f)
    return out


def load_allowlist(path: Path):
    if not path.is_file():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r.get("check")]


def apply_allowlist(findings, allow):
    kept, allowed = [], []
    for f in findings:
        hit = next((a for a in allow if a["check"] == f["check"] and
                    (a["key"] == f["key"] or (a["key"].endswith("*") and f["key"].startswith(a["key"][:-1])))), None)
        if hit:
            allowed.append({**f, "allowlist_reason": hit.get("reason", ""), "allowlist_added": hit.get("added", "")})
        else:
            kept.append(f)
    return kept, allowed


def write_md(path: Path, result: dict):
    s = result["summary"]
    L = [f"# Release gate, LNG terminals, {s['generated']}", "",
         f"Gate: **{'CLEAR' if s['clear'] else 'NOT CLEAR'}** ({s['by_severity'].get('HIGH', 0)} HIGH, {s['by_severity'].get('MED', 0)} MED, {s['by_severity'].get('LOW', 0)} LOW open; {s['allowlisted']} allowlisted).", ""]
    e = s["stats"].get("export", {})
    L.append(f"Export: {e.get('rows')} rows, {e.get('lng_rows')} LNG-scope rows, {e.get('terminals')} terminals, {e.get('countries')} countries, {e.get('age_hours')} h old.")
    L += ["", "| Check | HIGH | MED | LOW |", "|---|---|---|---|"]
    for chk, c in s["by_check"].items():
        L.append(f"| {chk} | {c.get('HIGH', 0)} | {c.get('MED', 0)} | {c.get('LOW', 0)} |")
    L.append("")
    for sev in ("HIGH", "MED"):
        sel = [f for f in result["findings"] if f["severity"] == sev]
        if not sel:
            continue
        L += [f"## {sev} ({len(sel)})", "", "| Check | Key | Terminal | Detail |", "|---|---|---|---|"]
        for f in sel:
            L.append(f"| {f['check']} | {f['key']} | {f.get('terminal', '')} | {f['detail'].replace('|', '/')} |")
        L.append("")
    low = [f for f in result["findings"] if f["severity"] == "LOW"]
    if low:
        L += [f"## LOW ({len(low)})", "", "Advisory only; counts per check:", ""]
        for chk, n in Counter(f["check"] for f in low).most_common():
            L.append(f"- {chk}: {n}")
        L.append("")
    path.write_text("\n".join(L))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--export", type=Path, default=paths.gem_export_csv())
    ap.add_argument("--previous", type=Path, help="an earlier export snapshot to diff terminal/unit counts against")
    ap.add_argument("--validation", type=Path, help="work/validation_lng.json from validation_report.py to fold in")
    ap.add_argument("--allowlist", type=Path, default=paths.repo_root() / "data" / "qc_allowlist.csv")
    ap.add_argument("--max-age-hours", type=float, default=24)
    ap.add_argument("--max-mtpa", type=float, default=40)
    ap.add_argument("--dup-km", type=float, default=1.0)
    ap.add_argument("--dup-name-km", type=float, default=25.0)
    ap.add_argument("--out-dir", type=Path, help="also copy release_gate.json into this QC staging dir")
    ap.add_argument("--strict", action="store_true", help="exit 1 unless the gate is clear")
    args = ap.parse_args(argv)

    if not args.export.is_file():
        sys.exit(f"error: export not found at {args.export}; pull it first")
    rows, header = load_rows(args.export)
    gate = Gate(rows, header, args)
    findings = gate.run()
    findings = dedupe(findings)
    findings, allowed = apply_allowlist(findings, load_allowlist(args.allowlist))
    order = {"HIGH": 0, "MED": 1, "LOW": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["check"], f["key"]))
    by_check = defaultdict(Counter)
    for f in findings:
        by_check[f["check"]][f["severity"]] += 1
    summary = {
        "generated": date.today().isoformat(),
        "clear": not any(f["severity"] == "HIGH" for f in findings),
        "by_severity": dict(Counter(f["severity"] for f in findings)),
        "by_check": {k: dict(v) for k, v in by_check.items()},
        "allowlisted": len(allowed),
        "stats": gate.stats,
    }
    result = {"summary": summary, "findings": findings, "allowlisted": allowed}
    work = paths.work_dir()
    out = work / "release_gate.json"
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    write_md(work / "release_gate.md", result)
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(out, args.out_dir / "release_gate.json")
    print(json.dumps({k: v for k, v in summary.items() if k != "stats"}, indent=1))
    print(f"gate {'CLEAR' if summary['clear'] else 'NOT CLEAR'}; wrote {out} and {work / 'release_gate.md'}")
    if args.strict and not summary["clear"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
