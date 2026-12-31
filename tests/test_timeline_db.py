"""Pure logic of the two-table timeline model (no database needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import timeline_db as tdb
from timeline_backfill import build_tasks, check_finding, milestone_effects

M = lambda i, order, status, year, part="", mc=False: {  # noqa: E731
    "id": i, "order": order, "status": status, "substatus": "", "year": year,
    "part_of_year": part, "make_current": mc}


def test_current_milestone_is_last_by_order_never_fid():
    ms = [M(1, 0, "construction", 2019), M(2, 1, "FID", 2019)]
    assert tdb.current_milestone(ms)["id"] == 1


def test_current_milestone_respects_make_current():
    ms = [M(1, 0, "operating", 2013, mc=True), M(2, 1, "idled", 2020)]
    assert tdb.current_milestone(ms)["id"] == 1


def test_gaps_for_operating_unit():
    gaps = tdb.find_gaps("operating", [M(1, 0, "operating", 2018)], [], {"milestones"})
    assert [(g["status"], g.get("optional", False)) for g in gaps] == [
        ("proposed", False), ("construction", False), ("FID", True)]


def test_gaps_for_proposed_unit_and_undated_plan():
    sched = [{"id": 9, "status": "operating", "year": 2030, "part_of_year": "", "source_year": None},
             {"id": 10, "status": "FID", "year": 2026, "part_of_year": "", "source_year": 2025}]
    gaps = tdb.find_gaps("proposed", [M(1, 0, "proposed", 2022)], sched,
                         {"milestones", "source-dates"})
    assert [(g["job"], g.get("existing_row_id")) for g in gaps] == [("source-dates", 9)]


def test_order_bare_year_sorts_before_months_and_ties_go_to_id():
    ms = [M(1, 0, "proposed", 2019, "March"), M(2, 1, "construction", 2019),
          M(3, 2, "FID", 2019)]
    assert [r["id"] for r in tdb.timeline_order(ms)] == [2, 3, 1]


def test_scheduled_order_uses_source_date_then_event_date():
    s = [{"id": 1, "status": "operating", "year": 2030, "source_year": 2025},
         {"id": 2, "status": "operating", "year": 2027, "source_year": 2022},
         {"id": 3, "status": "operating", "year": 2026, "source_year": None}]
    assert [r["id"] for r in tdb.timeline_order(s, scheduled=True)] == [2, 1, 3]


def test_same_year_backfill_can_change_status():
    # a new construction 2019 sorts after a saved operating 2019 (higher id)
    live = [M(1, 0, "operating", 2019)]
    new = {"status": "construction", "year": 2019, "part_of_year": "", "id": None}
    assert tdb.status_after(live, [new]) == ("operating", "construction")


def test_earlier_backfill_keeps_status():
    live = [M(1, 0, "operating", 2016)]
    new = {"status": "construction", "year": 2013, "part_of_year": "", "id": None}
    assert tdb.status_after(live, [new]) == ("operating", "operating")


def test_milestone_effects_reports_status_change_and_order():
    live = [M(1, 0, "operating", 2016)]
    before, after, probs, _w = milestone_effects(live, {"status": "construction", "year": 2017,
                                                         "part_of_year": "", "id": None})
    assert (before, after) == ("operating", "construction")
    assert probs == ["construction 2017 is after operating 2016"]


def test_original_and_latest_use_reported_plans_only():
    s = [{"id": 1, "status": "operating", "year": 2024, "source_year": None},
         {"id": 2, "status": "operating", "year": 2026, "source_year": 2023},
         {"id": 3, "status": "operating", "year": 2028, "source_year": None}]
    o, l = tdb.original_and_latest_plan(s, "operating")
    assert (o["id"], l["id"]) == (2, 2)


def test_original_and_latest_fall_back_to_planned_year():
    s = [{"id": 5, "status": "operating", "year": 2028, "source_year": None},
         {"id": 4, "status": "operating", "year": 2024, "source_year": None, "withdrawn": False},
         {"id": 6, "status": "operating", "year": 2030, "source_year": None, "withdrawn": True}]
    o, l = tdb.original_and_latest_plan(s, "operating")
    assert (o["id"], l["id"]) == (4, 5)


def test_chronology_problems():
    ms = [M(1, 0, "proposed", 2015), M(2, 1, "construction", 2012)]
    assert tdb.chronology_problems(ms) == ["proposed 2015 is after construction 2012"]


def test_url_no_query():
    assert tdb.url_no_query("https://www.x.com/a/b/?utm=1#z") == "www.x.com/a/b"


def _finding(**kw):
    f = {"kind": "milestone", "status": "construction", "year": 2013, "part_of_year": "",
         "tier": "high", "sources": [{"url": "https://example.com/a", "verified": True}]}
    f.update(kw)
    return f


def test_check_finding_rejects_banned_and_unverified():
    live = {"milestones": [], "scheduled": []}
    probs = check_finding(_finding(sources=[{"url": "https://www.gem.wiki/X", "verified": True}]),
                          live, ("gem.wiki",), 2026)
    assert any("banned" in p for p in probs)
    probs = check_finding(_finding(sources=[{"url": "https://a.com", "verified": False}]),
                          live, ("gem.wiki",), 2026)
    assert "no verified source" in probs


def test_check_finding_plan_target_before_announcement():
    live = {"milestones": [], "scheduled": []}
    probs = check_finding(_finding(kind="plan", status="operating", year=2018,
                                   announced_year=2020), live, (), 2026)
    assert any("before the date it was announced" in p for p in probs)


def test_check_finding_source_date_needs_undated_row():
    live = {"milestones": [], "scheduled": [
        {"id": 5, "status": "operating", "year": 2027, "part_of_year": "", "source_year": 2024}]}
    probs = check_finding(_finding(kind="plan_source_date", status="operating",
                                   existing_row_id=5, announced_year=2023), live, (), 2026)
    assert any("already has source year" in p for p in probs)


def test_build_tasks_applies_start_cutoff_to_operating_only():
    units = [{"pu_id": 1, "plant_id": 10, "terminal": "Old", "unit": "(default)",
              "country": "Japan", "fuel_type": "LNG"},
             {"pu_id": 2, "plant_id": 20, "terminal": "New", "unit": "(default)",
              "country": "Ghana", "fuel_type": "LNG"},
             {"pu_id": 3, "plant_id": 30, "terminal": "Dev", "unit": "(default)",
              "country": "Chile", "fuel_type": "LNG"}]
    tl = {1: {"milestones": [M(1, 0, "operating", 1990)], "scheduled": []},
          2: {"milestones": [M(2, 0, "operating", 2020)], "scheduled": []},
          3: {"milestones": [M(3, 0, "construction", 2024)], "scheduled": []}}
    terms = build_tasks(units, tl, {"milestones"}, ("operating", "construction"), 2015, False)
    assert {t["terminal"] for t in terms} == {"New", "Dev"}


def test_same_year_year_only_backfill_is_flagged():
    live = [M(1, 0, "operating", 2019), M(2, 1, "mothballed", 2020)]
    before, after, probs, warn = milestone_effects(
        live, {"status": "proposed", "year": 2019, "part_of_year": "", "id": None})
    assert (before, after, probs, warn) == ("mothballed", "mothballed", [], True)
