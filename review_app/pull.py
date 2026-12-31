"""
Mirror the Google decision store into the staging folders.

    python3 review_app/pull.py [--dry-run]

Reads the `log` tab of the spreadsheet named in review_app/google.json (`store_sheet_id`) with the read-only work profile and appends each record it has not seen to the review_log.jsonl of the staging folder the record names, with the reviewer's address written as initials. Then it rebuilds that folder's review_decisions.json. Safe to run as often as you like; it never writes to Google. With no `store_sheet_id` set there is nothing to pull.

The code is shared and lives in ../gem-review-app/review_core/pull.py.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import store  # noqa: E402  (first: importing it puts ../gem-review-app on the path)
from review_core import pull as core  # noqa: E402

core.bind(sys.modules[__name__], root=ROOT, store=store, config_path=HERE / "google.json")

if __name__ == "__main__":
    main()  # noqa: F821  (bound above)
