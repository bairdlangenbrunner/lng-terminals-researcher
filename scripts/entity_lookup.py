"""
Look up entities in the GEM entity system to avoid creating duplicates.

Per Update SOP §8 and Discovery SOP §9: the GEM entity system is shared
across all trackers. Creating a duplicate entity is real cleanup work for
the Ownership Team. Always run this before staging a new entity.

Three lookup modes:
  - Local: scan the current GEM export for the entity in existing rows
           (catches entities that already appear as Owner/Operator/Parent
           in some existing terminal)
  - Postgres (--pg): scan the entity table (`company`) in the read-only Postgres for the
           entity by name/abbreviation. This is the AUTHORITATIVE check — it
           sees the whole entity system, including entities not linked to any
           terminal in the local export, and entities belonging to other GEM
           trackers entirely. This is the authoritative check. The old --remote web check was removed 2026-10-08 (it put live session cookies on the curl command line).
  - Remote: query the GEM web UI entity search endpoint (same coverage as
            --pg in principle, but see the caveat below)

CAVEATS. The old --remote web-endpoint check (removed 2026-10-08) was heuristic,
usually skipped because its host variable was unset, and twice returned a false
no-match for an entity that demonstrably exists (Mitsubishi 2026-07-14, Vietnam
2026-07-02). So `--pg` is the check to trust when the local scan misses;
a `skipped_no_db_url` or `pg_lookup_failed` result is never sufficient grounds to
stage a new entity. Both were the proximate cause of two near-duplicates caught at the
merge-time QC gate of the 2026-08-11 gregor-lac sweep (XRG, which already existed
as 100002018879; and Barbados National Energy Company, which already existed
under its former name BNOCL as 100002005362).

WHY --country DOES NOT FILTER MATCHES (lesson from a real duplicate, 2026-06-24):
GEM entities are SHARED across all trackers and across countries — the developer
of a new terminal in one country very often already appears on a project in
another. `entity_lookup.py "LNG Alliance" --country Singapore` once returned
not_found because LNG Alliance only appeared on an India terminal, and the entity
got wrongly staged as new — a duplicate. So `--country` NEVER hides a match: the
local scan ALWAYS walks every row, reports the entity as `found` if it exists
ANYWHERE, and uses --country only to ANNOTATE which matches are in-country vs.
elsewhere (with a loud cross_country_warning when the only matches are elsewhere).
Before staging any new entity, run this BARE (no --country) and with --pg.

Usage:
    python entity_lookup.py "TotalEnergies"                 # the check to trust
    python entity_lookup.py "TotalEnergies" --pg            # authoritative: read-only Postgres
    python entity_lookup.py "TotalEnergies" --country "France"  # annotate only, never filters
"""
import argparse
import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import paths  # GEM DB engine + sibling-repo resolution
from normalize import normalize_entity, normalize_country
from colmap import load_colmap as _load_colmap




DEFAULT_CSV = "./gem_export.csv"

