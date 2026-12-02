# Air Carrier front UI for Advana FM

The complete front UI of the Air Carrier product, cut loose from the hackathon repository so it
can be carried into the Advana FM Databricks workspace by hand, started there with no backend, and
then connected to backend data one layer at a time. MCP A Creator and the MCP servers are not here.

Source: `llmlocalai/gsa-hackathon-mcp-creator-and-agent-for-cvn`, folder `the-one-hub/ops-center/app`,
commit `e36547f`. `app/` is byte for byte that folder, except `app.yaml`.

## What is in the folder

| Path | What it is |
|---|---|
| `app/` | The front UI. 141 files: `main.py`, `api/`, `templates/` (29 pages), `static/` (CSS, JS, fonts, images), `data/` (the JSON every page reads, the search index), `_ops/` (search code) |
| `MANIFEST.json` | Path, size and sha256 of every file in `app/` |
| `START_HERE.md` | Every step in order, from GitHub to the running app. Read this first |
| `AGENTS.md` | Standing rules for Genie Code. Genie Code reads a file with this name on its own |
| `prompts/0_find_inputs.genie.md` | Prompt: find every value the other three prompts need (paths, app, database, warehouse, endpoints, PDF location) and write `prompts/INPUTS.md`. Changes nothing |
| `prompts/1_front_ui_swap.genie.md` | Prompt: find the legacy front UI, set it aside, put this one in, prove it runs |
| `prompts/1M_merge_legacy.genie.md` | Prompt, in place of prompt 1 when the legacy holds work worth keeping: merge file by file, in rounds, with a ledger, backups and rollback |
| `prompts/2_backend_connect.genie.md` | Prompt: find out why the backend connection failed, choose the path that works, connect it |
| `prompts/3_rag_corpus_build.genie.md` | Prompt: fact table, contextual retrieval, BM25 and vector search over the J-book, acquisition report and CRS PDFs |
| `config/app.step1-files.yaml` | Start with no backend. Same file as `app/app.yaml` |
| `config/app.step2-live-reads.yaml` | Add live table reads through a SQL warehouse |
| `config/app.step3-full.yaml` | Full function: saved runs, decisions, models, captures |
| `config/app.source-dev.yaml` | The source workspace's `app.yaml`, for reference only |
| `config/requirements.no-index.txt` | Replacement for `app/requirements.txt` if the build cannot reach a package index |
| `backend/BACKEND_CONTRACT.md` | Every table, statement, file path and endpoint the UI touches, and what to change where a platform feature is missing |
| `backend/00_backend_probe.py` | Databricks notebook. Measures what the workspace can do and prints which backend path works |
| `backend/ddl_reference/` | The source DDL, grants and publish script the backend is built from |
| `backend/bm25_parity_reference.json` | Expected BM25 results for 20 queries, the correctness test for prompt 3 |
| `paste-kit/` | The whole folder cut into 28 notebook cells, for a workspace where nothing can be uploaded. Its own `README.md` lists the units |
| `merge/history_fingerprints.json` | A short hash of every version of every file the source repository has held since 2026-11-18. Lets the merge tell an untouched old copy from a file somebody changed |
| `upload-pack/` | The whole package as one archive, also split into 4 plain-text parts, with the notebook that rebuilds and checks it. Six files to upload |
| `checks/` | Three test files from the source repository that run against `app/` alone |
| `tools/` | `verify_tree.py`, `smoke_test.py`, `kit_runtime.py` (paste and merge functions), and the builders `build_all.py` (runs the next two), `build_pack.py`, `build_paste_kit.py`, `build_history.py`, `bm25_reference.py`. Standard library only |

## What was tested here, on 2026-12-01

