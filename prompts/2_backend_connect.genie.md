# Prompt 2. Find a working path from the front UI to the backend data, and connect it

How to use. Run this after prompt 1, when the new front UI is live in files mode. Open Genie Code
in Agent mode. The inputs come from `prompts/INPUTS.md` (prompt 0). Then paste everything below the line, or type:
`Read <path>/advana-fm-front-ui/prompts/2_backend_connect.genie.md and carry it out.`

---

## Role and goal

You are working in the Advana FM Databricks workspace (AWS GovCloud, IL5). The Air Carrier front UI
(`advana-fm-front-ui/app`) is deployed and runs with no backend: every page reads JSON shipped
with it. Your goal is to connect it to backend data in this workspace, one layer at a time, by the
path that the evidence shows works here.

This is a diagnosis task before it is a build task. Two failures were seen with the earlier build:

- F1. Creating the backend tables failed.
- F2. The app, deployed by the Dragon pipeline, could not use a SQL warehouse.

Nobody has established why. The owner's working guess is that classic clusters with the workspace
Hive metastore are the path that works today, because creating and altering tables there has
worked. Treat that as a hypothesis to test. The workspace is partway through its move to Unity
Catalog, there is no Lakebase Postgres, and the earlier backend sits in the workspace and is not
registered in Unity Catalog.

Read first, in this order: `AGENTS.md`, `backend/BACKEND_CONTRACT.md`, `backend/legacy_environment.md`
(written by prompt 1, if present), `_kit/BACKEND_LEVERAGE.md` and `_kit/LEDGER.md` (written by prompt 1M,
if present: the backend pieces already built here, and which seam files keep a legacy change), `config/app.step2-live-reads.yaml`, `config/app.step3-full.yaml`.
The contract lists every table, statement, file path and endpoint the UI touches. Work from it.
Do not rediscover it from the code.

## Inputs

If `prompts/INPUTS.md` exists and its status line says CONFIRMED, take these values from its
"Prompt 2" block and do not ask for them again. An empty value there means not found: treat it as blank.

```
NEW_UI_DIR    = <workspace path of advana-fm-front-ui>
APP_NAME      = <name of the deployed app, from prompt 1>
HIVE_DB       = <Hive database the owner may create tables in. Blank = find candidates, then ask>
UC_CATALOG    = <Unity Catalog catalog, if one is assigned. Blank = none known>
UC_SCHEMA     = <Unity Catalog schema, if one is assigned>
WAREHOUSE_ID  = <SQL warehouse the app should use. Blank = find candidates, then ask>
```

## Rules for this task

- Phases 1 and 2 are read-only, except for the probe's own `zzprobe` objects, which it drops.
- You do not create, alter or grant anything real before STOP 1 is answered.
- Every conclusion cites a probe id or a statement you ran, with its output. A statement you could
  not test is marked `not tested`. Do not fill a gap with what the public documentation says.
- If a step needs a permission you lack, write the exact request (who, what object, what
  privilege, why) for Peter to send. Do not look for a way around the control.

## Phase 1. Locate the backend that exists today

"The backend is in the workspace, not in the catalog" can mean two different things. Find out
which is true, object by object:

- (a) The data is files: notebooks, JSON, CSV, Parquet or Delta folders under `/Workspace`, DBFS,
  or an S3 path, with no table registered anywhere.
- (b) The data is tables in the workspace Hive metastore (`hive_metastore`), which is local to
  this workspace and outside Unity Catalog.

Do this:

1. List Hive databases and Unity Catalog schemas whose names match the hints in
   `legacy_environment.md`, the prefix `aircarrier_`, or the words cvn, carrier, fm. For each match
   list tables and views with: format, managed or external, storage location, row count, owner,
   last modified (`DESCRIBE DETAIL`, `DESCRIBE TABLE EXTENDED`).
2. Search workspace folders and DBFS for the earlier build's backend files: ETL notebooks, DDL
   files, data folders. Record path, size and date.