def lookup_local(name, country=None, csv_path=DEFAULT_CSV):
    """Search the GEM CSV for the entity across Owner/Operator/Parent/Vessel* fields.

    ALWAYS scans every row regardless of `country`. The entity is reported as
    `found` if it exists ANYWHERE in the export; `country` only annotates which
    matches are in that country vs. elsewhere. This is deliberate: a `--country`
    filter that skipped other-country rows once produced a false `not_found` and a
    duplicate entity (see module docstring). `--country` must never gate a match.

    Returns dict with:
      - canonical_name: normalize_entity(name)
      - distinct_terminal_ids: deduplicated terminal IDs where this entity appears
        (across ALL countries)
      - matched_countries: normalized countries where the entity appears
      - in_filter_country / other_country_matches / cross_country_warning:
        country-annotation fields, populated only when `country` is given
      - parent_entity_ids_seen: if entity appears as Owner with a Parent ID, those IDs
    """
    canonical = normalize_entity(name)
    country_norm = normalize_country(country) if country else None

    colmap = _load_colmap(csv_path)
    fields_to_search = ["owner", "parent", "operator", "vessel_owner",
                        "vessel_parent", "vessel_operator"]
    field_indices = {f: colmap.get(f) for f in fields_to_search if colmap.get(f) is not None}

    ci_tid = colmap["terminal_id"]
    ci_country = colmap["country"]
    ci_parent_id = colmap.get("parent_entity_id")

    field_match_counts = Counter()
    terminal_matches = set()
    raw_variants = Counter()
    parent_entity_ids = set()
    matched_countries = set()           # normalized countries where the entity appears
    in_filter_tids = set()              # matches inside the --country filter
    other_country_tids = set()          # matches in any OTHER country
    other_countries = set()

    with open(csv_path, encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if len(row) < colmap["_total_columns"]:
                continue
            # NB: NO country-based `continue` here — every row is always scanned.
            row_country = row[ci_country]
            row_country_norm = normalize_country(row_country)
            row_tid = row[ci_tid]

            for field, idx in field_indices.items():
                val = row[idx]
                if not val:
                    continue
                # Split on commas — owner field may be JV with multiple names
                for part in val.split(","):
                    part = part.strip()
                    if "%" in part:
                        part = part.rsplit("(", 1)[0].rsplit(" ", 1)[0].strip()
                    if normalize_entity(part) == canonical:
                        field_match_counts[field] += 1
                        raw_variants[part] += 1
                        terminal_matches.add(row_tid)
                        if row_country_norm:
                            matched_countries.add(row_country_norm)
                        # Country annotation (filter never hides — only labels).
                        if country_norm is not None:
                            if row_country_norm == country_norm:
                                in_filter_tids.add(row_tid)
                            else:
                                other_country_tids.add(row_tid)
                                if row_country:
                                    other_countries.add(row_country.strip())
                        # If this is the Owner field and there's a Parent Entity ID, capture it
                        if field == "owner" and ci_parent_id is not None:
                            pid = row[ci_parent_id].strip()
                            if pid:
                                parent_entity_ids.add(pid)

    found = bool(field_match_counts)
    out = {
        "query": name,
        "canonical_name": canonical,
        "country_filter": country,
        "country_filter_norm": country_norm,
        "field_match_counts": dict(field_match_counts),
        "raw_variants_seen": dict(raw_variants),
        "distinct_terminal_count": len(terminal_matches),
        "distinct_terminal_ids": sorted(terminal_matches),
        "matched_countries": sorted(matched_countries),
        "parent_entity_ids_seen": sorted(parent_entity_ids),
        "result": "found" if found else "not_found_in_local_data",
    }
    if country_norm is not None:
        out["in_filter_country"] = bool(in_filter_tids)
        out["other_country_matches"] = {
            "terminal_ids": sorted(other_country_tids),
            "countries": sorted(other_countries),
        }
        # The exact trap that produced a duplicate: found, but ONLY in other countries.
        if found and not in_filter_tids:
            out["cross_country_warning"] = (
                f"Entity FOUND, but only on terminals OUTSIDE --country {country!r} "
                f"(in {sorted(other_countries)}). This is an EXISTING GEM entity — "
                f"reuse its ID, do NOT stage as new. The --country filter would have "
                f"hidden this; it never does."
            )
    return out


def lookup_pg(name, db_url=None):
    """Authoritative entity check against `company`, GEM's entity table, in the read-only Postgres.

    Never read `entity_history` for this: an entity gets a row there only once it
    is edited after creation, so nearly half of all entities have none (RadiusDC,
    2026-12-24). It looks for `name` as a case-insensitive substring anywhere in the entityJSON,
    so an abbreviation-only or former-name hit still surfaces. Returns every hit
    with its entity_id — a match ANYWHERE means reuse, never create.

    Entities are frequently RENAMED (BNOCL -> Barbados National Energy Company),
    so a no-match on the current name is not proof of absence: try the former
    name, the abbreviation, and the parent's name too before staging as new.
    """
    db_url = db_url or os.environ.get(paths.DB_ENV_VAR, "")
    if not db_url:
        return {"result": "skipped_no_db_url",
                "_warning": f"Set {paths.DB_ENV_VAR} for the Postgres entity check"}
    # The engine comes from ../gem-db-ops via paths.py (read-only session guard +
    # statement timeout) rather than a bare psycopg2.connect. paths.get_engine()
    # exits if that repo or sqlalchemy is missing, but a missing dependency is a
    # SKIP here, never a not-found — so it's caught and reported, per the
    # module contract above.
    try:
        from sqlalchemy import text
        engine = paths.get_engine()
    except SystemExit as e:
        return {"result": "skipped_no_db_engine", "_warning": str(e)}
    except ImportError as e:
        return {"result": "skipped_no_sqlalchemy", "_warning": str(e)}
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("""
                select c.id, c."entityJSON", c.name, c.abbreviation, c.deleted, c."mergedInto"
                from company c
                where c."entityJSON"::text ilike :pattern
                   or c.name ilike :pattern or c.abbreviation ilike :pattern
                """),
                {"pattern": f"%{name}%"},
            ).fetchall()
    except Exception as e:  # unreachable DB is an escalation, not a not-found
        return {"result": "pg_lookup_failed", "_warning": str(e)}

    matches = []
    for eid, blob, cname, cabbr, deleted, merged in rows:
        d = blob if isinstance(blob, dict) else json.loads(blob or "{}")
        nm = str(cname or d.get("name") or "")
        matches.append({
            "entity_id": eid,
            "name": nm,
            "abbreviation": cabbr or d.get("abbreviation"),
            # GEM soft-deletes by renaming; such a hit is NOT a reusable entity
            "to_be_deleted": bool(deleted) or merged is not None or "TO BE DELETED" in nm.upper(),
            "merged_into": merged,
        })
    live = [m for m in matches if not m["to_be_deleted"]]
    # An ilike on the whole entityJSON also hits incidental substrings elsewhere in
    # the blob (a short query like "XRG" matches unrelated entities), so split out
    # the name/abbreviation hits — those are the ones that decide reuse-vs-create.
    q = name.strip().lower()
    for m in matches:
        m["name_or_abbr_match"] = (q in str(m["name"]).lower()
                                   or q in str(m["abbreviation"] or "").lower())
    named_live = [m for m in live if m["name_or_abbr_match"]]
    return {
        "result": ("found_pg" if named_live else
                   "found_pg_incidental_only" if live else
                   "only_to_be_deleted" if matches else "no_pg_match"),
        "query": name,
        "match_count": len(matches),
        "name_or_abbr_match_count": len(named_live),
        "matches": sorted(matches, key=lambda m: (m["to_be_deleted"],
                                                  not m["name_or_abbr_match"], m["name"])),
        "_note": ("Reuse an existing entity_id above; do NOT create a new entity."
                  if named_live else
                  "Matches came from incidental substrings in the entity blob, NOT from any "
                  "entity name or abbreviation — read them before concluding either way."
                  if live else
                  "No live entity matched. Entities get RENAMED — before staging as new, "
                  "re-run on the abbreviation, any former name, and the parent company."),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("name", help="Entity name to look up (e.g. 'TotalEnergies')")
    p.add_argument("--country",
                   help="ANNOTATE matches by in-/out-of-country only; NEVER filters them "
                        "out (entities are shared across countries). Run BARE before staging.")
    p.add_argument("--csv", default=DEFAULT_CSV, help="GEM export CSV path")
    p.add_argument("--pg", action="store_true",
                   help="Also query the entity table (company) in the read-only Postgres (GEM_READONLY_DB_URL). "
                        "AUTHORITATIVE; run it before staging any new entity.")
    args = p.parse_args()

    local_result = lookup_local(args.name, country=args.country, csv_path=args.csv)
    print(json.dumps(local_result, indent=2))

    if local_result["result"] == "found":
        warn = local_result.get("cross_country_warning")
        if warn:
            print(f"\n  ⚠ {warn}", file=sys.stderr)
        else:
            print(f"\n  → Entity '{args.name}' (canonical: '{local_result['canonical_name']}') "
                  f"appears in {local_result['distinct_terminal_count']} terminals "
                  f"({', '.join(local_result['matched_countries']) or 'unknown country'}). "
                  f"Reuse existing entity ID; do NOT create a new one.", file=sys.stderr)
    elif args.pg:
        if args.pg:
            print("\n  Local lookup found nothing; querying the read-only Postgres...",
                  file=sys.stderr)
            pg_result = lookup_pg(args.name)
            print(json.dumps(pg_result, indent=2))
            if pg_result["result"] == "found_pg":
                print(f"\n  → Entity '{args.name}' EXISTS in the entity system "
                      f"({pg_result['match_count']} match(es)). Reuse the entity_id; "
                      f"do NOT stage it as new.", file=sys.stderr)
            elif pg_result["result"] in ("skipped_no_db_url", "skipped_no_db_engine",
                                        "skipped_no_sqlalchemy", "pg_lookup_failed"):
                print(f"\n  ⚠ The Postgres check did not RUN ({pg_result['result']}) — that is "
                      f"not a not-found. Do not stage a new entity on this basis; escalate.",
                      file=sys.stderr)
    else:
        print(f"\n  Local lookup found nothing. Before staging as new, RE-RUN WITH --pg "
              f"to query the entity system (and confirm you ran this BARE, without --country, "
              f"which would not have hidden a match but is the check to trust). Only then add "
              f"as a new entity (entity_additions sheet in batch xlsx).",
              file=sys.stderr)

    if args.country and local_result["result"] == "not_found_in_local_data":
        # Defensive nudge: a not_found under --country is exactly when the old bug bit.
        print(f"\n  NOTE: --country was set. This scan ignored it for matching (it can't hide "
              f"a match), so not_found here means not_found anywhere in the local export.",
              file=sys.stderr)


if __name__ == "__main__":
    main()
