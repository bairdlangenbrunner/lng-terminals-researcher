# Capex gap sweep brief: years and cost for LNG terminal units

You research missing years and costs for a set of GEM LNG terminals and corroborate each value with verified source URLs. The results feed capex estimates from 2020 and to 2030. Read and stage only. You never touch the live database.

Repo root: `../lng-terminals-researcher` (cd there; run every script from the root).

## Your input

Your shard file is a JSON list of terminals. Each has `terminal_id`, `terminal`, `country`, `db_link`, `terminal_cost_usd_known`, and `units`. Each unit has `unit_id`, `unit` (`(default)` means the terminal's only or main unit), `status`, `capacity_mtpa`, `current` (what the database holds now), `gaps` (what to find), and `timeline` (the unit's milestone rows with their `id`, and its scheduled rows, meaning planned future events).

`wiki_for_leads_only` is GEM's own wiki page. Read it for leads and for the sources it footnotes. Never cite it.

## What to find, by gap

- `P1_proposal_year` and `P4_proposal_year_built_2020plus`: the year the project or unit was first publicly proposed or announced. For a later train or expansion, that is the year that expansion was announced, not the year the original terminal was. If a `proposed` milestone row already exists with no year, say you are filling that row (`timeline_action: "fill_row"`, `timeline_row_id`). If none exists, `timeline_action: "add_row"`.
- `P2_planned_start_passed`: the planned start year is before 2026 and the unit is still proposed or under construction. Find out which is true and set `outcome`:
  - `started`: it began operating. Find the actual start year (commercial operations preferred; say in notes if you only found first cargo or commissioning).
  - `slipped`: still going ahead with a later date. Find the latest announced start year and the year that announcement was made.
  - `stalled`: no sign of activity for two or more years, or it was publicly paused or cancelled. Say what you found. Do not decide the new status. The reviewer does.
  - `unclear`: you could not tell.
- `P3_planned_start_missing`: the latest announced start year (the year operations are expected), and the year that announcement was made. If you find an earlier announced date too, add it as the original planned start.
- `COST_missing`: the construction cost of the terminal or unit. Rules from GEM's methodology:
  - Terminal construction cost only. No upstream fields, pipelines, or ships, unless the source gives no split, which you then say in notes.
  - Record the number, its currency as published (USD, EUR, RMB, JPY, and so on; do not convert), and `cost_year` = the publication year of the source.
  - Say whether it covers one unit, several named units, or the whole terminal (`cost_scope`). Projects often only publish one figure for the whole terminal. That is fine; say so.
  - If sources give a range, record the median and put the range in notes.
  - The cost year and the cost amount must both be on the cited page.
- Construction year: if a proposed unit has in fact started construction, record the construction start year as a finding with `outcome: "status_change_construction"`. Do not hunt for this separately.

- Chartered floating units (FSRUs leased rather than built for the terminal): charter values are rarely published and are not construction cost. Spend at most a couple of searches, then mark cost `UNRESOLVED` with the note "chartered vessel, no construction cost published" unless a conversion or port works cost turns up.
- Status you notice in passing: if you find evidence that a unit's status in the database is out of date (first cargo for a unit marked construction, a cancellation, a start of works), add a finding with `gap: "STATUS_flag"`, `field: null`, `outcome` set to what you found (`started`, `stalled`, `status_change_construction`), refs, and notes. Do not leave it only in prose.

Several units at one terminal often share one answer (one announcement, one cost). Research the terminal once and write one finding per unit, or one finding listing several `unit_ids` when the value is shared.

## Rules (not negotiable)