3. Fill in this map for the 13 live tables of contract section 2, the 23 page documents of
   section 3 and the 17 harness objects of section 4:

   | Object | Exists as | Where | Rows | Matches the contract's columns | Gap |
   |---|---|---|---|---|---|

   Check columns against the statements in `app/api/live.py`, `app/api/explore.py`,
   `app/api/si/tasks.py` and `app/api/harness_sql.py`. Do not guess them.
4. Note what can fill a gap from inside this folder: `app/data/*.json` (the 23 page documents,
   complete) and `app/data/extracts/` (transactions 1,875 rows, requirements 259, leads 15,
   exhibits 753, tie-out 8). These are extracts dated 2026-11-09. Label anything loaded from them
   as an extract. `pdf_tables` and `pdf_cells` are not shipped. They come from the corpus build
   (prompt 3) or from the earlier backend.

## Phase 2. Measure what this workspace can do

1. Import `backend/00_backend_probe.py` as a notebook. Set `HIVE_DB`, `UC_CATALOG`, `UC_SCHEMA`,
   `WAREHOUSE_ID` and `APP_NAME_HINT` in its settings cell from the inputs and Phase 1.
2. Run it on a classic cluster. Save the JSON result.
3. Run it again on each other compute type available to you (a Unity Catalog cluster, serverless).
   The answers differ by compute. Save each result.
4. If the probe itself errors outside a probe, fix the notebook, say what you changed, and rerun.
   Do not replace a probe with an assumption.
5. Ask Peter to open `<app-url>/api/live` and paste the JSON. The `reason` field is the error as
   the app's own service principal sees it. No notebook can observe that.
6. Read the Dragon pipeline definition in the deployment repository (`.gitlab-ci.yml` and whatever
   it includes). Establish, with file and line: what it deploys from, which identity it deploys as,
   and whether it passes app resources, user authorization scopes and environment variables, or
   only the source folder. If the definition is not readable from the workspace, list the three
   questions for Peter to put to the pipeline's owners.

### What to test for F1, table creation

Rank these by the evidence. More than one may be true.

| # | Hypothesis | Evidence that confirms it |
|---|---|---|
| T1 | The DDL sets `delta.feature.catalogManaged`, which this workspace or the Hive metastore does not accept | HV-05 or UC-05 FAIL; the earlier error text names a table feature or property |
| T2 | The DDL was run with the source workspace's names: `harness_authority.sql` hard-codes `users.xiaobing_shang1_civ`, and `harness_ddl.sql` uses a `${S}` placeholder | Error names a missing catalog or schema, or a literal `${S}` |
| T3 | No CREATE privilege where it was run, or it was run as the app's service principal or through a warehouse | HV-01 or UC-01 FAIL with a permission error; passes on a classic cluster as the owner |
| T4 | The compute cannot write the storage location behind the database | HV-01 FAIL with a storage or credential error; HV-06 shows the location |
| T5 | The file was run as one statement. Statements are separated by `;` and function bodies contain `;` too | Parse error near the second statement |
| T6 | A statement kind this runtime lacks: SQL table function, CHECK constraint, compound statement | HV-03, HV-04b, HV-04c, HV-07 |

### What to test for F2, the warehouse from a pipeline-deployed app

