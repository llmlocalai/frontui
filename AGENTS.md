# Standing rules for an AI coding agent working in this folder

This folder is the Air Carrier front UI, packaged for Advana FM (Databricks on AWS GovCloud, IL5).
Genie Code and any other agent: read this file before every task here. The task prompts in
`prompts/` assume these rules and do not repeat them.

## Fixed

1. **`app/` is the product, and its look does not change.** It is 141 files, each listed with its
   sha256 in `MANIFEST.json`, copied from the source repository at commit e36547f. Do not edit
   `templates/`, `static/`, `data/`, `api/charts.py`, or the page routes and menu in `main.py`.
   Layout, wording, colors, fonts, charts and navigation stay exactly as shipped.
2. **What may change.** `app/app.yaml`, `app/requirements.txt`, and the backend statements that
   `backend/BACKEND_CONTRACT.md` sections 5 and 6 name. Nothing else without asking Peter.
3. **Same framework.** FastAPI, Jinja templates, server-rendered SVG, no build step. Do not convert
   any part to Streamlit, Dash, Gradio, React or a notebook dashboard.
4. **Nothing leaves the workspace.** No CDN, no public model API, no public package index, no
   telemetry, no test call to an outside address. Models are reached only through serving
   endpoints in this workspace. Packages come only from the index Advana FM allows.
5. **Out of scope.** MCP A Creator, `mcp-server-creator`, the MCP servers and the MCP host. Keep
   `AIRCARRIER_ASK_VIA_MCP` at `"0"`. Do not rebuild them and do not remove the pages that describe them.
6. **Destructive statements.** Never DROP, TRUNCATE, DELETE FROM, INSERT OVERWRITE, VACUUM or
   `dbutils.fs.rm` anything this task did not create. Test objects are named `<prefix>zzprobe_*`.
   Legacy files are moved aside, and deleted only after Peter says so in the chat.
7. **Privileges.** The app's service principal reads. It never gets CREATE or MODIFY. Tables are
   created by a person or a job. Decisions and saved runs are written under the signed-in person's
   token, so the row names the person.
8. **Money** is DECIMAL or a string from the database to the page. Never a float.
9. **Secrets.** Never print a token, a secret value or a credential in a URL.

## How to work

- **Measure, then decide.** IL5 runs behind the commercial release. A feature in the public
  documentation may be absent here. Test it before relying on it, and keep the test output.
- **Evidence.** For each finding give the statement or call you ran and what came back. Mark every
  statement you did not test as `not tested`.
- **Smallest step.** Change one thing, run the named check, then go on. Keep the previous working
  `app.yaml` until the new one passes.
- **Stop points.** Each prompt names the points where you report and wait. Do not pass one on your
  own judgment.
- **A merge in progress.** If a folder `_kit` with a `LEDGER.md` exists, the new front UI is being
  merged into a legacy version file by file. Read the ledger first. Change app files only through
  the kit's `apply()`, so every change has a backup and can be rolled back.
- **When blocked** by a permission or a missing feature, do not work around the control. Report
  what is needed, from whom, and the exact request text Peter can send.

## Known, from the owner, as of 2026-12-01

- Advana FM is partway through its move to Unity Catalog. Classic clusters and the workspace Hive
  metastore are still in use. Creating and altering tables from a classic cluster in the Hive
  metastore has worked for the owner.
- There is no Lakebase Postgres.
- Apps are deployed from a GitLab repository by the Dragon pipeline. Files reach the workspace by
  manual upload.
- The backend of the earlier build sits in the workspace, and it is not registered in Unity Catalog.
- Two failures were seen with the earlier build: creating the backend tables, and using a SQL
  warehouse from an app deployed by the pipeline.
- Published for this region when last checked (2026-11-07): Databricks Apps with user authorization,
  Genie Code, and Vector Search standard endpoints are offered. Vector Search full-text search,
  storage-optimized endpoints and Lakebase are not. Confirm each by test.

## Not known, must be measured

- Which serving endpoints exist, and whether any supports function tools or embeddings.
- Whether Unity Catalog volumes are usable yet, and from which compute.
- Which SQL warehouses exist, their type and SQL version, and who may use or manage them.
- Whether a warehouse can read tables that a classic cluster created in the Hive metastore.
- Whether `BEGIN ATOMIC`, SQL compound statements and `ai_query` work here.
- What the Dragon pipeline passes to the app: resources, user authorization scopes, environment.
- Which Python packages the internal index carries.

`backend/00_backend_probe.py` measures most of this list. Run it before choosing a backend path.
