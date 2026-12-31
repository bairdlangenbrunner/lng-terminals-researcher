# LNG Terminals Triage SOP

Last revised: 2026-06 (rev 2, QC signals + tier-named options)

Operational rules for deciding what to work on in a given batch. Triage runs first in any quarterly cycle and feeds scope decisions into Update, Discovery, and Reconciliation batches.

Triage's output is a **memo** (markdown, not xlsx) recommending batch composition. The user makes the final scoping decision; triage informs but doesn't decide. This is intentionally the lightest of the four SOPs — most decisions live with the user.

## §1 When to run this SOP

Trigger conditions:
- Start of a quarterly cycle ("plan Q3", "what should we work on this quarter")
- User asks "what's stale", "where are the gaps", "what hasn't been touched"
- Before a long break (vacation, project pause) — to capture the state and any urgent items
- After a major industry event (FID wave, sanctions change, GIIGNL release) where the next batch should react to it
- Whenever the user is unsure what the right batch composition is

Triage is NOT a precondition for every batch. Routine user requests like "fill blank Capacity refs for the EU rows" don't need triage first — they specify scope directly. Triage is for the open-ended "what next?" cases.

## §2 What triage produces

A single markdown memo with six sections:

1. **Stale-sweep summary** — counts and notable patterns from `stale_sweep.py`, including the `dev_pipeline` worklist size
2. **Recent activity scan** — countries with notable news in the last quarter that may need attention
3. **Reconciliation backlog** — any unprocessed findings from prior reconciliation batches
4. **GIIGNL/IGU report status** — whether a fresh annual report has dropped since the last reconciliation
5. **QC status** — date of the last QC memo, size of the open `qa_review` backlog, any known link-rot debt (§3.6)
6. **Recommended batch composition** — 3-5 specific options the user can pick from, each scoped concretely and (for Update options) naming the tier

The memo gets saved to `../batches/triage_<YYYYMMDD>_<HHMM>_ET.md` and presented to the user. No xlsx is produced by triage itself.

## §3 Triage inputs

Triage pulls signals from six sources, in order:

### §3.1 Stale-sweep results

`python stale_sweep.py` (writes `work/stale_sweep.json`) produces a flagged-units list per `docs/reference/lifecycle_rules.md`:

- `proposed` / `construction` / `idled` / `mothballed` units with no project updates for 2 years → candidates for `inferred shelved`
- `shelved` units (confirmed or `inferred 2 y`) with no updates for 2 more years → candidates for `inferred cancelled`
- `operating` units with `LastUpdated > 18 months` → due for routine refresh (lower priority)

A planned start year in the past is not a flag (ruling 2026-10-19). The status timeline keeps every planned and actual entry, so a planned date that came and went just means the project is delayed; the dormancy rules above decide whether it is still alive.

The output also carries the `dev_pipeline` block — EVERY proposed/construction/shelved unit, annotated `recently_updated` (≤3 months) — which is exactly the standard-tier Update worklist (Update SOP §2.1). Its per-country counts size standard-update options directly ("Brazil: 17 pipeline units, 11 due a check").

The triage memo summarizes counts by category and country, and flags concentrations (e.g. "Italy has 8 stale `proposed` units — concentrated enough to scope a single-country update batch").

### §3.2 Recent activity scan

Lightweight scan of the past quarter's LNG news. Not a full discovery sweep — just enough to identify countries/sponsors with notable activity that suggests an Update or Discovery batch should be scoped there.

Sources:
- LNG Prime, Reuters Energy, S&P Global Commodity Insights — last 90 days of headlines
- Major sponsor IR announcements (Cheniere, Venture Global, TotalEnergies, QatarEnergy, etc.) — last quarter
- Regulator activity for top-coverage countries (FERC orders, EU PCI announcements, etc.)

The scan output is a list of countries / sponsors / specific projects with notable activity, with brief notes. NOT a full source roll-up — that's Discovery's job. Triage's role is "here's where activity is happening; consider scoping a batch around it."

Per the carrier project's discovery model, this is essentially a Ring B sweep at the triage level — broad and shallow, to point Discovery at high-yield areas.

### §3.3 Reconciliation backlog

Check for `to_follow_up_on` items from prior reconciliation batches that haven't been processed:
- Look for the most recent reconciliation batch xlsx in `../batches/` (or wherever the user keeps the batch archive)
- Read that edition's `staged_followup_resolutions.json` (Reconciliation SOP §3.8) first — it lists what's already been routed to a subsequent batch — then count only what's left unresolved in the `to_follow_up_on` sheet, rather than re-checking the whole sheet by hand.

