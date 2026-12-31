"""
Staged batch records as reviewable changes: the one place that decides which staged records make up one change, and what that change's stable id is.

Two things read it, so they always agree:

  review_app/review_data.py                    the review page's cards (one line per change)
  scripts/build_review_package.py --decisions  keeps the staged records whose change was accepted

No network, no database, no Google, and no import of the shared review app.

How staged updates become changes:
  - a value and its citation are one change. `Owner` and `Owner [ref]` go together, and the columns that share a citation column (`ActualStartYear` and `StartDate [ref]`) are paired by the record's own `ref_field` or by REF_MAP
  - cells that only make sense together are one change (COMPOSITES: latitude with longitude and accuracy, capacity with its units, a year with its month)
  - the same change staged on several unit rows of one terminal is one change that covers all of them, because terminal-level fields are repeated on every unit row
  - `record_id` is the terminal, the column and a short hash of what is proposed. A rebuilt batch that proposes the same thing keeps its id and its decision. A different proposal gets a new id, so an old call is never carried onto it
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

LOG_NAME = "review_log.jsonl"
DECISIONS_NAME = "review_decisions.json"

# staged file -> the key build() uses for it
STAGED = {
    "updates": "staged_updates.json",
    "status_timeline": "staged_status_timeline.json",
    "new_terminals": "staged_new_terminals.json",
    "new_units": "staged_new_units.json",
    "entity_additions": "staged_entity_additions.json",
    "qa_review": "staged_qa_review.json",
    "discovery_qa": "staged_qa_review_discovery.json",
    "discovery_entity": "staged_entity_additions_discovery.json",
    "wiki_updates": "staged_wiki_updates.json",
    "monitor_list": "staged_monitor_list.json",
}

# value column -> citation column, where it is not "<column> [ref]"
REF_MAP = {
    "ProposalYear": "ProposalDate [ref]", "ProposalMonth": "ProposalDate [ref]",
    "ConstructionYear": "ConstructionDate [ref]", "ConstructionMonth": "ConstructionDate [ref]",
    "OriginalPlannedStartYear": "StartDate [ref]", "LatestPlannedStartYear": "StartDate [ref]",
    "ActualStartYear": "StartDate [ref]", "ActualStartMonth": "StartDate [ref]",
    "ActualStartYear2": "StartDate [ref]", "ActualStartYear3": "StartDate [ref]",
    "Substatus": "Status [ref]", "Parent": "Owner [ref]",
    "CapacityUnits": "Capacity [ref]", "CostUnits": "Cost [ref]", "CostYear": "Cost [ref]",
    "Latitude": "Location [ref]", "Longitude": "Location [ref]", "Accuracy": "Location [ref]",
    "State/Province": "Location [ref]", "Prefecture/District": "Location [ref]",
}

# cells decided together; the first one staged names the change
COMPOSITES = (
    ("Latitude", "Longitude", "Accuracy"),
    ("Capacity", "CapacityUnits"),
    ("Cost", "CostUnits", "CostYear"),
    ("Status", "Substatus"),
    ("ProposalYear", "ProposalMonth"),
    ("ConstructionYear", "ConstructionMonth"),
    ("ActualStartYear", "ActualStartMonth"),
)
_COMPOSITE_OF = {c: g for g in COMPOSITES for c in g}


def norm(v):
    return "" if v is None else str(v).strip()


def same(a, b):
    """Equal as text, or as numbers ("8" and "8.0"): the rule scripts/apply_check.py uses."""
    a, b = norm(a), norm(b)
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except ValueError:
        return False


def split_urls(cell):
    """The links of a [ref] cell or list. GEM joins them with a comma and a space; a comma inside a link stays."""
    if isinstance(cell, (list, tuple)):
        raw = [norm(u) for u in cell]
    else:
        raw = re.split(r"[,;\s]+(?=https?://)|\s+", norm(cell))
    out = []
    for u in raw:
        u = u.strip().rstrip(",;")
        if u and u not in out:
            out.append(u)
    return out


def is_ref(column):
    return norm(column).endswith("[ref]")


def ref_col_of(rec):
    """The citation column a staged value record writes to, by the workbook builder's own rule, then REF_MAP."""
    field = norm(rec.get("field_name"))
    if is_ref(field):
        return field
    rf = norm(rec.get("ref_field"))
    return rf if is_ref(rf) else REF_MAP.get(field, f"{field} [ref]")


def staged_dir(scope_dir):
    """Where a batch's assembled files are: `<scope>/_build/` for a regional batch, the folder itself otherwise. The decisions always live in the scope folder, because _build is not committed."""
    d = Path(scope_dir)
    b = d / "_build"
    return b if b.is_dir() and any(b.glob("staged_*.json")) else d


def log_dir(inputs_dir):
    """The scope folder for a folder of staged files: where review_log.jsonl is."""
    d = Path(inputs_dir).resolve()
    return d.parent if d.name == "_build" else d