| Test | Result |
|---|---|
| `app/` against the source folder at e36547f | identical, apart from `app.yaml` |
| `tools/smoke_test.py app` with fastapi 0.115.0, uvicorn 0.30.6, databricks-sdk 0.33.0 (the versions Databricks lists as pre-installed in Apps) | 40 of 40: all 22 pages, 11 API routes, 32 static files, 11 links, a capture post, a specialist run that ended `ready`, a search with hits, no asset loaded from another host |
| The same with `config/app.step2-live-reads.yaml` left unedited (a warehouse that cannot be reached) | 40 of 40. The app falls back to the shipped extracts and says so |
| Pack round trip: archive built on one machine, rebuilt on another from the 4 text parts by the installer notebook's code | 141 of 141 files match the manifest; smoke test on the rebuilt copy 40 of 40 |
| `checks/` (command below) | 132 passed, 1 skipped |
| `backend/00_backend_probe.py` against stand-ins for Spark and the REST API, once with everything failing and once with everything passing | runs to the end both ways, cleans up what it created |
| The same notebook with `RUN_WRITE_PROBES = False`, the mode prompt 0 uses | runs to the end, creates no object and no file except its own result file |

| Paste kit, all 28 units run in order as notebook cells would run them | 141 of 141 app files and every support file byte-identical; `lexical.json` rebuilt to the same bytes; smoke test 40 of 40 |
| Paste kit, bootstrap and tiers 0 to 2 only (6 units, about 1.5 million characters) | the app starts; 38 of 40, the two failures being the icons and the search index that were not pasted |
| A unit with one word changed, and a unit with 40 characters removed | both reported DAMAGED; nothing written from the damaged file |
| Merge into a simulated legacy: the app as of the first commit, plus a local edit to `api/live.py` and `app.css`, a Streamlit page, a pipeline file, a hand-made Hive DDL and a loader | 73 files found identical (15 of 27 units then need no paste), 47 old versions replaced and 19 added without asking, 3 held for a decision, pipeline and backend files untouched; after decisions `check()` PASS and smoke test 40 of 40 with the legacy `live.py` kept; rollback restored the batch; a file edited after the scan was not overwritten |

Not tested: anything inside Advana FM. The paste and merge tests ran the unit texts through Python, not through a real clipboard and notebook editor.
 The probe notebook, the installer notebook and the three
prompts have not run in that workspace. The probe is written so that a feature it expects and does
not find is recorded as a FAIL with the error text, not as a crash.

## What to do, in order

`START_HERE.md` has the same steps written out for the route through GitHub, with every command.

**Step 1. Carry the folder in.**
- When: first.
- Where and how, two ways. Use the one your transfer process allows.
  - Way A, the whole folder. Put `advana-fm-front-ui/` into the GitLab repository the Dragon pipeline
    deploys from, as files, through Git. This keeps every byte and needs no rebuild.
  - Way B, six files through the workspace upload dialog. Upload from `upload-pack/`:
    `install_front_ui.py`, `pack_info.json` and the four `front_ui.partNN.b64.txt` files, all into one
    workspace folder. Those six carry the whole package: the app, the prompts, the probe, the tools.
    If binary upload is allowed, `front_ui.tar.gz` alone replaces the four text parts.
- What to know: the text parts are base64. If your transfer scan rejects encoded content, use Way A.
  Do not upload `app/templates/*.html` one by one through the workspace import dialog. It can turn
  an `.html` file into a notebook, and the page then fails.

  - Way C, copy and paste only. Nothing is uploaded. Open `paste-kit/README.md` and follow it:
    one notebook, paste `unit_000_bootstrap.txt` into a cell and run it, then one unit at a time.
    Each unit checks itself and says which unit is still needed. Six units (about 1.5 million
    characters) give an app that starts and renders every page; all 28 (about 8 million) give the
    complete folder. If a legacy copy exists there, run `reconcile()` after unit 000: files it
    already has are reused, and only the units that are still needed are listed.

**Step 2. Rebuild `app/` (Way B only).**
- Where: the workspace folder from step 1. Open `install_front_ui.py`, attach any cluster, Run all.
- What you should see: `RESULT: PASS, app/ matches the manifest byte for byte`. The package is then at
  `<that folder>/installed`, with the app in `installed/app`.

