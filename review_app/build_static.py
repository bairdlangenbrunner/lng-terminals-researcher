"""
Build the review page as one html file, to publish as a claude.ai artifact.

    python3 review_app/build_static.py --dirs batches/staging/thailand --reviewer "Full Name" [--no-pull] [--export-csv PATH] [--artifact URL]

It first pulls the decision store into the local logs (--no-pull skips that). The shared builder in ../gem-review-app (review_core/build_static.py) puts the shared page, the terminals extension and the dataset into one file. On the published page every call is saved to the artifact's own database; opened from disk the calls stay in the browser and "download decisions" hands them over as a file. Either way review_app/import_log.py brings them back.

Default output: work/lng_terminals_review_<batches>_<YYYYMMDD>_<HHMM>_ET.html, never overwritten. Georeference overlays are artifact uploads: <page>.assets.json lists the ones the page shows and the ones still to upload; record the uploads in review_app/assets.json with map_assets.py and build again.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import paths  # noqa: E402
import pull  # noqa: E402
import review_data  # noqa: E402
import store  # noqa: E402
from review_core import assets as core_assets  # noqa: E402
from review_core import build_static as core  # noqa: E402

ASSETS = HERE / "assets.json"        # the map pictures uploaded to each page (review_core/assets.py; map_assets.py writes it)


def ledger_url(cfg=None):
    """The decision store spreadsheet's link, for the page's "push to log" tip ('' when none is configured)."""
    cfg = pull.config() if cfg is None else cfg
    sid = (cfg or {}).get("store_sheet_id") or ""
    return f"https://docs.google.com/spreadsheets/d/{sid}/edit" if sid else ""


def pull_first(cfg, skip=False, puller=None):
    """Bring the decision store's calls into the local logs before a build, so the page is not built behind the store.
    A failed pull (no network, expired login) warns and the build goes on from the logs as they are. -> True when it pulled."""
    if skip:
        return False
    try:
        res = (puller or pull.pull)(cfg)
    except pull.GwsError as e:
        print(f"warning: pull failed, building from the local logs as they are: {e}", file=sys.stderr)
        return False
    print(pull.report(res), file=sys.stderr)
    return True


def render(data, reviewer, title=None, cfg=None, reviewer_name="", sandbox=False):
    """The page as one html string, from the shared builder with the terminals config. `reviewer` is the initials; `reviewer_name` the full name the copy for Chrome text uses.
    A sandbox (testing) page gets no link to the decision store and no list of logged calls."""
    if sandbox:
        return core.render(data, reviewer, store.CONFIG, title=title, ledger_url="", root=None, reviewer_name=reviewer_name, sandbox=True)
    return core.render(data, reviewer, store.CONFIG, title=title, ledger_url=ledger_url(cfg), root=store.ROOT, reviewer_name=reviewer_name)


def build(dirs, reviewer, export_csv=None, title=None, cfg=None, artifact="", sandbox=False):
    """-> (html, data, pictures). pictures is {"artifact", "shown", "missing"}: the map pictures the page shows (asset names)
    and the ones page `artifact` has not uploaded yet; the urls of the uploaded ones are filled into the data from ASSETS.
    sandbox=True builds a testing page: the real calls are laid over it like any page (so it shows what reviewers have decided), but every call made on it carries `sandbox`, which import_log.py refuses."""
    data = review_data.build(dirs, export_csv)
    store.overlay(data, {label: Path(d) for label, d in zip(data["dirs"], dirs)})
    shown = list(dict.fromkeys(i["asset"] for i in core_assets.images_in(data)))
    missing = core_assets.fill_urls(data, core_assets.load_manifest(ASSETS), artifact) if shown else []
    return render(data, store.initials(reviewer), title, cfg, reviewer_name=reviewer, sandbox=sandbox), data, {"artifact": artifact, "shown": shown, "missing": missing}


def write_pictures(path, pictures):
    """Write the picture list of a build ({artifact, shown, missing} asset names) to `path`; build_all.py reads `shown` for the stale check."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pictures, indent=1) + "\n", encoding="utf-8")
    return path


def pictures_note(pictures):
    """One line on the build's map pictures, or '' when the page shows none."""
    if not pictures["shown"]:
        return ""
    return (f"{len(pictures['shown'])} map pictures, {len(pictures['missing'])} not uploaded for "
            f"{pictures['artifact'] or 'any page (no --artifact)'}; list: build_all.py --assets <page>")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--no-pull", action="store_true", help="skip the pull from the decision store; build from the local logs as they are")
    ap.add_argument("--dirs", nargs="+", required=True, help="staging folders, for example batches/staging/thailand")
    ap.add_argument("--reviewer", required=True, help="who will review; recorded by initials")
    ap.add_argument("--export-csv", default=None, help="fresh LNG export (default scripts/gem_export.csv)")
    ap.add_argument("--out", default=None, help="output html (default work/lng_terminals_review_<batches>_<stamp>_ET.html)")
    ap.add_argument("--config", default=None, help="store config (default review_app/google.json): the log link on the page")
    ap.add_argument("--artifact", default="", help="the artifact url the page goes to: fills the map pictures' urls from review_app/assets.json")
    args = ap.parse_args(argv)
    dirs = [Path(d) for d in args.dirs]
    cfg = pull.config(args.config)
    pull_first(cfg, args.no_pull)
    html, data, pictures = build(dirs, args.reviewer, args.export_csv, cfg=cfg, artifact=args.artifact)
    if args.out:
        out = Path(args.out)
    else:
        stamp = datetime.now(store.ET).strftime("%Y%m%d_%H%M")
        slug = "+".join(Path(d).name for d in dirs)
        out = paths.work_dir() / f"lng_terminals_review_{slug}_{stamp}_ET.html"
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}; pass a new --out or wait a minute for a fresh stamp")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    write_pictures(out.with_name(out.stem + ".assets.json"), pictures)
    nl = sum(len(p["lines"]) for p in data["terminals"])
    ni = sum(len(p["items"]) for p in data["terminals"])
    print(f"wrote {out} ({out.stat().st_size // 1024} KB: {len(data['terminals'])} terminals, {nl} changes, "
          f"{ni} questions and notes, reviewer {store.initials(args.reviewer)})")
    if pictures_note(pictures):
        print("  " + pictures_note(pictures))
    print("publish it as a claude.ai artifact from the work profile (review_app/README.md), or send the file; "
          "the calls come back through: python review_app/import_log.py <file> --reviewer EMAIL")
    return out


if __name__ == "__main__":
    main()
