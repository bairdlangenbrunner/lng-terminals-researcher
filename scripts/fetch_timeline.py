"""
Pull a unit's full timeline from the read-only GEM Postgres.

WHY THIS EXISTS: The CSV export does NOT contain the timeline, only the current
status and a flat set of anchor years. Any status or timeline change requires
pulling the existing timeline first. The export alone cannot tell you what was
planned before, the order of entries, per-entry notes, or sources. Working blind
from it risks duplicate entries, wrong ordering, and lost context.

Since the 2026-11-05 migration an LNG unit's timeline is TWO tables
(see timeline_db.py for the model and how the export reads it):

  milestones  things that happened (milestone_timeline), in `order`
  scheduled   plans as they were stated (scheduled_events_timeline), with the
              date of the source that stated each plan and a withdrawn flag

The old `status_timeline` table holds no rows for live LNG units; reading it
returned an empty timeline for every unit until this script was rewritten
(2026-12-03).

This is exact SQL over GEM_READONLY_DB_URL, read-only. So there is NO reason to
punt a status change to a qa note "because the timeline tool is down": pull it,
then stage the change properly. If the read-only DB itself is unreachable,
ESCALATE TO THE USER; don't stage a blind timeline edit.

Usage:
    python fetch_timeline.py G100002027401
    python fetch_timeline.py G100002027401 --output work/timeline.json
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import paths  # noqa: E402
import timeline_db as tdb  # noqa: E402

DB_ENV_VAR = paths.DB_ENV_VAR


def _pu_id(unit_id):
    """GEM UnitID (e.g. 'G100001065714') -> numeric powerplant_unit.id."""
    digits = re.sub(r"\D", "", str(unit_id))
    if not digits:
        sys.exit(f"ERROR: could not parse a numeric unit id from {unit_id!r}")
    return int(digits)


def fetch_timeline_db(unit_id):
    """Read the unit's milestones and scheduled plans from the read-only Postgres."""
    if not os.environ.get(DB_ENV_VAR):
        sys.exit(
            f"ERROR: {DB_ENV_VAR} not set — cannot read the timeline from the\n"
            f"  read-only Postgres. Set it (same URL as the gem-db-ops pulls). If the\n"
            f"  read-only DB is genuinely unreachable, escalate to the user before\n"
            f"  staging any status change (see the module docstring)."
        )
    pu = _pu_id(unit_id)
    with tdb.get_engine().connect() as conn:
        units = tdb.fetch_units(conn, [pu])
        tl = tdb.fetch_timelines(conn, [pu])[pu]
    u = units[0] if units else {}
    cur = tdb.current_milestone(tl["milestones"])
    n = len(tl["milestones"]) + len(tl["scheduled"])
    return {
        "unit_id": unit_id,
        "pu_id": pu,
        "terminal": u.get("terminal"),
        "unit": u.get("unit"),
        "country": u.get("country"),
        "source": "readonly_postgres (milestone_timeline + scheduled_events_timeline)",
        "current_status": ({"status": cur["status"], "substatus": cur["substatus"],
                            "milestone_id": cur["id"]} if cur else None),
        "entry_count": n,
        "milestones": tl["milestones"],
        "scheduled": tl["scheduled"],
        "_warning": None if (units and n) else (
            f"No live LNG unit or no timeline rows for {unit_id} (pu_id {pu}). Either the "
            f"unit id is wrong, the unit/plant is deleted, or it genuinely has no timeline. "
            f"Confirm the UnitID against the fresh export before staging a status change."
        ),
    }


def main():
    p = argparse.ArgumentParser(
        description="Fetch a unit's milestones and scheduled plans from the read-only "
                    "Postgres (GEM_READONLY_DB_URL).")
    p.add_argument("unit_id", help="UnitID (e.g. G100002027401)")
    p.add_argument("--output", help="Write JSON to this path instead of stdout")
    args = p.parse_args()

    result = fetch_timeline_db(args.unit_id)
    out = json.dumps(result, indent=2, default=str, ensure_ascii=False)
    if args.output:
        Path(args.output).write_text(out)
        print(f"  Wrote timeline to {args.output} ({result['entry_count']} entries)", file=sys.stderr)
    else:
        print(out)

    if result["_warning"]:
        print(f"\n  WARNING: {result['_warning']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