**Step 3. Find the inputs.**
- Where: Genie Code, Agent mode, with a running classic cluster attached. Type:
  `Read <path>/advana-fm-front-ui/prompts/0_find_inputs.genie.md and carry it out.`
- What it does: looks up the app, the deployment repository, the Hive database, the Unity Catalog
  schema, the warehouse, the model endpoints and the PDF location. It creates nothing and starts
  nothing. It writes `prompts/INPUTS.md` with each value marked confirmed, likely or not found.
- What you do: read the file, correct any value, answer its open items, and change the status
  line to `CONFIRMED by Peter on <date>`. The next three prompts read their inputs from it.

**Step 4. Swap the front UI, or merge it.**
- Which: if the legacy version can be set aside whole, use prompt 1, below. If it holds work worth
  keeping (a pipeline setup that deploys, backend scripts, a connection that works, files you
  built by hand), use prompt 1M: `Read <path>/prompts/1M_merge_legacy.genie.md and carry it out.`
  It works in rounds, asks you one decision at a time, and can be resumed on another day.
- Where: Genie Code, Agent mode. Type:
  `Read <path>/advana-fm-front-ui/prompts/1_front_ui_swap.genie.md and carry it out.`
- What it does: finds the legacy front UI, shows you what it found and stops, then on your "go"
  sets the legacy aside, puts `app/` in its place, and runs the smoke test.
- What you do: answer its stop, then push the branch it prepares and run the Dragon pipeline.

**Step 5. Check the deployed app.**
- Where: your browser, signed in. Open `<app-url>/healthz` (shows `ok`), `<app-url>/api/_diag`
  (29 templates), `<app-url>/` (The stack page, styled), `<app-url>/api/live` (`"live": false` with
  the reason that no warehouse is bound, which is correct at this step).

**Step 6. Connect the backend.**
- Where: Genie Code. Type:
  `Read <path>/advana-fm-front-ui/prompts/2_backend_connect.genie.md and carry it out.`
- What it does: locates the existing backend, runs `backend/00_backend_probe.py` on each compute
  type, tests ten causes for the warehouse failure and six for the table failure, reports and stops.
  On your "go" it builds layer by layer, each with a check you can see in the app.
- What you do: paste the JSON from `<app-url>/api/live` when it asks; send the permission requests
  it writes; fill in `config/app.step2-live-reads.yaml`, then `app.step3-full.yaml`, as it reaches each.

**Step 7. Build the document knowledge base.**
- Where: Genie Code. Type:
  `Read <path>/advana-fm-front-ui/prompts/3_rag_corpus_build.genie.md and carry it out.`
- What you do: upload the PDFs if step 3 did not find them; write 30 real questions when it asks; check the 50
  sampled facts it shows after the pilot.

## Rerun the tests

From this folder, on any machine with Python 3.10 or later and `fastapi`, `uvicorn`, `jinja2`:

```
python tools/verify_tree.py app
python tools/smoke_test.py app
python tools/smoke_test.py app config/app.step2-live-reads.yaml
python -m pytest -q checks --deselect "checks/test_work.py::test_rules_json_gate_routes_follow_gate_yaml_and_gate_py"
```

The deselected test reads `seed/gate.yaml` and `core/policy/gate.py`, two files of the source
repository that are outside the front UI layer. It is not a defect of this folder.

After any change to `app/`, to a prompt or to any other file that travels, run
`python tools/build_all.py`. It rebuilds `MANIFEST.json`, the paste units and the upload pack in the
right order. `python tools/build_history.py <repo> ...` refreshes the fingerprint list from the Git
history; run `build_all.py` after it.

## What is not here

- MCP A Creator, the MCP servers and the MCP host setting. Ask the evidence uses its in-app tools.
- The batch agents and ETL jobs of the ops center (`ops/`, `etl/`, `core/`).
- The source PDFs, and the tables behind the live reads. `app/data/` holds the page documents and
  extracts, which is everything the pages need to render.
- Any setting of the source workspace. `config/app.source-dev.yaml` shows them for reference.
