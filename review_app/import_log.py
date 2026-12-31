"""
Bring decisions made on the published page into the decision ledger.

    python3 review_app/import_log.py FILE [FILE ...] --dirs batches/staging/thailand --reviewer ADDRESS [--dry-run]

FILE is what the page's "download decisions" button saves, or the page's `logs` collection saved as JSON. Every new record is appended to the store spreadsheet first, then to the staging folder's review_log.jsonl. A record already imported is skipped, and so is one that a later call has replaced. A decision on a change that was edited or withdrawn after the page was made is set aside: it is listed, saved to work/review_import_parked_<time>.jsonl, and the rest are imported. The reviewer has to look at the new version of that change, so tell them which ones. The page gives reviewers' names, not addresses, so name each one: --reviewer ADDRESS, or --reviewer XX=ADDRESS for initials that do not match the address.

The GEM database and the staged_*.json files are not touched. The shared code is ../gem-review-app/review_core/import_log.py.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import ledger  # noqa: E402,F401  (the shared import reads it off this module)
import review_data  # noqa: E402
import store  # noqa: E402
from review_core import import_log as core  # noqa: E402


def dataset(dirs, export_csv=None, root=ROOT):
    """The current dataset for these staging dirs, overlaid with their logs, and {label: Path}."""
    ds = review_data.build([Path(d) for d in dirs], export_csv)
    paths = store.dir_paths(ds, root)
    store.overlay(ds, paths)
    return ds, paths


class Rules:
    """What a record must match in the current dataset: its own key, of the right kind, with a call or decision from the vocabulary; and a staging dir of the dataset. A key that is no longer in the dataset is parked: every key carries a fingerprint of the change, so an edited change has a new key and its old decision must not follow it. Anything else stops the import."""

    def __init__(self, ds, dirs):
        self.dirs = dirs
        self.idx = store.index(ds)
        self.parked = []

    def place(self, r, where, email):
        idx, key = self.idx, str(r["key"])
        if r["dir"] not in self.dirs:
            raise SystemExit(f"{where}: staging dir {r['dir']} is not part of the current dataset")
        if key not in idx:
            self.parked.append({"reason": self._why(key), "reviewer": r["reviewer"], "email": email, "record": r})
            return None
        grp = idx[key][2]
        if ("call" in r) != (grp == "items"):
            raise SystemExit(f"{where}: {key} is {'an item' if grp == 'items' else 'a line'} "
                             f"but the record is {'an item call' if 'call' in r else 'a line decision'}")
        if "decision" in r and r["decision"] not in store.DECISIONS:
            raise SystemExit(f"{where}: decision {r['decision']!r} is not one of {sorted(store.DECISIONS)}")
        if "call" in r and not r.get("undecided"):
            vocab = store.ITEM_CALLS.get(idx[key][1].get("kind"), store.OTHER_CALLS)
            if r["call"] not in vocab:
                raise SystemExit(f"{where}: call {r['call']!r} is not one of {list(vocab)} for a {idx[key][1].get('kind')} item")
        return r

    def _why(self, key):
        """In words: edited since the page was made (the same record and field is there with another fingerprint), or gone."""
        stem = key.rpartition("/")[0]
        if stem and any(k.rpartition("/")[0] == stem for k in self.idx):
            return "this change was edited after the page was made; the reviewer needs to look at the new version"
        return "this change was withdrawn after the page was made"

    def extra(self):
        return {"parked": self.parked}


def write_parked(pl, work=None, now=None):
    """Save the decisions that were set aside to work/review_import_parked_<time>.jsonl. -> the path, or None when there are none."""
    if not pl.get("parked"):
        return None
    work = Path(work) if work else ROOT / "work"
    work.mkdir(parents=True, exist_ok=True)
    f = work / f"review_import_parked_{(now or datetime.now()).strftime('%Y%m%d_%H%M%S')}.jsonl"
    f.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pl["parked"]), encoding="utf-8")
    return f


def _parked_lines(pl):
    f = write_parked(pl)
    return [f"the decisions set aside were saved to {f}"] if f else []


def _add_args(ap):
    ap.add_argument("--dirs", nargs="*", default=[], help="the staging dirs the page was built from (default: the dirs the records name)")
    ap.add_argument("--export-csv", default=None, help="fresh LNG export (default scripts/gem_export.csv)")


def _dataset_for(a, docs):
    dirs = list(a.dirs) or sorted({str(r.get("dir")) for d in docs for r in d["records"] if isinstance(r, dict) and r.get("dir")})
    for d in dirs:
        if not (ROOT / d).is_dir() and not Path(d).is_dir():
            raise SystemExit(f"{d}: not a staging dir")
    return dataset([(ROOT / d) if not Path(d).is_absolute() else Path(d) for d in dirs], a.export_csv)


core.bind(sys.modules[__name__], required=("key", "reviewer", "dir"), rules=Rules, bare_jsonl=True, add_args=_add_args, dataset_for=_dataset_for, after_plan=_parked_lines,
          next_step="Then: python3 scripts/build_review_package.py ... --decisions")

if __name__ == "__main__":
    sys.exit(main())  # noqa: F821  (bound above)