def load(inputs_dir):
    """{name: [records]} of one folder of staged files; a missing file is an empty list."""
    out = {}
    for name, fn in STAGED.items():
        p = Path(inputs_dir) / fn
        got = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        if not isinstance(got, list):
            raise ValueError(f"{p} should hold a list")
        out[name] = [r for r in got if isinstance(r, dict)]
    for name, disc in (("qa_review", "discovery_qa"), ("entity_additions", "discovery_entity")):
        out[name] = out[name] + [r for r in out.pop(disc) if r not in out[name]]
    return out


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:10]


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", norm(s)).strip("-") or "none"


def _unit_changes(records):
    """The changes staged on one unit row: [{columns, values, refs, ref_col, records}]. `records` are positions in the staged list."""
    values, refs = {}, {}                  # the workbook keeps the last record for a column, so this does too
    dupes = {}
    for i, r in records:
        f = norm(r.get("field_name"))
        if not f:
            continue
        box = refs if is_ref(f) else values
        if f in box:
            dupes.setdefault(f, []).append(box[f][0])
        box[f] = (i, r)
    groups, seen = [], set()
    for f in values:
        if f in seen:
            continue
        cols = [c for c in _COMPOSITE_OF.get(f, (f,)) if c in values]
        # a composite holds together only while its cells are cited in one column
        cols = [c for c in cols if ref_col_of(values[c][1]) == ref_col_of(values[f][1])]
        seen.update(cols)
        groups.append(cols)
    out, used = [], set()
    for cols in groups:
        rc = ref_col_of(values[cols[0]][1])
        members = [values[c][0] for c in cols] + [i for c in cols for i in dupes.get(c, [])]
        proposed = None
        writers = [values[c] for c in cols if values[c][1].get("ref_urls") and not values[c][1].get("delete")]
        if rc in refs:
            writers.append(refs[rc])
            used.add(rc)
            members += [refs[rc][0]] + dupes.get(rc, [])
        if writers:                        # the last one staged is what the workbook writes
            _, w = max(writers, key=lambda x: x[0])
            proposed = ref_cell(w)
        out.append({"columns": cols, "values": {c: _value(values[c][1]) for c in cols}, "ref_col": rc,
                    "refs": proposed, "delete": any(values[c][1].get("delete") for c in cols), "records": sorted(set(members))})
    for rc, (i, r) in refs.items():
        if rc not in used:
            out.append({"columns": [], "values": {}, "ref_col": rc, "refs": ref_cell(r), "delete": bool(r.get("delete")),
                        "records": sorted({i, *dupes.get(rc, [])})})
    return out


def _value(rec):
    return "" if rec.get("delete") else norm(rec.get("new_value"))


def ref_cell(rec):
    """The whole citation cell a record would leave."""
    if rec.get("delete"):
        return []
    if is_ref(rec.get("field_name")) and norm(rec.get("new_value")):
        return split_urls(rec["new_value"])
    return split_urls(rec.get("ref_urls") or [])


def changes(updates):
    """Every change in a staged_updates list, in staged order: [{record_id, terminal_id, units, column, columns, values, ref_col, refs, delete, records}]."""
    by_unit, order = {}, []
    for i, r in enumerate(updates):
        k = (norm(r.get("terminal_id")), norm(r.get("unit_id")))
        if k not in by_unit:
            by_unit[k] = []
            order.append(k)
        by_unit[k].append((i, r))
    merged, out = {}, []
    for tid, uid in order:
        for c in _unit_changes(by_unit[(tid, uid)]):
            olds = {x: norm(next((updates[i].get("old_value") for i in reversed(c["records"]) if norm(updates[i].get("field_name")) == x), "")) for x in c["columns"]}
            conf = [norm(updates[i].get("confidence")) for i in c["records"]]
            k = json.dumps([tid, c["columns"], c["values"], olds, c["ref_col"], c["refs"], c["delete"], sorted(set(conf))], ensure_ascii=False)
            if k in merged:
                merged[k]["units"].append(uid)
                merged[k]["records"] += c["records"]
                continue
            c.update(terminal_id=tid, units=[uid], old=olds)
            merged[k] = c
            out.append(c)
    for c in out:
        c["column"] = c["columns"][0] if c["columns"] else c["ref_col"]
        c["records"] = sorted(set(c["records"]))
        c["record_id"] = f"{c['terminal_id'] or 'none'}/{slug(c['column'])}/" + digest(sorted(c["units"]), c["values"], c["refs"], c["delete"])
    return out


def timeline_id(r):
    return f"{norm(r.get('terminal_id')) or 'none'}/timeline/" + digest(*(norm(r.get(k)) for k in ("unit_id", "operation", "status", "sub_status", "year", "part_of_year", "source_url")))


def _row_id(kind, r):
    data = {k: v for k, v in r.items() if v not in (None, "", [], {}) and k not in ("researcher_initials", "Researcher", "LastUpdated")}
    return f"{norm(r.get('terminal_id') or r.get('TerminalID')) or slug(r.get('TerminalName'))}/{kind}/" + digest(data)


