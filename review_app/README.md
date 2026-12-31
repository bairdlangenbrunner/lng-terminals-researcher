# LNG terminals review app

A page for deciding, one by one, on the edits a research batch proposes for the LNG terminals tracker. It reads the staged files in `batches/staging/<scope>/`, shows each proposed value next to what GEM holds now, with its links, and records one call per change: accept, hold or reject. If another value is right, hold the change and write the value and its link in the note; the suggest button went on 2026-12-28. Questions, new companies, wiki text and watch items take a call and a note too.

Nothing here writes the GEM database. Accepted edits go into the batch workbook, which is applied by hand.

The interface is shared with the gas plant, pipeline and carrier review pages and lives in the sibling repo `../gem-review-app` (private; clone it next to this repo). This tracker's part of it is `trackers/lng_terminals/` there. The files here build the page's data and bring the calls back.

## What the page shows

- One card per terminal, with its changes split into major and minor, and its questions on the items tab.
- **Two tabs over the list**, "suggestions" and "new", each with two tabs under it. All are always shown, even at zero.
  - "suggestions" holds terminals GEM has. "changes" lists those with a proposed change or a question. "to check" lists every terminal in development (proposed, construction or shelved) that the research looked at and suggests no change for. The reviewer looks it over, sets Last Updated and "no changes" in the database, and marks it checked.
  - A terminal counts as looked at when the batch's `<slug>.coverage.json` names it. One in the batch's countries that no coverage file names is listed under "to check" with a "not looked at" tag. One whose units in development were all updated in GEM since the batch started shows as checked already.
  - A "checked" call is only a record. It is not in the workbook or in the message for Chrome.
  - "new" holds terminals GEM does not have, split into new terminals and a watch list.
- **The card head** shows the name, the GEM id under it, links to the project database and the wiki, and the place. "copy for Chrome" is the only button. Changes are accepted one at a time; there is no "accept all".
- **Filters**: country and status menus with checkboxes (status: in development, new, other statuses, all ticked at the start), decision, search and "hide done". Kind, column, batch, confidence and "decided by" are under "more filters".
- **"GEM changed since"**: the value in GEM is no longer the one the researcher saw. Read both before accepting.
- **"in GEM"**: GEM already holds the proposed value, or the proposed new terminal or unit. There is nothing to decide, and it is not counted.
- **Link checks** come from the batch's `url_verifier_log.jsonl`. A check mark means the page loaded and held the words shown when you point at it. "No check on file" means the batch saved no check for that link, not that the link is bad.
- **"This would remove N links"**: the proposal leaves out links GEM has now, and nothing says they are dead. Keep the old links when applying it, unless they are wrong.
- **"not in GEM now"**: the batch fills a field the database export no longer has. The workbook leaves it out.

## Run it locally

Pull a fresh export first (`docs/workflows.md`), then from the repo root:

```
python review_app/server.py --dirs batches/staging/thailand
```

This opens the page on port 8768, on this computer only. `--reviewer "Name"` says who is deciding. `--no-store` skips the decision store and writes only the staging folder's log; it is for testing.

## What a decision does

Every call goes first to the `log` tab of the store spreadsheet named in `google.json` (`store_sheet_id`), then to `review_log.jsonl` in the staging folder. `review_decisions.json` beside it holds the latest call on each change. If the store cannot be written, nothing is saved. `python review_app/ledger.py status` says whether a store is set up. The store is "lng terminals reviewer decision store", https://docs.google.com/spreadsheets/d/1WPwBE-zQ58uR9ZIU9bsLLB45Kh4nmpnAglPgeBFCZmE/edit, in the shared-drive folder "Reviewer apps" beside the GOGPT and pipelines stores.

The committed logs hold reviewers' initials only. Addresses stay in the store.

To build the workbook from the calls, add `--decisions` to the usual build:

```
python scripts/build_review_package.py --mode update --inputs-dir batches/staging/thailand --gem-csv scripts/gem_export.csv --output batches/<name>.xlsx --decisions
```

Only accepted edits go into the edit sheets. The `review_calls` sheet lists everything left out, with the reviewer's note and suggested value, and the answers to questions. A suggested value is not applied by itself: change the staged record, rebuild the page and have it accepted. Without the flag the build ignores the calls and says so.

## Copy for Chrome

The "copy for Chrome" button on a terminal, and "copy batch" above the list, copy accepted changes as a message for the Claude in Chrome side panel, which types them into the LNG terminals form. Copying a batch also accepts its undecided changes, and the dialog says so; held and rejected changes are never sent. The message points to `docs/chrome_apply_instructions.md`, which holds the rules for the LNG form: status and years are timeline entries, a planned date is added and never overwritten, project fields are set once. The side panel reads that page from `main`, so a change to it counts only after it is pushed. Nothing imports the side panel's reply; read it yourself.

## Share it with a reviewer

```
python review_app/build_static.py --dirs batches/staging/thailand --reviewer "Name"
```

This writes one html file to `work/`. Publish it as a claude.ai artifact from the work profile, with the capabilities `{db: {}, user: {scopes: ["profile"]}, downloads: true, assets: {}}`, then share it by email, as editor, from the page's Share menu. Each call is saved in the page's own database as it is made. "Download decisions" is a backup.

Add the page to `artifacts.json`, then run `python review_app/build_all.py --mark-published NAME`. `python review_app/build_all.py --check` says which pages are out of date after a change to the batch or to `gem-review-app`.

A check picture from a georeferenced map has to be uploaded to the page as an asset. `python review_app/build_all.py --assets NAME` lists the ones still missing.

## Bring the calls back

Save the page's `logs` collection as JSON, or use the reviewer's download:

```
python review_app/import_log.py FILE --reviewer XX=researcher@globalenergymonitor.org --dry-run
python review_app/import_log.py FILE --reviewer XX=researcher@globalenergymonitor.org
```

Calls already imported are skipped. If a change was edited or withdrawn after the page was made, the call on it is set aside and the rest are imported. The report lists each one with the reason, and they are saved to `work/review_import_parked_<time>.jsonl`. An edited change appears on the rebuilt page as undecided, so tell the reviewer to look at it again.

## Check that the edits landed

After the accepted changes are typed into GEM, by hand or by Claude in Chrome, pull a fresh export and compare it with the workbook built from the calls (from `scripts/`):

```
python apply_check.py --batch ../batches/<name>.xlsx --out work/apply_check/<name>.json
```

It says for each accepted edit whether GEM now holds it, still holds the old value, or holds something else. It reads the edit sheet only: check timeline entries, new units and new terminals by hand. The `review_calls` sheet of the same workbook is the to-do list for whatever the reviewer rejected, held, answered or wrote a note on.

## The practice page

An entry in `artifacts.json` with `"sandbox": true` builds a page for trying things out. It shows a "TESTING VERSION" bar, and `import_log.py` refuses every call made on it.
