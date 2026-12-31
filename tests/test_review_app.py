"""The review app over a made-up batch: page data, a call through import_log.py to a stand-in store, and the workbook built from the accepted edits. Nothing here touches Google or the GEM database."""
import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SHARED = Path(os.environ.get("GEM_REVIEW_APP") or ROOT.parent / "gem-review-app")
if not (SHARED / "review_core" / "store.py").is_file():
    pytest.skip("the shared gem-review-app checkout is not next to this repo", allow_module_level=True)
sys.path.insert(0, str(ROOT / "review_app"))

import import_log  # noqa: E402
import ledger  # noqa: E402
import review_data  # noqa: E402
import review_records as rr  # noqa: E402

A, B, NEW = "https://a.example/x", "https://b.example/y", "https://c.example/z"
WHO = "researcher@globalenergymonitor.org"
COLS = ["TerminalID", "TerminalName", "UnitID", "UnitName", "Country", "State/Province", "FacilityType", "Status", "Status [ref]", "Capacity", "Capacity [ref]",
        "CapacityUnits", "Owner", "Owner [ref]", "Latitude", "Longitude", "Wiki", "OtherNames", "ProposalYear"]


def update(field, old, new, **more):
    return {"terminal_id": "T1", "unit_id": "G1", "terminal_name": "Testport LNG Terminal", "unit_name": "T1", "country": "Atlantis", "field_name": field,
            "old_value": old, "new_value": new, "confidence": "green", "ref_field": field + " [ref]", "ref_urls": [NEW], "source_notes": "A press release says so.", **more}


@pytest.fixture
def batch(tmp_path):
    d = tmp_path / "batches" / "staging" / "atlantis"
    d.mkdir(parents=True)
    row = dict.fromkeys(COLS, "")
    row.update({"TerminalID": "T1", "TerminalName": "Testport LNG Terminal", "UnitID": "G1", "UnitName": "T1", "Country": "Atlantis", "FacilityType": "Import",
                "Status": "Proposed", "Capacity": "2", "Capacity [ref]": f"{A}, {B}", "CapacityUnits": "mtpa", "Owner": "Acme"})
    export = tmp_path / "export.csv"
    with export.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerow(row)
    put = {"meta.json": {"scope_slug": "atlantis", "workflow": "update", "tier": "standard", "countries": ["Atlantis"], "status": "built"},
           "staged_updates.json": [update("Capacity", "2", "3"), update("Owner", "Acme", "Apex")],
           "staged_new_units.json": [{"TerminalID": "T1", "TerminalName": "Testport LNG Terminal", "Country": "Atlantis", "UnitName": "T1", "Capacity": "2"},
                                     {"TerminalID": "T1", "TerminalName": "Testport LNG Terminal", "Country": "Atlantis", "UnitName": "T2", "Capacity": "1"}],
           "staged_qa_review.json": [{"terminal_id": "T1", "terminal_name": "Testport LNG Terminal", "country": "Atlantis", "issue": "Is the pier built?"}]}
    for name, data in put.items():
        (d / name).write_text(json.dumps(data), encoding="utf-8")
    (d / "url_verifier_log.jsonl").write_text("\n".join(json.dumps(r) for r in (
        {"ts": "2026-01-02T00:00:00", "url": NEW, "expected": ["3 mtpa"], "ok": True, "reason": "ok"},
        {"ts": "2026-01-03T00:00:00", "url": NEW, "expected": ["9 mtpa"], "ok": False, "reason": "not found"})), encoding="utf-8")
    return d, export


def lines(ds):
    return {(ln["column"] or ln["kind"], ln.get("unit_text")): ln for c in ds["terminals"] for ln in c["lines"]}


def test_page_data_shows_current_values_checks_and_dropped_links(batch):
    d, export = batch
    ls = lines(review_data.build([d], export, tiles=False))
    cap = next(v for k, v in ls.items() if k[0] == "Capacity")
    assert (cap["current"], cap["proposed"]) == ({"Capacity": "2"}, "3")
    assert cap["link_checks"][NEW]["ok"] and cap["link_checks"][NEW]["words"] == ["3 mtpa"]   # a pass is kept over a later failed try
    assert set(cap["remove_refs"]) == {A, B} and any("remove 2 links" in w for w in cap["warnings"])
    owner = next(v for k, v in ls.items() if k[0] == "Owner")
    assert not any("remove" in w for w in owner.get("warnings") or [])


def test_a_new_unit_gem_already_has_is_not_counted(batch):
    d, export = batch
    ds = review_data.build([d], export, tiles=False)
    got = sorted(bool(ln.get("in_gem")) for c in ds["terminals"] for ln in c["lines"] if ln["kind"] == "new_unit")
    assert got == [False, True]


