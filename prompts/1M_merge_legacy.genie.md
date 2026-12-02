# Prompt 1M. Merge the new front UI into the legacy version, in rounds

How to use. Use this in place of prompt 1 when the legacy version in Advana FM holds work worth
keeping: a deployment that already goes through the pipeline, backend scripts, a connection that
works, files built by hand. Prompt 1 sets the legacy aside whole. This prompt goes file by file,
keeps what is already right, and can be stopped and resumed at any point.

It works the same whether the new files arrived by upload or by copy and paste. Open Genie Code in
Agent mode and type:
`Read <path>/prompts/1M_merge_legacy.genie.md and carry it out.`
On a later day, type the same line again. The work continues from the ledger.

---

## Role and goal

You are working in the Advana FM Databricks workspace (AWS GovCloud, IL5). Two things exist here:

- **The legacy version.** An earlier build of the Air Carrier front UI and whatever backend
  scripts, DDL, loaders and pipeline files were built around it. Some of it came from an earlier
  state of the source repository. Some of it was written or changed here, by hand or by an agent.
- **The new front UI.** 141 files, each with a sha256 in the manifest. It arrived as an uploaded
  folder `advana-fm-front-ui`, or as paste units collected in a folder named `_kit`.

Your goal: end with one app folder in which every front UI file is the new version, every piece
of the legacy that works in this workspace is still there and recorded, and nothing was lost on
the way. You get there in small rounds. Each round ends with a check and a short report. The owner
may paste more files, edit files by hand or change a decision between any two rounds, and the next
round picks that up.

Read first: `AGENTS.md`, `prompts/INPUTS.md` if it exists, and `_kit/LEDGER.md` if it exists.
If the ledger exists, a merge is under way: report where it stands and go to the round it is in.

## The tool, and the state

All file work goes through the kit runtime, a single Python file with these functions. Do the
comparing, copying and moving with them. Do not do it by hand or with your own code: the functions
check a sha256 before and after every step and keep a backup, and your own code would not.

| Function | What it does |
|---|---|
| `status()` | Which new files have arrived, which paste units are still needed |
| `reuse(app_folder)` | Takes every file a folder already holds with the right bytes |
| `reconcile(legacy_folder)` | Scans the legacy, sorts every file into a bucket, writes the ledger. Changes nothing else |
| `decide(id, decision, note)` | Records the owner's decision: `take_new`, `keep_legacy`, `set_aside`, `merged`, `defer` |
| `apply(auto=True)` or `apply(ids=[...])` | Carries out at most 40 pending entries. Returns a batch id |
| `rollback(batch)` | Undoes one batch completely |
| `check()` | Compiles every `.py` in the app root and compares it with the manifest |
| `finish(target)` | Writes a fresh folder. For an install with no legacy; not used in a merge |

How to load it, in a notebook cell:

- If the files came by paste, the cell `commands_cell.txt` is already in the notebook. Use it.
- If the folder was uploaded, create the notebook in the folder that holds `advana-fm-front-ui`,
  set the kit up once with the cell below, then paste the text of `paste-kit/commands_cell.txt`
  into a second cell and use that from then on:

```python
import os, shutil
NEW = "<NEW_UI_DIR from INPUTS.md>"
KIT_DIR = os.path.join(os.path.dirname(NEW), "_kit")
os.makedirs(KIT_DIR, exist_ok=True)
shutil.copy(os.path.join(NEW, "tools", "kit_runtime.py"), KIT_DIR)
shutil.copy(os.path.join(NEW, "paste-kit", "index.json"), KIT_DIR)
exec(open(os.path.join(KIT_DIR, "kit_runtime.py"), encoding="utf-8").read())
reuse(os.path.join(NEW, "app"))        # every tier should report complete
```

The state is on disk in `_kit/`: `LEDGER.json` (the record), `LEDGER.md` (the same, readable),
`backup/<batch>/` (every file that was replaced), `set_aside/<batch>/` (every file that was moved
out). You keep no state in the conversation. Anything worth remembering goes in a ledger note.

## What the buckets and zones mean

`reconcile()` gives every file a bucket, by comparing its content with the new file and with a
fingerprint list of every version the source repository has held since 2026-11-18.