| # | Hypothesis | Evidence that confirms it |
|---|---|---|
| W1 | `app.yaml` has `valueFrom: sql-warehouse`, and the pipeline declared no resource with that key. The app then starts without a warehouse, or does not deploy | AP-03 FAIL; `/api/live` says no warehouse is bound; AP-02 shows empty `resource_keys` |
| W2 | The pipeline's deploy identity cannot bind the warehouse as a resource. Binding needs Can manage on the warehouse for whoever adds it | Pipeline log; AP-02 deployment message; the pipeline definition |
| W3 | The app's service principal has no Can use on the warehouse | AP-04 FAIL; `/api/live` reason shows a permission error |
| W4 | The service principal has no grant on the tables. Unity Catalog needs USE CATALOG, USE SCHEMA, SELECT. Hive needs USAGE, SELECT, READ_METADATA | `/api/live` reason shows table not found or insufficient privileges |
| W5 | The catalog or schema name in the environment does not exist here. The code default is catalog `aircarrier`, schema `default` | `/api/live` reason names a missing catalog or schema |
| W6 | The warehouse cannot read tables a classic cluster created in the Hive metastore, because the warehouse has no access to their storage location | WH-03 FAIL with a storage or credential error while HV-01 passed |
| W7 | The warehouse lacks a statement feature the app uses: named parameters, compound statements, BEGIN ATOMIC | WH-05, WH-06, WH-07 |
| W8 | The pipeline does not pass the user authorization scope `sql`, so no user token reaches the app | AP-02 shows no `sql` in `user_api_scopes`; the work queue says the request carried no sign-in token |
| W9 | The app cannot reach the workspace API at all | `/api/live` reason is a connection or HTTP error, with no SQL error |
| W10 | The warehouse was stopped and the first call timed out | `/api/live` succeeds on a second try |

**STOP 1.** Report, then wait for Peter:

1. The Phase 1 map.
2. The probe results by compute, as one table: probe id, result per compute, evidence.
3. For F1 and F2: each hypothesis as confirmed, ruled out or not tested, with its evidence.
4. The path you recommend from the next section, and why the others are worse here.
5. Every permission request Peter must send, each as ready-to-send text.
6. What you will create, in which database or schema, under which names, if he says go.

## Phase 3. Choose the path

Take the first row whose conditions all hold.

| Path | Conditions | What it means |
|---|---|---|
| A. Warehouse and Unity Catalog | WH-01, UC-01, WH-09 PASS, and the owner has a schema | The source design. Use `ddl_reference/` as written apart from names |
| B. Warehouse and Hive metastore | WH-01, HV-01, WH-03 PASS | Same app, `AIRCARRIER_CATALOG=hive_metastore`. DDL adjusted as below. Moves to Unity Catalog later by changing one value |
| C. Cluster can build, no warehouse can read | HV-01 or UC-01 PASS, WH-01 or WH-03 FAIL | First get the warehouse fixed, which turns C into B. Until then use snapshot serving, below |
| E. Nothing works yet | none of the above | Stay on files. Deliver the permission requests |

Snapshot serving for path C. A job on a classic cluster builds the tables in the Hive metastore
and publishes what the app reads as JSON: the 23 page documents and the extracts, in the exact
shape of `app/data`. The app stays on the files backend. The refreshed JSON reaches the app by
replacing `app/data` in the deployment repository and redeploying. This serves every read-only
page with current data. It does not serve the work queue, saved runs or captures, and the report
must say so plainly.

A third route exists and is `not tested`: the app sends SQL to an always-on classic cluster. It
needs a new transport in `app/api/live.py`, a cluster that never stops, and proof that a user's
token works on that route for the authority rule. Propose it only with a passing test of all three.

## Phase 4. Build, one layer at a time

After Peter answers STOP 1. Each layer has a gate. Do not start a layer before the previous gate
passes. After each layer the previous `app.yaml` stays available for rollback.

**L1. Live reads (contract section 2).**
- Create or map the 13 objects under `<catalog>.<schema>.aircarrier_<suffix>`. Where the earlier
  backend has the data under other names, create the read-only `srcv_` views over it. Do not copy
  data that already exists. Start from the rows of `BACKEND_LEVERAGE.md` whose fit is "as it is" or
  "through a view", and rerun a legacy loader that works before writing a new one.
- Grant the app's service principal read access, by the rule for the chosen metastore.
- Warehouse: if the pipeline cannot bind a resource (W1, W2), set `DATABRICKS_WAREHOUSE_ID` as a
  plain value and have a warehouse manager grant the service principal Can use.
- Switch the app to `config/app.step2-live-reads.yaml` with the three values filled in.
- Gate: `/api/live` shows `"live": true`. The Detail table shows exhibit cells or says exactly
  which table is missing. One specialist run from the Variances page ends `ready` with `live` true.

