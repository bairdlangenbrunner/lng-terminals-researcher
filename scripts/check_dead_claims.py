"""Open every link a staging folder declares dead, and list the ones that still load.

A record's `dropped_urls_dead` tells the reviewer a citation can go. If the page is in fact
live, a good source is lost. Run this before assembling a batch (Update SOP 7.2a).

Usage, from the repo root:
    python scripts/check_dead_claims.py batches/staging/<folder> [<folder> ...]

Exit code 1 when a link declared dead loads, or answers with a robot check.
"""
import collections
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent


def verdict(status, url, final):
    """gone | loads | blocked, from the last status code and the address the link ended at."""
    if status in ("401", "403", "429"):
        return "blocked"
    if not status.startswith("2"):
        return "gone"
    path = urlsplit(final or url).path.strip("/")
    if urlsplit(url).path.strip("/") and not path:
        return "gone"                      # sent to the home page
    return "loads"


def probe(url):
    out = subprocess.run([sys.executable, str(HERE / "fetch.py"), url.rstrip(","), "--head", "300"], capture_output=True, text=True).stdout

    def field(k):
        m = re.search(rf"^{k}: *(.*)$", out, re.M)
        return m.group(1).strip() if m else ""
    status, title, final = (field("status").split() or [""])[0], field("title"), field("final url")
    v = verdict(status, url, final)
    if v == "loads" and re.search(r"not found|\b404\b|does not exist", title, re.I):
        v = "gone"
    return url, v, status, title, final


def main(argv=None):
    folders = [Path(x) for x in (argv if argv is not None else sys.argv[1:])]
    if not folders:
        sys.exit(__doc__)
    claims = collections.defaultdict(list)
    for d in folders:
        if not d.is_dir():
            sys.exit(f"no such folder: {d}")
        for f in sorted(d.glob("*.updates.json")):
            for r in json.loads(f.read_text(encoding="utf-8")):
                for u in r.get("dropped_urls_dead") or []:
                    claims[u].append(f"{f.name.split('.')[0]}: {r.get('terminal_name')} / {r.get('field_name')}")
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(probe, claims))
    alive = [r for r in rows if r[1] != "gone"]
    for url, v, status, title, final in alive:
        print(f"{v} ({status}) {url}\n    title: {title[:90]}\n    ends at: {final or url}")
        for where in claims[url]:
            print(f"    - {where}")
    print(f"{len(rows)} links declared dead: {len(rows) - len(alive)} gone, {sum(r[1] == 'loads' for r in alive)} load, {sum(r[1] == 'blocked' for r in alive)} refuse robots.")
    return 1 if alive else 0


if __name__ == "__main__":
    sys.exit(main())
