# 2026-10-19 pre-release QC run

Plan: run the release pass in QC SOP §4.2 on a fresh export, skip link-rot, delegate the spot-check to Haiku agents, end with the memo and a fix-round worklist, then stop for a decision.

Status: memo and worklist issued. The gate is NOT CLEAR. The Update batch has not been built.

## What ran

- Fresh pull at 14:28 ET as the freeze export, saved as `data/gem_export_20261019_1428_ET.csv`. No earlier snapshot existed, so the gate ran without a previous-export delta.
- Validation report, completeness sweep, stale sweep, duplicate index, coordinate check and release gate. Outputs are in `batches/staging/qc-20261019_1428_ET/`.
- Link-rot sweep skipped on request. Last scan 2026-08-26.
- Spot-check: 30 units in 12 strata, one Haiku agent per stratum, 132 cells.
- Post-apply check: nothing to check, no batch since 2026-09-10.

## Outcome

- Gate: 77 HIGH, 299 MED, 168 LOW, none allowlisted.
- Validation: 175 fix, 15 person, 2 cleared, on 59 terminals.
- Spot-check: 85 supported, 31 unsupported, 3 stale, 12 unchecked, 1 no reference. The unsupported rate is 23%, over the 10% pause threshold. 19 of the 34 unsupported or stale cells are citation-only problems. 15 are value problems. (Regraded 2026-10-19: a planned start year that has passed only means delay, so it is no longer graded stale. Bar LNG moved to supported; Porto Torres and Paldiski start years became citation problems. The stale sweep's slipped-start flag was removed the same day.)
- Worklist: 116 terminals, saved as `fix_round_worklist.json` in the qc staging dir.

Re-run at 16:04 ET after the unit fixes and the export fix: 44 HIGH (41 abarrelfull, 3 missing cost years), 298 MED, 177 LOW. Validation: 168 fix, 15 person, 2 cleared, on 52 terminals.

## Lessons

- The URL verifier gave false passes on short tokens ("2027" matched a menu id, "100%" matched CSS or a penalty clause, "Snam" matched unrelated text). Owner "100%" cells in particular cannot be confirmed by token match.
- Haiku agents report honestly when pages are blocked, but they cannot grade bot-blocked refs. 12 cells stayed unchecked.
- The sweep scripts write to `scripts/work/` when run from `scripts/`. Pass an explicit output path or run from the repo root.
- Our gem-db-ops export read the status_timeline table, but the editor and website read the cached timeline in unitJSON. 24 proposed rows had old substatus values only in the table, which blanked Suizhong's Status and about 23 ProposalYear cells. The export now reads the cached copy and prints the disagreeing rows. A developer cleanup is in Asana. Lesson: when the export and the website disagree, check which copy each one reads before blaming the data.
- Resolved: the user ruled PlannedStopYear has no ceiling (any citeable year is ok); gate and SOP updated.

## Next

Wait for the user's decision on the fix round. Then build the standard Update batch `prerelease-20261019`, apply, re-pull, and re-run `validation_report.py` and `release_gate.py --strict`.