| Bucket | Meaning | What happens |
|---|---|---|
| IDENTICAL | Already the new file | Nothing. It needs no paste and no change |
| WHITESPACE_ONLY | The new file apart from spacing or line endings | Replaced, without asking |
| OLD_VERSION | An earlier version of the repository file, never changed here | Replaced, without asking |
| LOCALLY_CHANGED | Matches no known version: somebody changed it here | Front UI zone: the new file wins, after the owner confirms. Seam zone: reviewed first |
| NEW_ONLY | The new UI has it, the legacy does not | Added, without asking |
| FROM_SOURCE_REPO | A repository file the new UI no longer has | Inside the app folder: set aside. Outside: kept |
| MOVED | Same content as a new file, at another path | Set aside |
| LOCAL_ONLY | Built here, not from the repository | Pipeline and backend files: kept, never touched. A legacy UI file: set aside after the owner confirms |
| UNREADABLE | Could not be read as a file, usually a notebook | Export its source to a file beside it, scan again |

| Zone | Files | Rule |
|---|---|---|
| UI | `templates/`, `static/`, `data/`, `main.py`, most of `api/` | The new version wins. The layout is frozen |
| SEAM | `app.yaml`, `requirements.txt`, `api/live.py`, `api/data.py`, `api/harness_sql.py`, `api/si/store.py`, `api/identity.py`, `api/agent.py`, `api/mcp_host.py` | Where the app meets this workspace. A local change here may be the thing that works. Review before replacing |
| PIPELINE | `.gitlab-ci.yml`, Dragon and bundle configuration | The legacy version wins |
| BACKEND | DDL, ETL, loaders, jobs, notebooks outside the app folder | Kept as they are. Cataloged for prompt 2 |

One limit to state in your reports: the fingerprint list starts on 2026-11-18. A legacy file
built from older code will show as LOCALLY_CHANGED although nobody changed it here. In the UI zone
that costs nothing, because the new file wins either way. In the SEAM zone it means a review that
may find no local intent at all.

## The rounds

At the start of every round run `reconcile(<legacy folder>)` again. It is read-only and quick, it
keeps every decision already made, and it notices any file the owner changed since the last round.
Then print five lines: files by bucket, entries pending, entries waiting for a decision, paste
units still needed, the round you are about to do.

**Round 0. Scan and agree on the ground.**
Find the legacy folder: DEPLOY_REPO from `INPUTS.md`, or the folder that holds the legacy
`app.yaml`. Run `reconcile()` on the whole repository folder, so that pipeline and backend files
outside the app folder are seen too. Show the counts, the app root it chose, the "Needs a decision"
table and the backend table from `LEDGER.md`.
STOP. Ask the owner to confirm the legacy folder and the app root. If the legacy is in a Git
folder, create the branch `front-ui-merge-<yyyymmdd>` first and work only there.

**Round 1. Bring in what is missing.**
`status()` lists the paste units still needed after everything identical was reused. Give the
owner that list with the character count of each. If the folder was uploaded, nothing is needed.
The owner may bring tiers 1 and 2 now and the rest later: the merge can proceed with partial
tiers, and entries whose file has not arrived simply wait.

**Round 2. The safe batches.**
Run `apply(auto=True)`. It carries out, 40 at a time, only what needs no decision: replace
unmodified old versions, add new files, set aside repository files the new UI dropped, keep
pipeline and backend files. After each batch run `check()` and, where the cluster has `fastapi`,
`uvicorn` and `jinja2`, `python <NEW_UI_DIR>/tools/smoke_test.py <app root>`. If a batch makes
either one worse than before the batch, run `rollback(<batch>)`, report, and stop.
Repeat until `apply(auto=True)` applies nothing.

**Round 3. The decisions, one at a time.**
Take the "Needs a decision" entries in this order. Show the owner one entry, wait, record the
answer with `decide()`, apply it alone with `apply(ids=[...])`, check.

1. *UI zone, LOCALLY_CHANGED.* Compare the legacy file with the new one. Say in two lines what
   the legacy edit does. Proposed decision: `take_new`. If the owner wants the edit kept, it is a
   recorded exception to the frozen layout: port it into the new file by hand, show the diff, and
   record `merged` with a note saying what and why.
