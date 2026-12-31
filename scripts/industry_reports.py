#!/usr/bin/env python3
"""
industry_reports.py — What the GIIGNL and IGU reports in data/ say about one country.

Reads every edition on disk and writes the passages that name the country, or one
of its terminals or vessels in the export, with the page number and the edition's
citation link. The country agent answers for each report on each live terminal
(sweep_coverage.py --industry checks the answers).

Usage: python scripts/industry_reports.py --dir batches/staging/<scope> --country Pakistan [--country ...]
Writes <dir>/_industry/<slug>.json. Page numbers are PDF pages: read a whole page
with  pdftotext -layout -f N -l N "data/<file>" -
"""
import argparse
import csv
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GENERIC = {"lng", "fsru", "flng", "terminal", "port", "project", "floating", "import", "export", "gas", "the", "of", "and", "phase", "offshore", "onshore", "land-based"}
CONTEXT = (4, 7)      # lines kept before and after a hit


def editions(data=None):
    """[{report, edition, file, url}] for each report PDF in data/, newest first. The citation links are the table in data/README.md."""
    data = data or ROOT / "data"
    readme = (data / "README.md").read_text(encoding="utf-8")
    links = {(m[1] or "GIIGNL", m[2]): m[3] for m in re.finditer(r"^\|\s*(IGU|GIIGNL)?\s*(20\d\d)\s*\|\s*`(https?://[^`]+)`", readme, re.M)}
    out = []
    for p in sorted(data.glob("*.pdf")):
        m = re.search(r"(IGU|GIIGNL).*?(20\d\d)", p.name)
        if m:
            out.append({"report": m[1], "edition": m[2], "file": p.name, "url": links.get((m[1], m[2]), "")})
    return sorted(out, key=lambda e: (-int(e["edition"]), e["report"]))


def terms(country, rows):
    """The country, plus terminal and vessel names distinctive enough to search for."""
    out = [country]
    for r in rows:
        for n in re.split(r"[,;]", r["TerminalName"] + "," + r.get("OtherNames", "") + "," + r.get("FloatingVesselName", "")):
            words = [w for w in re.split(r"[^\w-]+", n) if w and w.lower() not in GENERIC and not w.isdigit()]
            if words and len(" ".join(words)) > 4:
                out.append(" ".join(words))
    return list(dict.fromkeys(out))


def passages(text, words):
    pats = [re.compile(r"(?<!\w)" + r"\W+".join(map(re.escape, w.split())) + r"(?!\w)", re.I) for w in words]
    out = []
    for n, page in enumerate(text.split("\f"), 1):
        lines, keep, hit = page.split("\n"), set(), []
        for i, ln in enumerate(lines):
            found = [w for w, p in zip(words, pats) if p.search(ln)]
            if found:
                hit += found
                keep |= set(range(max(0, i - CONTEXT[0]), min(len(lines), i + CONTEXT[1])))
        if hit:
            out.append({"page": n, "named": list(dict.fromkeys(hit)), "text": "\n".join(re.sub(r" {3,}", "   ", lines[i]).strip() for i in sorted(keep) if lines[i].strip())})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--country", action="append", required=True)
    ap.add_argument("--export", type=Path, default=ROOT / "scripts" / "gem_export.csv")
    a = ap.parse_args(argv)
    with open(a.export, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    eds = editions()
    texts = {e["file"]: subprocess.run(["pdftotext", "-layout", str(ROOT / "data" / e["file"]), "-"], capture_output=True, text=True, errors="replace", check=True).stdout for e in eds}
    (a.dir / "_industry").mkdir(parents=True, exist_ok=True)
    for c in a.country:
        words = terms(c, [r for r in rows if r["Country/Area"] == c])
        reps = [{**e, "passages": passages(texts[e["file"]], words)} for e in eds]
        slug = c.lower().replace(" ", "-")
        (a.dir / "_industry" / f"{slug}.json").write_text(json.dumps({"country": c, "searched_for": words, "reports": reps}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(slug, " ".join(f"{e['report']}{e['edition']}:{','.join(str(p['page']) for p in e['passages']) or '-'}" for e in reps))


if __name__ == "__main__":
    main()
