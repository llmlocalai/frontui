# Prompt 0. Find the inputs that prompts 1, 2 and 3 need

How to use. Run this first, before prompt 1. Open Genie Code in Agent mode in the Advana FM
workspace, attach a classic cluster that is already running, and type:
`Read <path>/advana-fm-front-ui/prompts/0_find_inputs.genie.md and carry it out.`
Nothing needs to be filled in. This prompt finds the values and writes them to `prompts/INPUTS.md`.

---

## Role and goal

You are working in the Advana FM Databricks workspace (AWS GovCloud, IL5). The folder
`advana-fm-front-ui` has been uploaded. Three task prompts in its `prompts/` folder each start with
an "Inputs" block: paths, a database, a warehouse, an app name, model endpoints, the location of a
PDF corpus. The owner does not have these values to hand.

Your goal: find each value by looking, record the evidence, and write one file,
`prompts/INPUTS.md`, that the three prompts read. Then stop and show it to Peter.

First read `AGENTS.md` in the uploaded folder. Its rules apply here.

## Rules for this task

- **Look, do not change.** Create no table, view, grant, app, job or folder. Start no cluster and no
  warehouse. The only files you write are `prompts/INPUTS.md` and the probe's own result file.
- **Model calls.** At most one request of a few tokens to each of four chat endpoints and two
  embedding endpoints, through the probe notebook. Nothing else is sent to a model.
- **Bounded search.** Search your own home folder, `/Shared`, the Git folders you can see, and
  paths that evidence points to. Do not walk other people's home folders. Stop a listing at depth 5
  or 5,000 entries, and say so when a limit was hit.
- **No guessing.** Each value ends in one of three states:
  - `confirmed`: one candidate, and a record or a test proves it. Give the proof.
  - `likely`: the best of several by the rule stated below. List the others, with why they ranked lower.
  - `not found`: say where you looked, and what Peter must supply or whom to ask.
  `not found` is a correct result. A plausible invented value is a wrong one.
- Mask anything that looks like a secret. Never print a token.

## The values to find

| Input | Used by | What it is |
|---|---|---|
| NEW_UI_DIR | 1, 2 | Workspace path of the uploaded `advana-fm-front-ui` folder |
| DEPLOY_REPO | 1 | Workspace path of the GitLab Git folder the Dragon pipeline deploys from |
| LEGACY_HINTS | 1 | Words that identify the legacy front UI in names and paths |
| APP_NAME | 2 | Name of the deployed app that serves the front UI |
| HIVE_DB | 2 | Hive metastore database the owner may create tables in |
| UC_CATALOG, UC_SCHEMA | 2 | Unity Catalog catalog and schema assigned to the owner, if any |
| WAREHOUSE_ID | 2 | SQL warehouse the app should use |
| CHAT_ENDPOINT | 3 | A chat serving endpoint that answers |
| EMBED_ENDPOINT | 3 | An embedding serving endpoint that answers |
| CORPUS_ROOT | 3 | Where the J-book, SAR/MSAR and CRS PDFs are |
| TARGET | 3 | `catalog.schema` or `hive_metastore.database` for the knowledge base tables |
| PREFIX | 3 | Prefix of the knowledge base tables. Default `kb_` |
| PILOT_SCOPE | 3 | First slice of the corpus to build. Default: Ford-class carrier |

## Step 1. Where am I

1. NEW_UI_DIR is the folder that holds this prompt's parent folder, `AGENTS.md` and `MANIFEST.json`.
   Confirm all three exist there. If `app/` exists, run
   `python <NEW_UI_DIR>/tools/verify_tree.py <NEW_UI_DIR>/app <NEW_UI_DIR>/MANIFEST.json` and record
   the result. If only `upload-pack/` is there, record that the app is not rebuilt yet and where
   `install_front_ui.py` will put it (`upload-pack/installed/app`). If the files came by copy and
   paste, there is a folder `_kit` beside the paste notebook: NEW_UI_DIR is the folder `finish()`
   wrote (`_kit/FINISH_REPORT.json` names it), or empty if `finish()` has not run, with the `_kit`
   path recorded under extra facts.
2. Record: `SELECT current_user()`; your groups
   (`w.api_client.do("GET", "/api/2.0/preview/scim/v2/Me")`, group display names only); the
   workspace host; the cluster this notebook is on (runtime, access mode).
3. List the clusters you can see (`GET /api/2.1/clusters/list`): name, state, access mode, runtime.
   Note which are running and which of those can read Unity Catalog. Do not start any.

## Step 2. The deployed app, the deployment repository, the legacy front UI

1. List apps: `w.api_client.do("GET", "/api/2.0/apps")`, following `next_page_token`. For each:
   name, URL, status, `active_deployment.source_code_path`, any Git repository on the app,
   `resources`, `user_api_scopes`, `service_principal_client_id`, creator.
2. List Git folders: `w.api_client.do("GET", "/api/2.0/repos")`. For each: path, URL (host and
   project only), provider, branch.
