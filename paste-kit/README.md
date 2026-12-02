# Paste kit

For a workspace where nothing can be uploaded and everything is copied and pasted.
Built from source commit e36547f. 28 units, 8,120,200 characters in all.

## How

1. In the other workspace create one notebook in an empty folder and attach a cluster.
2. Open `unit_000_bootstrap.txt` here, select all, copy. Paste into a cell there. Run.
3. Paste `commands_cell.txt` into a second cell. It holds `status()` and the other commands.
4. For each further unit: open the file, select all, copy, paste into a third cell, run, read
   the last line (`unit NNN ok`), then replace the cell's content with the next unit.
   The files are kept on disk under `_kit/`, so the cell can be reused and a restart loses nothing.
5. Units may be pasted in any order and repeated. `status()` lists what is still needed.
6. When tiers 1 and 2 are complete the app can start. Run `finish()` or, to merge into a legacy
   folder, `reconcile()` and `apply()`.

If a unit reports DAMAGED, the editor or the clipboard changed the text. Paste it again. If a
readable unit fails twice, rebuild with `python tools/build_paste_kit.py --packed`.

## Size by tier

| Tier | What | Units | Characters |
|---|---|---|---|
| 0 | support files (prompts, probe, contract, tools) | 2 | 325,501 |
| 1 | code, templates, CSS, JS | 2 | 736,782 |
| 2 | page data | 1 | 360,935 |
| 3 | fonts, icons, thumbnails | 3 | 939,464 |
| 4 | search index | 4 | 1,067,586 |
| 5 | full-size photographs | 15 | 4,596,951 |

## Units

| Unit | Tier | Form | Characters | Contents |
|---|---|---|---|---|
| 000 | - | bootstrap | 92,981 | `kit_runtime.py, index.json` |
| 001 | 0 | plain | 291,834 | `support/AGENTS.md ... (27 files)` |
| 002 | 0 | packed | 33,667 | `support/MANIFEST.json ... (3 files)` |
| 003 | 1 | plain | 436,280 | `app/README.md ... (31 files)` |
| 004 | 1 | plain | 300,502 | `app/static/css/app.css ... (32 files)` |
| 005 | 2 | packed | 360,935 | `app/data/anchor_chain.json ... (36 files)` |
| 006 | 3 | packed | 423,699 | `app/static/apple-touch-icon.png ... (15 files)` |
| 007 | 3 | packed | 424,220 | `app/static/img/cvn79-004-thumb.jpg ... (10 files)` |
| 008 | 3 | packed | 91,545 | `app/static/img/patch-thumb.jpg` |
| 009 | 4 | packed | 455,650 | `app/data/kb/chunks.json part 1 of 3` |
| 010 | 4 | packed | 455,642 | `app/data/kb/chunks.json part 2 of 3` |
| 011 | 4 | packed | 155,095 | `app/data/kb/chunks.json part 3 of 3` |
| 012 | 4 | packed | 1,199 | `app/data/kb/summary.json` |
| 013 | 5 | packed | 455,732 | `app/static/img/cvn79-002.jpg part 1 of 2` |
| 014 | 5 | packed | 32,647 | `app/static/img/cvn79-002.jpg part 2 of 2` |
| 015 | 5 | packed | 141,153 | `app/static/img/crest.jpg` |
| 016 | 5 | packed | 403,434 | `app/static/img/cvn79-004.jpg` |
| 017 | 5 | packed | 420,895 | `app/static/img/cvn79-008.jpg` |
| 018 | 5 | packed | 406,953 | `app/static/img/cvn79-028.jpg` |
| 019 | 5 | packed | 455,740 | `app/static/img/cvn79-047.jpg part 1 of 2` |
| 020 | 5 | packed | 94,738 | `app/static/img/cvn79-047.jpg part 2 of 2` |
| 021 | 5 | packed | 372,936 | `app/static/img/cvn79-029.jpg` |
| 022 | 5 | packed | 409,725 | `app/static/img/cvn79-049.jpg` |
| 023 | 5 | packed | 238,990 | `app/static/img/cvn79-051.jpg` |
| 024 | 5 | packed | 455,744 | `app/static/img/hero-atlantic.jpg part 1 of 2` |
| 025 | 5 | packed | 192,437 | `app/static/img/hero-atlantic.jpg part 2 of 2` |
| 026 | 5 | packed | 373,344 | `app/static/img/cvn79-052.jpg ... (2 files)` |
| 027 | 5 | packed | 142,483 | `app/static/img/patch.jpg` |