def new_terminal_id(r):
    return _row_id("new-terminal", r)


def new_unit_id(r):
    return _row_id("new-unit", r)


def entity_id(r):
    return f"entity/{slug(r.get('entity_name'))}/" + digest(norm(r.get("entity_name")), norm(r.get("entity_type")))


def qa_id(r):
    return f"{norm(r.get('terminal_id')) or 'none'}/concern/" + digest(norm(r.get("unit_id")), norm(r.get("category")), norm(r.get("issue")))


def wiki_id(r):
    return f"{norm(r.get('terminal_id')) or 'none'}/wiki/" + digest(norm(r.get("topic")), norm(r.get("wiki_text")))


def monitor_id(r):
    return f"watch/{slug(r.get('candidate_name'))}/" + digest(norm(r.get("country")), norm(r.get("candidate_name")))


# ---------------------------------------------------------------- decisions

class DecisionError(RuntimeError):
    pass


def read_decisions(scope_dir):
    """The latest record per change or item from <scope>/review_log.jsonl: {record_id: record}; None when there is no log. The log is append-only, so the last record for a key is the one that stands."""
    p = Path(scope_dir) / LOG_NAME
    if not p.exists():
        return None
    latest = {}
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as e:
            raise DecisionError(f"{p} line {n} is not valid JSON: {e}") from e
        if r.get("record_id"):
            latest[(str(r.get("dir") or ""), r["record_id"])] = r
    return {rid: r for (_, rid), r in latest.items()}


def _state(rec, group):
    if not rec or rec.get("undecided"):
        return "undecided"
    return (rec.get("decision") if group == "lines" else rec.get("call")) or "undecided"


def keep_accepted(staged, decisions):
    """(kept, report): the staged records whose change was accepted.

    `staged` is {name: [records]} (any subset of STAGED's names). `report` lists what was left out: [{what, state, name, column, note}].
    A citation record shared by two changes stays when either was accepted. Questions and watch items are not edits, so they always stay. A wiki note stays when its call is "use", and an entity when its call is "create"."""
    kept, report = dict(staged), []

    def out(what, state, rec, r, column=""):
        report.append({"what": what, "state": state, "name": norm(r.get("terminal_name") or r.get("TerminalName") or r.get("entity_name")),
                       "column": column, "note": norm((rec or {}).get("note")), "suggested": norm((rec or {}).get("suggested_value"))})

    if "updates" in staged:
        ups, keep = staged["updates"], set()
        for c in changes(ups):
            rec = decisions.get(c["record_id"])
            if _state(rec, "lines") == "accept":
                keep.update(c["records"])
            else:
                out("change", _state(rec, "lines"), rec, ups[c["records"][0]], c["column"])
        kept["updates"] = [r for i, r in enumerate(ups) if i in keep]
    for name, rid, group, want in (("status_timeline", timeline_id, "lines", "accept"), ("new_terminals", new_terminal_id, "lines", "accept"),
                                   ("new_units", new_unit_id, "lines", "accept"), ("entity_additions", entity_id, "items", "create"),
                                   ("wiki_updates", wiki_id, "items", "use")):
        if name not in staged:
            continue
        kept[name] = []
        for r in staged[name]:
            rec = decisions.get(rid(r))
            st = _state(rec, group)
            if st == want:
                kept[name].append(r)
            else:
                out(name.replace("_", " "), st, rec, r)
    return kept, report


def answered(staged, decisions):
    """The calls and notes on questions and watch items, in the same shape as keep_accepted's report. They are no edits, so the workbook only lists them."""
    out = []
    for name, rid, what, title in (("qa_review", qa_id, "question", "issue"), ("monitor_list", monitor_id, "watch item", "current_state")):
        for r in staged.get(name) or []:
            rec = decisions.get(rid(r))
            st = _state(rec, "items")
            if st != "undecided" or norm((rec or {}).get("note")):
                out.append({"what": what, "state": st, "name": norm(r.get("terminal_name") or r.get("candidate_name")), "column": norm(r.get("gem_field")),
                            "note": norm(rec.get("note")), "suggested": "", "about": norm(r.get(title))})
    return out


def report_text(report, limit=40):
    """The left-out list as plain lines, undecided last."""
    counts = {}
    for r in report:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    lines = ["left out of the workbook: " + (", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "nothing")]
    shown = [r for r in report if r["state"] != "undecided"]
    for r in shown[:limit]:
        extra = f" (suggested: {r['suggested']})" if r["suggested"] else ""
        lines.append(f"  {r['state']}: {r['name']} {r['column'] or r['what']}{extra}" + (f". Note: {r['note']}" if r["note"] else ""))
    if len(shown) > limit:
        lines.append(f"  and {len(shown) - limit} more")
    return "\n".join(lines)
