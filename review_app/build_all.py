"""
Rebuild every review page listed in artifacts.json from the shared interface in ../gem-review-app (review_core/web plus trackers/lng_terminals/web), and say which published pages are out of date.

    python3 review_app/build_all.py --check                  # fresh or stale, and why; exit 1 if any page is not fresh
    python3 review_app/build_all.py                          # rebuild all pages into work/
    python3 review_app/build_all.py --only NAME [--no-pull]  # rebuild one
    python3 review_app/build_all.py --mark-published NAME    # after republishing: record what was published

The command line is shared with the other trackers (review_core/pages.py).
"""
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import build_static  # noqa: E402
import paths  # noqa: E402
import review_records as rr  # noqa: E402
import store  # noqa: E402
from review_core import assets as core_assets  # noqa: E402
from review_core import pages  # noqa: E402

EXPORT = ROOT / "scripts" / "gem_export.csv"
NO_URL = "(not yet published)"
_MEMO = pages.FileCache()        # for this process, when no saved cache is passed in
REGISTRY = HERE / "artifacts.json"
LAST_BUILD = ROOT / pages.LAST_BUILD


def sha_cached(path, cache=None):
    """pages.sha_file, remembered by path, size and modification time (in `cache`, else for this process): the export is large and the hook asks once per page."""
    return pages.sha_file(path, cache or _MEMO)


def pictures_file(name):
    """The picture list build_page writes for page `name` (unstamped, so the stale check finds the last build's)."""
    return paths.work_dir() / f"lng_terminals_review_{name}.assets.json"


def _extra(entry, cache=None):
    out = {"export": sha_cached(EXPORT, cache)}
    up = sorted((sha, v["url"]) for sha, per in core_assets.load_manifest(build_static.ASSETS).items()
                for art, v in per.items() if art == entry.get("url"))
    if up:      # a recorded upload changes the page (its picture urls); pages with none keep their old parts
        out["assets"] = hashlib.sha256(json.dumps(up).encode()).hexdigest()
    return out


def _assets(entry):
    """The map pictures the last build of this page showed (build_page writes pictures_file)."""
    f = pictures_file(entry["name"])
    return json.loads(f.read_text(encoding="utf-8")).get("shown", []) if f.is_file() else []


def _staged(d):
    """The staged files a page is built from, by path within the scope folder (a regional batch keeps them in _build/)."""
    d = Path(d)
    return sorted(p.relative_to(d).as_posix() for p in rr.staged_dir(d).glob("*.json") if p.name.startswith("staged_") or p.name in ("fsru_sync.json", "captive_gogpt_candidates.json"))


def adapter(cache=None):
    return pages.PageAdapter(
        root=ROOT,
        resolve_dirs=lambda e: [ROOT / d for d in e.get("dirs", [])],
        staged_files=_staged,
        decision_files=("review_log.jsonl",),
        extra_inputs=lambda e: _extra(e, cache),
        assets=_assets, asset_manifest=build_static.ASSETS,
        builder_files=("review_app/review_data.py", "review_app/build_static.py", "review_app/store.py",
                       "review_app/geo.py", "scripts/review_records.py"),
        cache=cache)


def reports():
    return pages.check(pages.load_entries(REGISTRY), adapter(), store.CONFIG)


def main(argv=None):
    state = {"stamp": datetime.now(store.ET).strftime("%Y%m%d_%H%M")}

    def pull(args):
        state["cfg"] = build_static.pull.config()
        build_static.pull_first(state["cfg"], args.no_pull)

    def build_page(pg, args):
        dirs = [ROOT / d for d in pg.get("dirs", [])]
        html, data, pictures = build_static.build(dirs, pg.get("reviewer", ""), str(EXPORT) if EXPORT.exists() else None,
                                                  pg.get("title"), cfg=state.get("cfg"), artifact=pg.get("url") or "",
                                                  sandbox=bool(pg.get("sandbox")))
        out = paths.work_dir() / f"lng_terminals_review_{pg['name']}_{state['stamp']}_ET.html"
        out.write_text(html, encoding="utf-8")
        build_static.write_pictures(pictures_file(pg["name"]), pictures)
        if pictures["missing"]:
            print(f"{pg['name']}: {build_static.pictures_note(pictures)}", file=sys.stderr)
        return out, data.get("built") or datetime.now(store.ET).isoformat(timespec="seconds")

    cache = pages.FileCache(paths.work_dir() / pages.CACHE)
    return pages.cli(adapter(cache), REGISTRY, build_page, argv, config=store.CONFIG, last_build=LAST_BUILD,
                     work=paths.work_dir(), description=__doc__.split("\n\n")[0], pull=pull,
                     columns=(("reviewer", lambda p: p.get("reviewer", "")), ("url", lambda p: p.get("url") or NO_URL)))


if __name__ == "__main__":
    main()