If items are unprocessed, triage's recommended composition should include processing them — they're partly pre-done research.

### §3.4 Fresh annual report check

Has GIIGNL (or eventually IGU) published a new edition since the last reconciliation?

- Check project files for any new `GIIGNL*.pdf` or `IGU*.pdf` not previously processed
- Check the GIIGNL website (`giignl.org`) for current edition year
- Check the IGU website (`igu.org/world-lng-report/`) for current edition year

If yes, recommend a reconciliation batch as the first item — it's the most upstream workflow and feeds into Update/Discovery.

### §3.5 User priorities

The five most important inputs are still the user's own — what GEM team commitments are upcoming, what publications need data freshness by what dates, what specific projects or regions are getting external scrutiny.

The triage memo always closes by asking the user to flag any priorities the agent doesn't know about. The recommended batch composition is provisional until the user confirms.

### §3.6 QC signals

If a QC pass (`docs/sops/qc.md`) has run before, fold its outputs into triage:

- **Last QC memo date** — look for the most recent `../batches/qc_*.md`. If it's been a while (a quarter+) or a large batch was applied since, a QC pass is itself a recommendable option in §4.
- **Open `qa_review` backlog** — `qa_review` items from prior batch xlsx files that never got resolved into a follow-up batch (analogous to the reconciliation backlog, §3.3). A large backlog argues for a clean-up standard Update.
- **Link-rot debt** — per-country dead-citation rates from the last `citation_qc.py` run (`work/citation_qc.json`, or the counts quoted in the last QC memo). A country past the QC SOP's >25% dead threshold should surface here as an **exhaustive** Update recommendation.

QC signals are optional inputs — when no QC pass has run recently, the memo's QC-status section just says so.

## §4 The recommended batch composition

For each cycle, propose 3-5 batch options. Each option specifies:

- **Workflow** — Update (name the tier: `standard` or `exhaustive`, Update SOP §2.1/§2.2), Discovery, Reconciliation, QC, or a mix
- **Scope** — specific countries / regions / sponsor / unit list
- **Estimated effort** — light (a few hours), medium (a day), large (multi-day or multi-batch)
- **Why this option** — what triage signals justify it
- **Dependencies** — anything that needs to happen first (e.g. "do reconciliation first if processing GIIGNL backlog")

A typical recommendation set might look like:

```
Option 1 (recommended first): Reconciliation against GIIGNL 2026
  - Workflow: Reconciliation
  - Scope: full GIIGNL diff
  - Effort: medium (1-2 days)
  - Why: GIIGNL 2026 published in June, not yet processed; reconciliation feeds
    candidates into subsequent Update/Discovery batches
  - Dependencies: none

Option 2: Update — Japan terminals (FSRU activity)
  - Workflow: Update (standard tier)
  - Scope: all Japan operating + idled units (51 terminals, ~73 units)
  - Effort: medium (1 day)
  - Why: METI announced 3 FSRU project changes in Q1; activity scan shows
    14 trade press articles on Japanese LNG in last quarter
  - Dependencies: ideally after Option 1 (reconciliation may surface Japan findings)

Option 3: Stale-sweep processing — Italy
  - Workflow: Update (standard tier, stale-driven)
  - Scope: 8 Italy proposed units flagged stale by sweep (>2 years no updates)
  - Effort: light (half day)
  - Why: concentrated stale cluster; processing as a batch is more efficient
    than individual reviews
  - Dependencies: none

Option 4: Discovery — Southeast Asia (catch-up)
  - Workflow: Discovery
  - Scope: Vietnam, Philippines, Thailand, Indonesia
  - Effort: large (multi-day)
  - Why: region last had a discovery sweep 4 quarters ago; activity scan shows
    multiple new project announcements (3 Vietnamese FSRU proposals, Philippines
    LNG round); GEM coverage likely behind
  - Dependencies: none, but consider deferring if reconciliation/update batches
    will consume the cycle's bandwidth

Option 5: Capacity [ref]-fill — global blank-fill batch
  - Workflow: Update (standard tier, [ref]-fill sub-type)
  - Scope: all rows with blank Capacity [ref] AND populated Capacity (1,083 rows)
  - Effort: large (multi-batch)
  - Why: Capacity [ref] is 86% blank globally — highest-yield [ref]-fill target
    from schema analysis; batchable by region
  - Dependencies: none; can be split across multiple cycles

Option 6: QC pass — post-sweep data health
  - Workflow: QC
  - Scope: link-rot sweep (citation_qc.py) over the regions the last applied
    sweep touched + apply_check.py on that batch + ~25-unit accuracy sample
  - Effort: light (half day)
  - Why: a large multi-region sweep was applied since the last QC memo; confirm
    the edits landed and the citation base is still live before the next
    research cycle. Fixes route to a follow-on standard Update.
  - Dependencies: the applied batch xlsx must still be in ../batches/ for
    apply_check.py
```

