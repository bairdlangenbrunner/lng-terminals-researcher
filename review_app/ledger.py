"""
The decision ledger: the one place every review decision lands.

    python3 review_app/ledger.py status        # is a store set up? who writes to it? how many records?

The ledger is the `log` tab of the spreadsheet in review_app/google.json (`store_sheet_id`), one row per record in the COLS columns below. Calls made on the published page arrive through import_log.py, calls made on the local server come from server.py. Both write here first and to the staging folder's review_log.jsonl second. Appending to the `log` tab is the only Google write in this repo's review app. The rules are shared with the other trackers in ../gem-review-app/review_core/ledger.py.
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import pull  # noqa: E402
import store  # noqa: E402
from review_core import ledger as core  # noqa: E402

# the store's `log` tab header, verbatim (tests assert the sheet set-up and this list agree)
COLS = ["ts", "reviewer", "rec", "pid", "record_id", "column", "kind", "decision", "call", "suggested_value",
        "reference", "note", "undecided", "batch", "snapshot", "key", "id", "scope", "json"]
ORIGINS = ("local", "artifact", "chat")


def scope_of(data):
    """(scope id, snapshot) of a built dataset: the staging folders' names joined with "+", and the dataset's build stamp."""
    return "+".join(str(d).split("batches/staging/")[-1].strip("/") for d in data.get("dirs") or []), str(data.get("built") or "")


def rec_type(rec):
    return "item" if "call" in rec else "line"


def row_of(rec):
    """One sheet row (len(COLS) strings) for a record; the `json` column is the record."""
    j = core.record_json(rec)
    cell = core.cell
    return [str(rec.get("ts") or ""), str(rec.get("reviewer") or ""), rec_type(rec), cell(rec.get("pid")),
            cell(rec.get("record_id")), cell(rec.get("column")), str(rec.get("kind") or ""),
            str(rec.get("decision") or ""), str(rec.get("call") or ""), cell(rec.get("suggested_value")),
            cell(rec.get("reference")), cell(rec.get("note")), "undone" if rec.get("undecided") else "",
            str(rec.get("batch") or ""), cell(rec.get("snapshot")), cell(rec.get("key")), str(rec.get("id") or ""), str(rec.get("scope") or ""), j]


core.bind(sys.modules[__name__], pull=pull, store=store)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="store configured? who writes it? how many rows?")
    a = ap.parse_args(argv)
    cfg = pull.config()
    sheet = cfg.get("store_sheet_id") or ""
    if a.cmd == "status":
        if not sheet:
            print("no store configured (review_app/google.json: store_sheet_id)")
            return 1
        me = whoami()  # noqa: F821  (bound above)
        rows = pull.read_store(sheet)
        print(f"store {sheet}: `{LOG_TAB}` tab, {max(0, len(rows) - 1)} records; writer {me or '(unknown: gws-gem-write auth?)'}")  # noqa: F821
        print(f"https://docs.google.com/spreadsheets/d/{sheet}/edit")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
