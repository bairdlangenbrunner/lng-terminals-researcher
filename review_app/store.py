"""
The terminals review app's decision store: the shared store in ../gem-review-app (review_core/store.py) bound to the terminals config (trackers/lng_terminals/config.py).

Every decision is a call on one change or one question, by its stable `record_id` (scripts/review_records.py). Two files in the staging folder hold them and are committed with the batch: review_log.jsonl (append-only, the truth) and review_decisions.json (the latest call per record, derived). Nothing here touches the GEM database or the staged_*.json files; scripts/build_review_package.py --decisions reads the log when the workbook is built.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import review_app  # noqa: E402,F401  (puts ../gem-review-app on sys.path)
from review_core.store import bind  # noqa: E402
from trackers.lng_terminals.config import CONFIG  # noqa: E402

bind(CONFIG, ROOT, into=sys.modules[__name__])