The user picks one or more options (or proposes something else). Triage doesn't pick for them.

## §5 Workflow (linear)

1. `python pull_gem_db.py` → fresh CSV. Triage needs current data to compute stale flags accurately.
2. `python stale_sweep.py` → `work/stale_sweep.json` (§3.1; includes the `dev_pipeline` block)
3. Activity scan (§3.2) — typically 30-60 minutes of broad search + summarization
4. Reconciliation backlog check (§3.3) — look for prior batch outputs with unprocessed items
5. Fresh report check (§3.4) — search project files + check report publishers' sites
   5a. QC signals check (§3.6) — last QC memo date, qa_review backlog, link-rot debt
6. Draft the triage memo with sections per §2
7. Save to `../batches/triage_<YYYYMMDD>_<HHMM>_ET.md`
8. `present_files` the memo
9. **Stop and ask the user** which option(s) to pursue

Triage doesn't run any other batch's workflow. After the user picks, the chosen Update/Discovery/Reconciliation SOP takes over.

## §6 What triage does NOT do

- **No xlsx output.** Triage produces a memo. The xlsx scaffolding is only invoked by Update/Discovery/Reconciliation batches.
- **No URL verification.** The activity scan cites sources, but triage isn't staging citations for the database — verification happens when the chosen batch's SOP runs.
- **No entity lookups.** Same reason.
- **No source-tier discipline.** The activity scan is allowed to use Tier 3 sources (regional press, conference materials) because triage is about pointing the next batch, not establishing facts.
- **No decisions for the user.** Triage proposes; user decides.

## §7 Hard rules

- **Pull a fresh GEM CSV at the start of every triage run** — stale-sweep accuracy depends on current `LastUpdated` values.
- **Always include a recommendation about reconciliation when a fresh report exists** — easy to forget; reconciliation feeds everything else.
- **Always present the memo and stop** — don't auto-roll into a batch even if one option seems obviously right. The user's confirmation is the gate.
- **No batch outputs from triage** — if the user wants to combine "triage and then immediately do option 2," that's a two-batch sequence, not a single batch.

## §8 Pause-and-ask triggers

Triage is itself a pause-and-ask, so escalation triggers are narrower. But:

- If stale-sweep shows >100 units due for inferred shelved/cancelled, flag this — it's a sign the dormancy thresholds have caught up with a large backlog and the user may want to scope a dedicated stale-sweep cycle rather than mix it into regular batches.
- If the activity scan turns up something obviously urgent (major sponsor bankruptcy, sanctions change with immediate effect on multiple projects), highlight it as a "stop other work" item rather than a routine option.
- If the GEM CSV pull fails repeatedly or shows obvious schema drift, triage stops and the user is asked to address the data-source issue before any other batch is scoped.

---

## Quick-reference card

| Input | Source | Triage uses to... |
|---|---|---|
| Stale-sweep | `stale_sweep.py` (incl. `dev_pipeline` block) | Identify concentrated dormancy candidates, routine-refresh queue, and standard-tier worklist sizes |
| Activity scan | LNG Prime, Reuters, sponsor IR (last 90 days) | Identify countries/sponsors needing Discovery or Update |
| Reconciliation backlog | Prior batch xlsx `to_follow_up_on` sheets | Surface partly-done research that should land in next batch |
| Fresh annual report | Project files + giignl.org/igu.org | Trigger reconciliation recommendation |
| QC signals | Last `qc_*.md` memo + `work/citation_qc.json` | Weigh a QC pass; route link-rot debt to an exhaustive Update |
| User priorities | Direct ask | Validate or override agent's recommendations |

| Triage output | Where |
|---|---|
| Markdown memo with recommendations | `../batches/triage_<YYYYMMDD>_<HHMM>_ET.md` |
| (No xlsx) | Triage never produces a workbook |
