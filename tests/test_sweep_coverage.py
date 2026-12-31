"""The sweep's own checks: every owed field and industry report gets an answer, and report passages are found by name."""
import json

import industry_reports
import sweep_coverage
import sweep_inputs


def folder(tmp_path, fields, updates=(), timeline=(), industry=()):
    (tmp_path / "_inputs").mkdir()
    owed = [{"unit_id": "U1", "field": f, "ref_field": f + " [ref]"} for f in ("Capacity", "ShelvedYear")]
    term = {"terminal_id": "T1", "terminal_name": "Foo LNG", "units": [{"UnitID": "U1"}], "owed": owed, "wiki_outside_links": [], "validation_items": []}
    for name, data in {"_inputs/a.json": {"terminals": [term]}, "a.updates.json": list(updates), "a.timeline.json": list(timeline),
                       "a.coverage.json": {"fields": fields, "industry_reports": list(industry)}}.items():
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
    return tmp_path


def answer(field, verdict="staged", **extra):
    return {"terminal_id": "T1", "unit_id": "U1", "field": field, "verdict": verdict, **extra}


def test_a_field_with_no_answer_is_owed(tmp_path):
    bad = sweep_coverage.check(folder(tmp_path, []), "a")
    assert bad == ["Foo LNG U1 Capacity: no answer", "Foo LNG U1 ShelvedYear: no answer"]


def test_a_timeline_entry_answers_a_year_but_not_a_capacity(tmp_path):
    f = folder(tmp_path, [answer("Capacity"), answer("ShelvedYear")], timeline=[{"terminal_id": "T1", "unit_id": "U1"}])
    assert sweep_coverage.check(f, "a") == ["Foo LNG U1 Capacity: says staged, but no record in a.updates.json"]


def test_confirmed_needs_the_link_that_states_the_value(tmp_path):
    f = folder(tmp_path, [answer("Capacity", "confirmed", source="GIIGNL"), answer("ShelvedYear")],
               updates=[{"terminal_id": "T1", "unit_id": "U1", "field_name": "ShelvedYear"}])
    assert sweep_coverage.check(f, "a") == ["Foo LNG U1 Capacity: confirmed needs the link that states the value"]


def test_both_industry_reports_need_an_answer(tmp_path):
    f = folder(tmp_path, [], industry=[{"terminal_id": "T1", "report": "IGU", "outcome": "not_listed"}])
    assert sweep_coverage.check_industry(f, "a") == ["Foo LNG: no answer for the GIIGNL reports"]


def test_report_passages_are_found_by_a_distinctive_name():
    words = industry_reports.terms("Atlantis", [{"TerminalName": "Severnmouth LNG Terminal", "OtherNames": "", "FloatingVesselName": ""}])
    assert "Atlantis" in words and "Severnmouth" in words
    got = industry_reports.passages("nothing here\fSevernmouth 3.75 mtpa\fAtlantisville", words)
    assert [(p["page"], p["named"]) for p in got] == [(2, ["Severnmouth"])]


def test_every_report_in_data_has_a_link_to_cite():
    eds = industry_reports.editions()
    assert {"GIIGNL", "IGU"} == {e["report"] for e in eds}
    assert [e["file"] for e in eds if not e["url"].startswith("http")] == []


def test_a_cancelled_terminal_owes_its_cancelled_year():
    assert "CancelledYear" in sweep_inputs.owed_blanks({"Status": "cancelled"})
    assert "CancelledYear" not in sweep_inputs.owed_blanks({"Status": "proposed"})


def test_a_confirmed_link_needs_a_passing_check_when_the_folder_keeps_a_log(tmp_path):
    f = folder(tmp_path, [answer("Capacity", "confirmed", source="https://a.example/page"), answer("ShelvedYear", "confirmed", source="https://www.google.com/maps/place/x")])
    assert sweep_coverage.check(f, "a") == []                      # no verifier log in the folder: nothing to compare with
    (f / "url_verifier_log.a.jsonl").write_text(json.dumps({"url": "https://b.example/other", "ok": True}) + "\n", encoding="utf-8")
    assert sweep_coverage.check(f, "a") == ["Foo LNG U1 Capacity: confirmed, but the link has no passing check in the verifier log: https://a.example/page"]
    (f / "url_verifier_log.a.jsonl").write_text(json.dumps({"url": "https://a.example/page", "ok": True}) + "\n", encoding="utf-8")
    assert sweep_coverage.check(f, "a") == []


def test_discovery_owes_an_answer_for_every_source_class(tmp_path):
    lead = {"name": "X LNG", "outcome": "dropped", "why": "a power plant fed by pipe"}
    (tmp_path / "a.disc.coverage.json").write_text(json.dumps({"leads": [lead], "sources": [{"source": "ports", "outcome": "searched", "note": "port authority master plan read, no terminal"}]}), encoding="utf-8")
    bad = sweep_coverage.check_leads(tmp_path, "a")
    assert len(bad) == len(sweep_coverage.SOURCES) - 1 and not any(b.startswith("source not answered: ports ") for b in bad)
    full = [{"source": k, "outcome": "searched", "note": "read the page named here and found no terminal"} for k in sweep_coverage.SOURCES]
    (tmp_path / "a.disc.coverage.json").write_text(json.dumps({"leads": [lead], "sources": full}), encoding="utf-8")
    assert sweep_coverage.check_leads(tmp_path, "a") == []


def test_a_gem_vessel_name_with_the_owner_in_front_matches_the_carriers_record():
    vessels = {"exquisite": {"name": "Exquisite", "imo": "9381134"}}
    assert sweep_inputs.vessel_match("Excelerate Exquisite", vessels) == [{"gem_name": "Excelerate Exquisite", "carriers_record": vessels["exquisite"]}]
    assert sweep_inputs.vessel_match("Unknown Star", vessels)[0]["carriers_record"] == "not in the carriers tracker"
    assert sweep_inputs.vessel_match("", vessels) == []