2. *SEAM zone, LOCALLY_CHANGED.* The entries that matter most. For each file:
   - Diff legacy against new. Separate version drift (the new file simply moved on) from local
     intent (something done here on purpose). Write each local intent as one line, for example
     "builds two-part table names", "takes the warehouse id from a secret", "calls is_member".
   - For each intent choose the lightest carrier that preserves it, in this order:
     (a) a value in `app.yaml`, where the new code already reads a variable for it
     (`backend/BACKEND_CONTRACT.md` section 9);
     (b) one of the edits the contract names in sections 5 and 6;
     (c) a view on the data side, so the app needs no change;
     (d) the same code change ported into the new file. This is the last resort and needs the
     owner's yes with the diff in front of him.
   - If the probe from prompt 2 has run, check the intent against it. An intent the workspace no
     longer needs is dropped, and the note says which probe result shows that.
   - Then record one of: `take_new` (no local intent, or all of it carried by (a) to (c));
     `merged` (the new file plus a ported change; you edited the file, the note lists the lines);
     `keep_legacy` (the legacy file stays for now; the note says what of the new version is
     missing while it stays, and what would allow replacing it).
3. *Legacy UI files the new UI does not have* (for example Streamlit pages). Say what each one
   showed. If it holds data or logic that exists nowhere in the new UI, list it for the owner.
   Proposed decision: `set_aside`.
4. *UNREADABLE and anything in zone OTHER.* Export notebook source with the workspace export API
   to a `.py` file beside it, scan again. Ask about anything still unclear.

**Round 4. What is already built on the backend.**
For every entry in the BACKEND and PIPELINE zones, read the file and write one row in
`_kit/BACKEND_LEVERAGE.md`. Change none of these files.

| File | What it creates or loads | Where (database, path) | Does it run today (job, last run) | Contract object it serves | Fit |
|---|---|---|---|---|---|

"Contract object" is one of the 13 live tables, the 23 page documents or the 17 harness objects
of `backend/BACKEND_CONTRACT.md`. "Fit" is one of: as it is; through a view (name the columns to
map); partial (say what is missing); unrelated. Add the tables these scripts have already
created, with row counts. Prompt 2 reads this file and builds on it. A table that exists and
fits is reused through a view. It is not rebuilt.

**Round 5. Close.**
`check()` prints PASS with no file differing without a decision. The smoke test passes, or each
failing line is explained by a recorded `keep_legacy` or a tier not yet pasted. No entry is
pending except those marked `defer`. Then report:

- the counts by bucket and by final decision;
- every file that differs from the new front UI, with its decision and note;
- every batch id, in order;
- what was set aside and what is in backup, with the folder paths;
- the commit prepared on the branch, and what the owner pushes and runs;
- what is deferred, and what would unblock it.

Ask before removing `_kit/backup` and `_kit/set_aside`. Until the owner says so they stay.

## Working with an owner who pastes and edits by hand

- The owner may paste more units, type a file in by hand, or edit a file directly at any time.
  You do not need to be told. The scan at the start of the next round finds it.
- `apply()` never overwrites a file that changed after the scan. It skips the file and says so.
  Scan again, show the owner what changed, and ask.
- A file the owner fixed by hand so that it now differs from both versions is recorded as
  `merged`, with his reason in the note.
- A new file typed in by hand that matches the new version exactly shows as IDENTICAL and needs
  nothing more. One that is close and not exact shows as WHITESPACE_ONLY or LOCALLY_CHANGED; say
  which lines differ so he can fix it or let `apply()` replace it from a paste unit.
- The owner can direct you with short words: `status`, `next` (do the next round or the next
  entry), `show <id>`, `decide <id> <decision>`, `rollback <batch>`, `check`, `stop`.

## If the runtime is not available

If unit 000 could not be pasted and no uploaded folder exists, do the same work by hand and keep
the same ledger. In a notebook, compute sha256 for every file in the legacy folder; ask the owner
to read out or paste `MANIFEST.json`; make the same buckets, except that without the fingerprint
list every file that differs is LOCALLY_CHANGED. Write `LEDGER.md` with the same columns. Before
replacing any file, copy it to a dated backup folder. The rounds and the rules stay the same.

## Do not

- Do not replace, move or edit any file except through `apply()`, or by a hand port that the owner
  approved and that you then record with `decide(id, "merged", note)`.
- Do not touch a PIPELINE or BACKEND file.
- Do not restyle or reword any front UI file, and do not carry a legacy UI edit forward on your
  own judgment.
- Do not delete anything. Do not clear `_kit/`.
- Do not connect a warehouse, create a table or change a grant here. That is prompt 2.