def test_a_new_row_shows_its_researcher_notes_as_notes_and_not_as_a_field():
    r = {"TerminalName": "Harbor FSRU", "Status": "proposed", "ResearcherNotesProject": "A new floating terminal."}
    ln = review_data.new_row_line(r, "new_terminal", {"pid": "new:harbor"}, "a", ["TerminalName", "Status", "ResearcherNotesProject"])
    assert ln["notes"] == "A new floating terminal." and [c["column"] for c in ln["cells"]] == ["TerminalName", "Status"]


class Sheet:
    """The store's `log` tab, as much of it as the ledger uses."""

    def __init__(self):
        self.rows = [list(ledger.COLS)]

    def __call__(self, profile, *a, parse=True):
        if a[:2] == ("drive", "about"):
            return {"user": {"emailAddress": WHO}}
        rng = json.loads(a[a.index("--params") + 1])["range"]
        if a[3] == "append":
            new, first = json.loads(a[a.index("--json") + 1])["values"], len(self.rows) + 1
            assert all(len(r) == len(ledger.COLS) for r in new)
            self.rows += new
            return {"updates": {"updatedRange": f"log!A{first}:S{first + len(new) - 1}"}}
        if rng == "log!1:1":
            return {"values": [self.rows[0]]}
        m = re.match(r"log!([A-Z])(\d+):[A-Z](\d*)$", rng)
        last = int(m[3]) if m[3] else len(self.rows)
        return {"values": [[r[ord(m[1]) - 65]] for r in self.rows[int(m[2]) - 1:last]]}


def record(ln, n, **more):
    return {"id": f"00000000-0000-4000-8000-{n:012d}", "ts": f"2026-01-05T10:00:{n:02d}-05:00", "reviewer": "R", "key": ln["key"], "record_id": ln["record_id"],
            "dir": ln["dir"], "pid": ln["pid"], "kind": ln["kind"], "column": ln.get("column") or "", **more}


def bring_in(tmp_path, d, export, recs, sheet):
    f = tmp_path / "download.json"
    f.write_text(json.dumps({"records": recs}), encoding="utf-8")
    ds, dirs = import_log.dataset([d], export, root=d.parent)
    pl = import_log.plan(import_log.read_docs(str(f)), ds, dirs, emails={"R": WHO})
    if pl["new"]:
        import_log.write(pl, ds, dirs, cfg={"store_sheet_id": "s"}, gws=sheet)
    return pl


def build(d, export, out, *flags):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "build_review_package.py"), "--mode", "update", "--inputs-dir", str(d), "--gem-csv", str(export),
                           "--output", str(out), "--allow-warnings", *flags], capture_output=True, text=True, cwd=ROOT / "scripts")