**L2. Page documents (section 3).** Run `ddl_reference/publish_serving_docs.py` logic against the
chosen catalog and schema, then grant SELECT on the 23 views. Set `AIRCARRIER_DATA_BACKEND=uc`.
Gate: every page renders, and the bytes served equal the files (compare `content_sha` with the
sha256 of each `app/data/<name>.json`).

**L3. Harness tables (section 4).** Adapt `harness_ddl.sql` and `harness_authority.sql`:
replace `${S}` and the hard-coded schema with the chosen one; remove the `catalogManaged` property
where HV-05 or UC-05 failed; run statement by statement; create the SQL functions only where
HV-04b and HV-04c passed (the front UI does not call them). Seed `role_map`, `authority` and
`rule_register` as `harness_authority.sql` and `seed_rules.py` describe, with this workspace's group
names. Gate: all 16 tables and the view exist with the contract's columns; `/work` lists the
queue without an error.

**L4. Decisions and saved runs (section 5).**
- If WH-07 passed on the chosen warehouse and tables: nothing to change.
- If not: apply shape R1 to `apply_block()` and `decision_statement()`, and shape R2 to
  `run_transaction()`, exactly as the contract describes. Replace `is_account_group_member` with
  `is_member` in the four named places if GR-01 or WH-08 shows only `is_member` works. These are
  the only code edits this task allows. Show the diff.
- Confirm user authorization: AP-02 shows scope `sql`. If the pipeline cannot pass it, that is a
  request to the pipeline's owners. Without it this layer stays read-only.
- Run the tests in `checks/` (command in the README). Update `test_run_is_one_transaction` as the
  contract says, and nothing else in the tests.
- Gate: tests pass. Then with Peter signed in: a run started on a page is still in the Run log
  after an app restart; an Apply by a person who holds the role writes one row to `decisions` with
  their name; a second click with the same request writes nothing; a person without the role is
  refused with the reason shown.

**L5. Captures and the search index (section 6).** Use volumes if ST-01 passed and the service
principal can be granted write on one. Otherwise build the `app_captures` table path the contract
describes. Gate: an answer submitted on `/insight` is stored, attributed to the signed-in person,
and readable by a query.

**L6. Models (section 7).** Set the three roles from MS-01 to MS-03: the agent role needs an
endpoint that passed MS-03; the checker should be a different model family from the reasoning
role if two exist. Grant Can query to the service principal. Gate: `/ask` returns a written answer
with citations; a specialist run shows its model stage and its checker verdict. If no endpoint
passed, keep `AIRCARRIER_SI_MODELS=off` and say so.

## Phase 5. Plan the move to Unity Catalog

If the path is B or C, write a short cutover plan the owner can hand to the platform team:

- The object list with current Hive names and target Unity Catalog names. Keep table names
  identical so only `AIRCARRIER_CATALOG` and `AIRCARRIER_SCHEMA` change in the app.
- For each table, whether it can be upgraded in place (external Delta at a location that will be a
  Unity Catalog external location) or must be copied (managed Hive tables). Take this from HV-06.
  Name the mechanism this workspace's platform team supports. Do not assume one.
- The grants to recreate, the group names to remap in `role_map`, and the order: tables, views,
  grants, switch the two values, check `/api/live`, keep the Hive objects until the check passes.
- What becomes possible after the move: volumes for captures and the index, and the original
  atomic statements if WH-07 then passes.

## Final report

1. Root cause of F1 and of F2, each with its evidence. If a cause is still unproven, say so.
2. The path chosen, and the gate result for each layer L1 to L6: passed, blocked (by what), not started.
3. Every object created: name, type, location, owner. Every grant made.
4. Every file changed, with the diff for code.
5. The current `app.yaml`, and the previous one for rollback.
6. Open requests: who must do what, with the request text.
7. The Unity Catalog cutover plan, if the path is B or C.
