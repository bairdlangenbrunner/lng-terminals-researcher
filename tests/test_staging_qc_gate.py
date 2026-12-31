"""staging_qc.py is the merge-time gate — it must EXIT NONZERO on findings.

It went fail-closed in 2026-09 after the 2026-08-11 miss, where the gate echoed
`_validate_records`' warnings, counted none of them, and printed GATE CLEAN over
a shard whose 13 qa records would all have rendered blank. The bug was not the
detection; it was the exit code. So these tests assert the *return value*, which
is the only part a caller (`&&`, CI, a sweep script) can act on.
"""
import json

import pytest

import staging_qc


@pytest.fixture
def region(tmp_path, monkeypatch):
    """A staging region under a fake REPO, so nothing touches the real tree."""
    monkeypatch.setattr(staging_qc, "REPO", tmp_path)
    base = tmp_path / "batches" / "staging" / "testregion"
    base.mkdir(parents=True)
    (tmp_path / "gem_export.csv").write_text(
        "TerminalID,UnitID,TerminalName,Status,Status [ref],Owner,Owner [ref]\n"
        "T001,U001,Foo LNG,proposed,,Old Owner Co,\n", encoding="utf-8")
    return base


def shard(region, name, records):
    (region / name).write_text(json.dumps(records), encoding="utf-8")


def run(*extra):
    return staging_qc.main(["testregion", "--csv", "gem_export.csv", "--no-pg", *extra])


CLEAN = {"terminal_id": "T001", "unit_id": "U001", "field_name": "Owner",
         "new_value": "New Owner Co", "confidence": "green",
         "ref_urls": ["https://example.com/filings/foo-lng"]}


def test_clean_region_passes(region):
    shard(region, "ghana.updates.json", [CLEAN])
    assert run() == 0


def test_key_schema_drift_exits_nonzero(region):
    # The 2026-08-11 shape exactly: plausible-looking keys no sheet builder reads.
    shard(region, "argentina.qa.json",
          [{"description": "check this", "field_name": "Owner"}])
    assert run() == 1


def test_banned_source_exits_nonzero(region):
    shard(region, "ghana.updates.json",
          [{**CLEAN, "ref_urls": ["https://abarrelfull.wikidot.com/foo"]}])
    assert run() == 1


def test_bare_domain_citation_exits_nonzero(region):
    # A homepage is never a citation in any lane.
    shard(region, "ghana.updates.json", [{**CLEAN, "ref_urls": ["https://example.com"]}])
    assert run() == 1


def test_unreadable_shard_exits_nonzero(region):
    (region / "ghana.updates.json").write_text("{ this is not json", encoding="utf-8")
    assert run() == 1


def test_allow_warnings_downgrades_to_exit_zero(region):
    shard(region, "argentina.qa.json", [{"description": "check this"}])
    assert run() == 1
    assert run("--allow-warnings") == 0


@pytest.mark.parametrize("result,findings", [("no_pg_match", 0), ("found_pg", 1), ("skipped_no_db_url", 1)])
def test_entity_recheck_reads_the_postgres_answer(region, monkeypatch, result, findings):
    """entity_lookup.py --pg prints the export check first and the Postgres check second.
    The gate has to read the second; for a while it could read neither."""
    shard(region, "a.entity.json", [{"entity_name": "Foo Gas"}])
    out = json.dumps({"result": "not_found_in_local_data"}, indent=2) + "\n" + json.dumps({"result": result, "matches": [{"a": {}}]}, indent=2)
    monkeypatch.setattr(staging_qc.subprocess, "run", lambda *a, **k: type("P", (), {"stdout": out})())
    assert staging_qc.check_entities(region) == findings


def test_a_ref_baseline_is_compared_with_the_same_units_row(tmp_path):
    export = tmp_path / "export.csv"
    export.write_text("TerminalID,TerminalName,UnitID,Capacity [ref]\nT1,Foo,U1,https://a.example/1\nT1,Foo,U2,https://b.example/2\n", encoding="utf-8")
    rec = {"terminal_id": "T1", "terminal_name": "Foo", "unit_id": "U2", "field_name": "Capacity [ref]", "old_value": "https://b.example/2"}
    base = tmp_path / "region"
    base.mkdir()
    shard = base / "foo.updates.json"
    shard.write_text(json.dumps([rec]), encoding="utf-8")
    assert staging_qc.check_ids(base, export) == 0
    shard.write_text(json.dumps([{**rec, "unit_id": "U1"}]), encoding="utf-8")
    assert staging_qc.check_ids(base, export) == 1


def test_a_project_field_changes_on_every_unit_row(region):
    (region.parents[2] / "gem_export.csv").write_text(
        "TerminalID,UnitID,TerminalName,Owner\nT001,U001,Foo LNG,Old Co\nT001,U002,Foo LNG,Old Co\nT001,U003,Foo LNG,Other Co\n", encoding="utf-8")
    shard(region, "ghana.updates.json", [CLEAN])
    assert run() == 1
    shard(region, "ghana.updates.json", [{**CLEAN, "scope_note": "This unit only: the phases have different owners."}])
    assert run() == 0
    shard(region, "ghana.updates.json", [CLEAN, {**CLEAN, "unit_id": "U002"}])      # U003 never held the old value
    assert run() == 0


@pytest.mark.parametrize("field,value,findings", [
    ("Owner", "https://a.example/1", 1), ("Owner", "Foo Gas [100%]", 0), ("Owner", "", 0),
    ("Owner [ref]", "Foo Gas", 1), ("Owner [ref]", "https://a.example/1", 0), ("Owner [ref]", "", 0)])
def test_links_and_values_stay_in_their_own_columns(region, field, value, findings):
    shard(region, "a.updates.json", [{**CLEAN, "field_name": field, "new_value": value}])
    assert staging_qc.check_value_kind(region) == findings


@pytest.mark.parametrize("note, findings", [
    ("Adds the 2013 proposal. Replaces the 2018 entry.", 0),
    ('Adds the 2013 proposal.\n\nTimeline already in the database:\n{\n  "unit_id": "G1"\n}', 1),
])
def test_script_output_in_a_note_is_flagged(region, note, findings):
    shard(region, "a.timeline.json", [{"terminal_id": "T1", "notes": note}])
    assert staging_qc.check_raw_notes(region) == findings
