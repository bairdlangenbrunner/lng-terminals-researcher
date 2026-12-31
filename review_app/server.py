"""
Local review server: the shared server in ../gem-review-app (review_core/server.py) bound to the terminals store and config.

    python3 review_app/server.py --dirs batches/staging/thailand [--port 8768] [--no-open] [--no-store]

It binds 127.0.0.1 and refuses anything else, because the data is unreleased. It builds the dataset first (--no-build serves the last one). Every decision goes to the Google decision store and then to the staging folder's review_log.jsonl; --no-store writes the staging folder alone. Nothing else is ever written: accepted edits reach GEM only through the workbook that scripts/build_review_package.py --decisions builds and the reviewer applies by hand.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import ledger  # noqa: E402
import paths  # noqa: E402
import pull  # noqa: E402
import review_data  # noqa: E402
import store  # noqa: E402
from review_core import server as core  # noqa: E402

CAPS = dict(store.CONFIG.caps)
ensure_loopback = core.ensure_loopback
make_handler = core.make_handler
_ledger = ledger      # App takes a `ledger` argument, which hides the module inside __init__


class App(core.App):
    """Server state: the dataset and who is reviewing."""

    def __init__(self, data_path, reviewer, root=None, ledger=None):
        super().__init__(data_path, reviewer, store, root=root or ROOT, ledger=ledger,
                         scope_of=_ledger.scope_of, store_errors=(_ledger.StoreError,))



def make_server(app, host="127.0.0.1", port=8768):
    return core.make_server(app, host, port, server_version="lng_terminals_review_app/1")


def git_user():
    return core.git_user(ROOT)


def _add_args(ap):
    ap.add_argument("--dirs", nargs="*", default=[], help="staging folders, for example batches/staging/thailand")
    ap.add_argument("--export-csv", default=None, help="fresh LNG export (default scripts/gem_export.csv)")


def _build_argv(args, data_path):
    if not args.dirs:
        raise SystemExit("name at least one staging folder with --dirs (or pass --no-build with --data)")
    build = ["--out", str(data_path), "--dirs", *args.dirs]
    if args.export_csv:
        build += ["--export-csv", args.export_csv]
    return build


def _where(led):
    where = (f"the decision store (log tab, as {led.reviewer_email}) and then each staging dir's review_log.jsonl"
             if led else "each staging dir's review_log.jsonl ONLY (--no-store)")
    return f"decisions write to {where}; the GEM database is never touched"


def main(argv=None):
    """The shared command line (review_core.server.main) with the terminals dataset arguments."""
    return core.main(
        argv, description=__doc__.split("\n\n")[0], port=8768, add_args=_add_args, build_argv=_build_argv,
        build_data=review_data.main, make_server=make_server, pull=pull, ledger=ledger,
        make_app=lambda data_path, reviewer, build, led: App(data_path, reviewer, ledger=led),
        data_default=paths.work_dir() / "review_data.json", git_root=ROOT, where=_where,
        no_store_note="decisions go to the staging-dir sidecars ONLY and will not be in the decision store (dev/tests only)",
        auth_hint="or --no-store for dev/tests")


if __name__ == "__main__":
    main()