def test_calls_reach_the_store_once_and_the_workbook_keeps_only_accepted_edits(batch, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    d, export = batch
    r = build(d, export, tmp_path / "none.xlsx", "--decisions")
    assert r.returncode and "Bring the calls in first" in r.stderr and not (tmp_path / "none.xlsx").exists()
    ds = review_data.build([d], export, tiles=False)
    by = {k[0]: v for k, v in lines(ds).items()}
    item = next(i for c in ds["terminals"] for i in c["items"])
    recs = [record(by["Capacity"], 1, decision="accept"), record(by["Owner"], 2, decision="reject", note="Apex sold it."),
            record(item, 3, call="dismissed", note="Yes, in 2025.")]
    sheet = Sheet()
    assert len(bring_in(tmp_path, d, export, recs, sheet)["new"]) == 3
    assert not bring_in(tmp_path, d, export, recs, sheet)["new"] and len(sheet.rows) == 4
    assert WHO not in (d / rr.LOG_NAME).read_text(encoding="utf-8")      # the committed log carries initials only
    r = build(d, export, tmp_path / "out.xlsx", "--decisions")
    assert r.returncode == 0, r.stdout + r.stderr
    wb = openpyxl.load_workbook(tmp_path / "out.xlsx")
    rows = list(wb["updates_summary"].iter_rows(values_only=True))
    assert [x[rows[0].index("field_name")] for x in rows[1:] if any(x)] == ["Capacity"]
    calls = [x[:6] for x in list(wb["review_calls"].iter_rows(values_only=True))[1:]]
    assert ("reject", "Owner", "Apex sold it.") in [(c[0], c[3], c[5]) for c in calls] and any(c[0] == "dismissed" for c in calls)
    assert "they are ignored" in build(d, export, tmp_path / "all.xlsx").stdout


def test_db_refs_name_the_column_and_units_of_every_link():
    rows = [{"UnitID": "G1", "Status [ref]": "https://a.example/1"}, {"UnitID": "G2", "Status [ref]": "https://a.example/1", "Owner": "x"}]
    assert review_data.db_refs(rows) == {"https://a.example/1": {"Status [ref]": ["G1", "G2"]}}


def test_terminals_in_development_with_no_suggestion_are_listed_to_check(tmp_path):
    d = tmp_path / "atlantis"
    d.mkdir()
    cols = ["TerminalID", "TerminalName", "UnitID", "UnitName", "Country/Area", "Status", "Substatus", "LastUpdated", "Capacity"]
    rows = [["T1", "Changed", "G1", "", "Atlantis", "proposed", "", "2025-01-01", "2"], ["T2", "Quiet", "G2", "", "Atlantis", "construction", "actual", "2025-01-01", "2"],
            ["T2", "Quiet", "G3", "", "Atlantis", "operating", "actual", "2025-01-01", "2"], ["T3", "Running", "G4", "", "Atlantis", "operating", "actual", "2025-01-01", "2"],
            ["T4", "Missed", "G5", "", "Atlantis", "shelved", "inferred 2 y", "2025-01-01", "2"], ["T5", "Done", "G6", "", "Atlantis", "operating", "planned", "2026-02-02", "2"],
            ["T6", "Elsewhere", "G7", "", "Lemuria", "proposed", "", "2025-01-01", "2"]]
    export = tmp_path / "export.csv"
    with export.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([cols, *rows])
    put = {"meta.json": {"countries": ["Atlantis"], "started": "2026-01-01"}, "staged_updates.json": [update("Capacity", "2", "3")],
           "a.coverage.json": {"fields": [{"terminal_id": t, "field": "Capacity", "verdict": "confirmed"} for t in ("T1", "T2", "T3", "T5")]}}
    for name, data in put.items():
        (d / name).write_text(json.dumps(data), encoding="utf-8")
    got = {c["terminal_id"]: ln for c in review_data.build([d], export, tiles=False)["terminals"] for ln in c["lines"] if ln["kind"] == "checked"}
    assert set(got) == {"T2", "T4", "T5"}
    assert got["T2"]["check_units"] == ["G2"] and got["T2"]["looked_at"] and got["T2"]["research"] == {"confirmed": 1, "unresolved": 0} and not got["T2"]["checked_in_db"]
    assert not got["T4"]["looked_at"] and got["T5"]["checked_in_db"] == "2026-01-01"
    (d / "a.coverage.json").unlink()       # a batch with no coverage files cannot say what was looked at, so it adds no cards
    assert not [ln for c in review_data.build([d], export, tiles=False)["terminals"] for ln in c["lines"] if ln["kind"] == "checked"]


def test_an_exhaustive_batch_lists_every_quiet_terminal_and_the_values_it_could_not_confirm(tmp_path):
    d = tmp_path / "atlantis"
    d.mkdir()
    cols = ["TerminalID", "TerminalName", "UnitID", "UnitName", "Country/Area", "Status", "Substatus", "LastUpdated", "Capacity", "Owner", "Latitude"]
    rows = [["T1", "Changed", "G1", "", "Atlantis", "proposed", "", "2025-01-01", "2", "A Co", "1.0"], ["T3", "Running", "G4", "", "Atlantis", "operating", "actual", "2025-01-01", "2", "B Co", "2.0"]]
    export = tmp_path / "export.csv"
    with export.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([cols, *rows])
    fields = [{"terminal_id": "T3", "unit_id": "G4", "field": "Owner", "verdict": "unresolved", "searched": "The company report names no owner."},
              {"terminal_id": "T3", "unit_id": "G4", "field": "Latitude", "verdict": "unresolved", "searched": "no coordinates published"},
              {"terminal_id": "T1", "unit_id": "G1", "field": "Owner", "verdict": "confirmed", "source": "https://a.example/1"}]
    put = {"meta.json": {"countries": ["Atlantis"], "started": "2026-01-01", "tier": "exhaustive"}, "staged_updates.json": [update("Capacity", "2", "3")], "a.coverage.json": {"fields": fields}}
    for name, data in put.items():
        (d / name).write_text(json.dumps(data), encoding="utf-8")
    cards = {c["terminal_id"]: c for c in review_data.build([d], export, tiles=False)["terminals"]}
    assert [ln["kind"] for ln in cards["T3"]["lines"]] == ["checked"]            # an operating terminal with no change is still listed to check
    notes = [i for i in cards["T3"]["items"] if i["title"] == "not confirmed"]
    assert len(notes) == 1 and 'Owner, now "B Co": The company report names no owner.' in notes[0]["finding"] and "Latitude" not in notes[0]["finding"]
    assert not [i for i in cards["T1"]["items"] if i["title"] == "not confirmed"]


def test_a_new_terminal_names_the_ones_it_could_already_be():
    near = {"TerminalID": "T1", "TerminalName": "Testport LNG Terminal", "Country/Area": "Atlantis", "Status": "Cancelled", "Latitude": "10.0", "Longitude": "20.0"}
    far = {"TerminalID": "T2", "TerminalName": "Farhaven LNG Terminal", "Country/Area": "Atlantis", "Status": "Proposed", "Latitude": "15.0", "Longitude": "25.0"}
    abroad = {**far, "TerminalID": "T3", "TerminalName": "Newquay LNG Terminal", "Country/Area": "Lemuria"}
    have = {x["TerminalID"]: [x] for x in (near, far, abroad)}
    card = {"pid": "new:x", "units": [], "terminal_id": ""}
    new = {"TerminalName": "Newquay FSRU", "Country/Area": "Atlantis", "Latitude": "10.05", "Longitude": "20.0"}
    it = review_data.duplicate_item(new, card, "b", have, [new])
    assert "Testport LNG Terminal (T1), in GEM as cancelled: 6 km away." in it["finding"]
    assert "Farhaven" not in it["finding"] and "Lemuria" not in it["finding"] and "T3" not in it["finding"]
    named = {"TerminalName": "Farhaven Atlantis FSRU", "Country/Area": "Atlantis"}
    assert "(T2), in GEM as proposed: shares the name Farhaven." in review_data.duplicate_item(named, card, "b", have, [named])["finding"]
    assert review_data.duplicate_item({"TerminalName": "Atlantis LNG Terminal", "Country/Area": "Atlantis"}, card, "b", have, []) is None


@pytest.mark.parametrize("key", ["dropped_urls_wrong_project", "dropped_urls_superseded"])
def test_a_live_link_can_be_dropped_for_a_stated_reason(batch, tmp_path, capsys, key):
    import build_review_package as brp
    d, export = batch
    base = update("Capacity [ref]", f"{A}, {B}", f"{A}, {NEW}", ref_field="", ref_urls=[])
    brp.warn_ref_url_drops([base], export)
    assert "REF-DROP: 1" in capsys.readouterr().out
    told = {**base, key: [B]}
    brp.warn_ref_url_drops([told], export)
    assert "REF-DROP" not in capsys.readouterr().out
    out = tmp_path / "batches" / "staging" / "lemuria"
    out.mkdir()
    for f in d.iterdir():
        if f.is_file():
            (out / f.name).write_bytes(f.read_bytes())
    for f in out.glob("*updates*.json"):
        f.write_text(json.dumps([told]), encoding="utf-8")
    ln = [x for x in lines(review_data.build([out], export, tiles=False)).values() if x.get("remove_refs")]
    assert [x["remove_refs"] for x in ln] == [[B]] and not any("remove" in w for x in ln for w in x.get("warnings") or [])


def test_a_call_on_a_change_edited_since_is_set_aside_and_the_rest_come_in(batch, tmp_path):
    d, export = batch
    by = {k[0]: v for k, v in lines(review_data.build([d], export, tiles=False)).items()}
    old = record(by["Capacity"], 1, decision="accept")
    old["key"] = old["key"].rpartition("/")[0] + "/0000000000"
    gone = dict(record(by["Owner"], 2, decision="accept"), key=by["Owner"]["dir"] + "::T9/Cost/0000000000")
    pl = bring_in(tmp_path, d, export, [old, gone, record(by["Owner"], 3, decision="reject")], Sheet())
    assert [r["decision"] for _, r in pl["new"]] == ["reject"]
    assert ["edited" in x["reason"] for x in pl["parked"]] == [True, False]
    assert len(import_log.write_parked(pl, tmp_path / "work").read_text(encoding="utf-8").splitlines()) == 2
    assert "2 parked" in import_log.report(pl)


def test_a_call_from_another_batch_stops_the_import(batch, tmp_path):
    d, export = batch
    ln = next(iter(lines(review_data.build([d], export, tiles=False)).values()))
    sheet = Sheet()
    with pytest.raises(SystemExit, match="not part of the current dataset"):
        bring_in(tmp_path, d, export, [dict(record(ln, 1, decision="accept"), dir="batches/staging/other")], sheet)
    assert len(sheet.rows) == 1 and not (d / rr.LOG_NAME).exists()