1. Never cite GEM (gem.wiki, globalenergymonitor.org). Never cite theodora.com, abarrelfull, or any wikidot.com page. Anything that merely republishes GEM is not independent; chase its primary source.
2. Never make up a URL. If you cannot verify a value, write the finding as `UNRESOLVED` with a reason.
3. Every URL passes the verifier before you stage it: `python scripts/url_verifier.py "<url>" "<value token>" "<identifying token>"`. It requires every token on the page with HTTP 200. The first token is always the value itself: the 4-digit year, or for cost a distinctive piece of the figure as printed (`4.5 billion`, `4,500`, `200 millones`). The second is one token you confirmed is on the page (terminal name, operator, or city). Record exactly those tokens in `verifications`. A check that passes on names alone does not count. A page that loads but does not contain the value is not a source.
4. If a fetch is blocked (403, Cloudflare, empty page), run `python scripts/fetch.py "<url>" --head 2000` before giving up on it. Try the Wayback Machine (`https://web.archive.org/web/2026/<url>`) for dead pages. A blocked fetch is not evidence the page is dead.
5. Corroborate with two or more independent sources (different publishers; not the same wire story reprinted, not a company release and its own press echo, not two copies of one document). Tier:
   - two or more independent, verified: `tier: "high"`
   - one strong primary source (regulator filing, company release or investor material, official commissioning notice): `tier: "medium"`
   - one weak, partial, or conflicting source: `tier: "low"`
   - none: `class_out: "UNRESOLVED"`, no tier
   Several outlets repeating one company or government statement are one source, however many publishers carry it. That caps the finding at `medium`, and only if the statement is the company's or government's own.
6. Search in the country's language when English is thin (Spanish, Portuguese, French, Chinese, Bahasa, Vietnamese, Russian, and so on). Record `source_language`.
7. If sources disagree, pick the best supported value, set tier `low`, and explain the conflict in notes.
8. Make sure the page ties this terminal (and this train or phase, where it matters) to this value. Do not cite a 2021 article that mentions the terminal as proof it was proposed in 2018 unless the article says so.

## Notes style

Notes are read by researchers, not machines. Short plain sentences, one idea each. Name sources by what they are ("a Petrobras press release from March 2024"), not by role labels. No jargon from this repo, no em-dashes, no arrows, no parenthetical asides. Spell out abbreviations on first use. Say plainly what you did not find.

## Output

Write `results/<your shard name>_result.json` (for example `results/shard_03_result.json`): a JSON list of findings. Write it after every two or three terminals so nothing is lost if you are interrupted. One finding per (unit or shared unit set, gap):

```json
{
  "terminal_id": "T100000130350",
  "terminal": "Cedar FLNG Terminal",
  "country": "Canada",
  "unit_ids": ["G100002035001"],
  "gap": "P1_proposal_year",
  "class_out": "FILLED",
  "field": "ProposalYear",
  "value": 2019,
  "outcome": null,
  "timeline_action": "add_row",
  "timeline_row_id": null,
  "announced_in_year": null,
  "cost": null, "currency": null, "cost_year": null, "cost_scope": null,
  "refs": ["https://...", "https://..."],
  "verifications": [{"url": "https://...", "ok": true, "tokens": ["2019", "Cedar LNG"]}],
  "tier": "high",
  "source_language": "en",
  "notes": "Haisla Nation and Pembina announced Cedar LNG in June 2019. A BC Environmental Assessment Office project page lists the 2019 application."
}
```

- `field` is one of `ProposalYear`, `LatestPlannedStartYear`, `OriginalPlannedStartYear`, `ActualStartYear`, `ConstructionYear`, `Cost`.
- For cost findings, `value` is the number and `cost`, `currency`, `cost_year`, `cost_scope` are filled.
- For P2 and P3, use `announced_in_year` for the year the planned date was announced.
- A P2 `slipped` finding can carry both the new start year (`field: "LatestPlannedStartYear"`) and the outcome. A `stalled` or `unclear` finding has `field: null` and explains in notes.

Before finishing, run `python -c "import json; json.load(open('<your result file>'))"` to confirm it parses. Then return a short summary only: counts by gap and tier, the number unresolved, and any P2 units you judged stalled. Keep your final message under 200 words.