3. Search NEW_UI_DIR's surroundings, your home folder and `/Shared` for folders that hold an
   `app.yaml` together with `main.py`, a `pages/` folder, a `templates/` folder or a
   `.gitlab-ci.yml`. Read each `app.yaml` and the first 40 lines of each `main.py`.
4. Decide:
   - **APP_NAME.** An app whose source folder holds a front UI for this product: `main.py`
     mentions Air Carrier or CVN, or its `app.yaml` carries `AIRCARRIER_` variables, or it is a
     Streamlit app from the same project. `confirmed` when exactly one app matches. If none
     matches, `not found`: the app may not be created yet, which prompt 1 handles.
   - **DEPLOY_REPO.** The Git folder that the app's source path sits in, or that holds
     `.gitlab-ci.yml` with a Databricks app deployment step. `confirmed` when the app's source
     path is inside it. `likely` when only the pipeline file points to it.
   - **LEGACY_HINTS.** The words that actually occur in the names you found (app name, folder
     names, repository name), added to the default list: aircarrier, air-carrier, front-center,
     ops-center, the-one-hub, cvn, carrier.
5. Also record, as extra facts for prompt 2: the app URL, the app's service principal id, the
   path of the pipeline definition file, and every environment variable name in the legacy
   `app.yaml` with its value (secrets masked).

## Step 3. Run the probe in read-only mode

1. Import `<NEW_UI_DIR>/backend/00_backend_probe.py` as a notebook.
2. In its settings cell set `RUN_WRITE_PROBES = False`. Leave `HIVE_DB`, `UC_CATALOG`, `UC_SCHEMA`
   and `WAREHOUSE_ID` blank. Set `APP_NAME_HINT` to APP_NAME from Step 2, or leave the default.
3. Run all on the classic cluster. In this mode it creates nothing. It lists catalogs, Hive
   databases, warehouses, apps and serving endpoints, runs `SELECT 1` on warehouses that are
   already running, and sends the small model requests. It saves `backend_probe_result_<id>.json`.
4. If a second running compute type exists (a Unity Catalog cluster, serverless), run it there
   too. Keep both results. The steps below cite probe ids from them.

## Step 4. HIVE_DB

Evidence to gather, on the classic cluster:

1. Hive databases (probe MT-04, or `SHOW SCHEMAS IN hive_metastore`). For each whose name matches
   LEGACY_HINTS, your user name, or the words fm, advana, sandbox, dev:
   `DESCRIBE SCHEMA EXTENDED` (owner, location) and `SHOW TABLES` (count, and how many start with
   `aircarrier_`).
2. Database names used in the legacy code: search the folders from Step 2 and any ETL notebooks
   beside them for `saveAsTable`, `CREATE TABLE`, `USE `, `hive_metastore.` and `spark.table`.
3. For tables that look like the earlier backend, `DESCRIBE HISTORY <table> LIMIT 5`: who wrote
   them and from which cluster.

Rank: a database the legacy code writes to and whose tables your user created, then a database
you own, then a database named for you or your team. `confirmed` only when history shows your
user created or altered a table there. Otherwise `likely`, and say that probe HV-01 in prompt 2
is the real test. Do not create a test table here.

## Step 5. UC_CATALOG and UC_SCHEMA

1. From a compute that reads Unity Catalog (probe MT-02 PASS), or through a running warehouse
   (probe WH-09 PASS): `SHOW CATALOGS`. If neither compute has Unity Catalog, both values are
   `not found`, with the reason "no Unity Catalog reachable from the compute available to me".
2. Schemas you own: `SELECT catalog_name, schema_name FROM system.information_schema.schemata
   WHERE schema_owner = current_user()`.
3. Schemas where you or one of your groups holds CREATE TABLE or ALL PRIVILEGES:
   `system.information_schema.schema_privileges`, filtered to your user and group names.
4. Rank: a schema the legacy environment names, then one you own, then one with CREATE TABLE
   through a group. `confirmed` when the privilege row or the ownership row is shown.
   If none: `not found`, "no schema assigned". Prompt 2 then works on the Hive path.

## Step 6. WAREHOUSE_ID

From probe WH-00, WH-01 and WH-02b, plus `GET /api/2.0/permissions/warehouses/<id>` for each
warehouse (try `sql/warehouses` if that path fails):

| Warehouse | Id | State | Type | SQL version | My permission | App's service principal permission | SELECT 1 |
|---|---|---|---|---|---|---|---|

Rank: the warehouse the legacy app's resources or environment name, then one where the app's
service principal already has Can use, then one where you have Can manage, then one where you have
Can use. Among equals prefer one that is running and passed WH-01. `confirmed` when the legacy
app points at it and WH-01 passed. If every warehouse is stopped, pick by the same rule, mark
`likely`, and say it was not started and not tested.

## Step 7. CHAT_ENDPOINT and EMBED_ENDPOINT

From probe MS-01 to MS-04:

| Endpoint | Task | Ready | Answered (MS-02 or MS-04) | Function tools (MS-03) | Embedding dimension |
|---|---|---|---|---|---|

- CHAT_ENDPOINT: an endpoint that passed MS-02. Prefer one that also passed MS-03, because the
  front UI's Ask page needs function tools. List every endpoint that passed, since prompt 2
  needs up to three (agent, reasoning, checker) and wants the checker from a different model family.
- EMBED_ENDPOINT: an endpoint that passed MS-04. Record its dimension.
- `confirmed` when the probe request was answered. If the list is empty or nothing answered,
  `not found`, with the error text. Do not try an address outside this workspace.

## Step 8. CORPUS_ROOT

The owner did part of the document work on a local machine, so the corpus in this workspace may
be partial or absent. Report what is here. Do not assume it is complete.

1. Places to list, in this order, each bounded as the rules say:
   - Volumes, if `/Volumes` exists: `SHOW VOLUMES IN <catalog>.<schema>` for the schemas from
     Step 5 and any volume path in the legacy environment.
   - Mounts and DBFS: `dbutils.fs.mounts()`, then `dbfs:/FileStore` and each mount whose name
     matches LEGACY_HINTS or the words budget, jbook, sar, crs, pdf, corpus, docs.
   - S3 paths and folder paths that the legacy code names: search it for `s3://`, `.pdf`,
     `binaryFile`, `/Volumes/` and `dbfs:/`.
   - Workspace folders from Step 2 that hold PDFs.
2. For each place holding PDFs: count and total size, and a count by family from the file and
   folder names (case-insensitive):
   - J-book: `jbook`, `justification`, `budget`, `PB` or `FY` with a year, `P-1`, `R-1`, `O-1`,
     `SCN`, `APN`, `WPN`, `OPN`, `RDTE`, `Vol`.
   - Acquisition report: `SAR`, `MSAR`, `MDAR`, `Selected Acquisition`. The owner's "MDAR" means
     this family.
   - CRS: `CRS`, or a report number such as `RS20643`, `RL32418`, `R47000`, `IF11679`.
   Give the year range each family covers, read from the names.
3. If the names do not tell the family, and a PDF library is present (probe RT-03), read the first
   page of at most 20 files to classify them. Read no more than that.
4. Decide: `confirmed` when one root holds all three families. `likely` when the PDFs are spread
   over several roots; list each root with its counts and name the common parent if there is one.
   `not found` when no PDFs of these families are reachable; then say exactly where you looked, so
   Peter knows the corpus still has to be uploaded and where it could go (a volume if Step 5 found
   a schema, otherwise a DBFS or S3 path his platform team assigns).

## Step 9. The derived values

- **TARGET.** `UC_CATALOG.UC_SCHEMA` when both are `confirmed`. Otherwise `hive_metastore.HIVE_DB`.
  Mark it `likely`: prompt 2 makes the final choice after its write tests.
- **PREFIX.** `kb_`, unless tables starting with `kb_` already exist in TARGET. Then list them and
  propose `kbdoc_`.
- **PILOT_SCOPE.** Keep the default if CORPUS_ROOT holds files for it: names with `CVN`, `SCN`,
  `Ford`, `RS20643`. Count them. If there are none, propose the program or family with the most
  files across the most years, and say why.

## Step 10. Write `prompts/INPUTS.md`

Write `<NEW_UI_DIR>/prompts/INPUTS.md` in exactly this layout. Prompts 1, 2 and 3 read the three
fenced blocks as they are.

````
# Inputs for prompts 1, 2 and 3

Found by prompt 0 on <date> by <user>, on <cluster name, runtime, access mode>.
Status of this file: DRAFT, not yet confirmed by Peter.

## Prompt 1
```
NEW_UI_DIR   = ...
DEPLOY_REPO  = ...
LEGACY_HINTS = ...
```

## Prompt 2
```
NEW_UI_DIR    = ...
APP_NAME      = ...
HIVE_DB       = ...
UC_CATALOG    = ...
UC_SCHEMA     = ...
WAREHOUSE_ID  = ...
```

## Prompt 3
```
CORPUS_ROOT   = ...
TARGET        = ...
PREFIX        = ...
CHAT_ENDPOINT = ...
EMBED_ENDPOINT= ...
PILOT_SCOPE   = ...
```

## Evidence
| Input | Value | State | Evidence (statement or call, and what came back) | Other candidates |

## Extra facts for prompt 2
App URL, app service principal id, pipeline definition path, legacy environment variables,
all chat endpoints that answered, my groups, probe result files.

## Open items for Peter
Each `not found` and each `likely`: what to confirm or supply, and whom to ask, with request text.
````

A value in the state `not found` is written as an empty value after the `=`, never as a placeholder
word. A `likely` value is written, and its line in the evidence table says what would confirm it.

## Stop

Show Peter the three blocks, the evidence table and the open items. Ask him to correct any value
in the file and to change its status line to `CONFIRMED by Peter on <date>`. Do not start prompt 1,
2 or 3 yourself.
