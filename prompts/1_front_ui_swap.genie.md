# Prompt 1. Replace the legacy front UI with the new front UI layer

How to use. This prompt sets the legacy front UI aside whole. If the legacy holds work worth keeping
(a working pipeline setup, backend scripts, files changed by hand), use `1M_merge_legacy.genie.md`
instead. Run prompt 0 first; it finds the inputs and writes `prompts/INPUTS.md`. Then open Genie
Code in Agent mode in the Advana FM workspace and either paste everything below the line, or type:
`Read <path>/advana-fm-front-ui/prompts/1_front_ui_swap.genie.md and carry it out.`

---

## Role and goal

You are working in the Advana FM Databricks workspace (AWS GovCloud, IL5). A folder named
`advana-fm-front-ui` has been uploaded. It holds the new front UI of the Air Carrier program cost
product: a FastAPI and Jinja app, 141 files, in `app/`.

Your goal: find the legacy version of this front UI in this workspace, set it aside, put the new
`app/` in its place without changing one byte of its layout, and prove the result starts and renders
every page with no backend. Connecting the backend is a separate task (prompt 2). Do not start it here.

First read `AGENTS.md` in the uploaded folder. Its rules apply to every step. Then read `README.md`
and `MANIFEST.json`.

## Inputs

If `prompts/INPUTS.md` exists and its status line says CONFIRMED, take these values from its
"Prompt 1" block and do not ask for them again. An empty value there means not found: treat it as blank.

```
NEW_UI_DIR   = <workspace path of the uploaded advana-fm-front-ui folder>
DEPLOY_REPO  = <workspace path of the GitLab Git folder the Dragon pipeline deploys from. Blank = find it>
LEGACY_HINTS = aircarrier, air-carrier, front-center, ops-center, the-one-hub, cvn, carrier
```

## Step 1. Check what was uploaded

1. If `NEW_UI_DIR/app` exists, run `tools/verify_tree.py` on it:
   `python <NEW_UI_DIR>/tools/verify_tree.py <NEW_UI_DIR>/app <NEW_UI_DIR>/MANIFEST.json`
2. If only `NEW_UI_DIR/upload-pack` arrived, open `upload-pack/install_front_ui.py` as a notebook,
   attach a cluster, run all. It rebuilds `app/` and checks every hash.
3. Gate G1: the result is PASS with 141 files, and `app/templates` holds 29 files that all end in
   `.html`. If a template has lost its extension, a workspace import turned it into a notebook.
   Do not repair by renaming. Rebuild from the pack with the installer notebook.

Do not go on until G1 passes.

## Step 2. Find the legacy front UI

Search, read only:

1. Workspace folders and Git folders whose path or content matches `LEGACY_HINTS`. Look for
   `app.yaml`, `main.py`, `streamlit`, `pages/`, `templates/`, `databricks.yml`, `.gitlab-ci.yml`.
2. Deployed apps. In a notebook cell:
   `from databricks.sdk import WorkspaceClient; w = WorkspaceClient(); r = w.api_client.do("GET", "/api/2.0/apps")`
   For each app whose name matches a hint record: name, URL, status, `active_deployment.source_code_path`,
   `resources`, `user_api_scopes`, `service_principal_client_id`, the last deployment status message.
3. For each candidate folder record: path, what it is (FastAPI app, Streamlit app, notebook
   dashboard, other), file count, newest modification date, whether it is inside a Git folder and on
   which branch, whether a deployed app points at it.
4. Read the legacy `app.yaml` and any pipeline files. Record every environment variable name and
   value. Mask anything that looks like a secret. These values (catalog, schema, warehouse id,
   endpoint names, volume paths) are inputs for prompt 2. Save them to
   `NEW_UI_DIR/backend/legacy_environment.md`. Do not copy them into the new `app.yaml` yet.
5. List what the legacy UI has that the new one does not: pages, data files, Advana-specific
   settings. Do not port any of it. List it for Peter to decide.

**STOP 1.** Show: the candidate table, which folder you judge to be the legacy front UI and why,
which deployed app uses it, the exact target path where the new `app/` will go, and where the
legacy files will be set aside. Wait for Peter to answer "go".

## Step 3. Set the legacy UI aside

- If the legacy UI is in a Git folder: create a branch `front-ui-swap-<yyyymmdd>`. On that branch the
  legacy files may be removed from the app's source folder, because Git history keeps them. Do not
  touch `main` or any other branch.
- If it is a plain workspace folder: move it to a sibling folder named
  `_legacy_front_ui_<yyyymmdd>`, outside the path the pipeline deploys. Move, do not delete.
- Leave every pipeline file where it is: `.gitlab-ci.yml`, Dragon configuration, `databricks.yml`,
  repository README. If the pipeline expects a file inside the app folder that the new `app/` does
  not have, keep that file and name it in the report.
- Do not stop or delete the deployed app. It keeps serving the old deployment until the new one is
  deployed.

## Step 4. Put the new front UI in place

1. Copy `NEW_UI_DIR/app` into the target path so that `main.py`, `app.yaml`, `requirements.txt`,
   `api/`, `templates/`, `static/`, `data/` and `_ops/` sit directly in the folder the app is
   deployed from. Copy with file operations on a cluster (`shutil.copytree`). Do not use a
   workspace import, and do not open and re-save any file.
2. Keep `app.yaml` exactly as shipped (step 1, files mode). It names no warehouse, model, volume or
   resource, so it cannot fail on a missing grant. If the legacy `app.yaml` used a different start
   command or port and the pipeline depends on it, report the difference and ask. Do not guess.
3. Run `tools/verify_tree.py` on the target path. Gate G2: PASS, 141 files. Extra files are allowed
   only if they are pipeline files named in Step 3.

## Step 5. Prove it runs before it is deployed

On the attached cluster:

```
%sh
python <NEW_UI_DIR>/tools/smoke_test.py <target path> --json /tmp/front_ui_smoke.json
```

The test starts the app with the environment from its `app.yaml`, fetches every page and API,
follows every link and static file, posts one capture and one specialist run, and stops the app.

Gate G3: `RESULT: 40 of 40 checks passed`.

If `fastapi`, `uvicorn` or `jinja2` is missing on the cluster, install from the internal package
index only (`%pip install fastapi uvicorn jinja2`). If the index does not carry them, do not look
elsewhere. Record G3 as `not run: packages unavailable on the cluster` and continue. The deployed
app has its own environment, and Step 7 checks it there.

## Step 6. Deploy

Deployment goes through the Dragon pipeline. You probably cannot run it.

- Prepare everything up to the push: the branch, a commit with the message
  `Front UI: replace legacy with new front UI layer (source commit e36547f), files mode`, and a
  list of the changed paths.
- Tell Peter exactly what to do next: where to click or what to run, on which branch, and what the
  pipeline should show when it succeeds.
- If the app build fails on package installation, replace `requirements.txt` with
  `NEW_UI_DIR/config/requirements.no-index.txt` and say why in the commit message.
- Only if Peter says the app may be deployed straight from the workspace, do that with the Apps API
  and report the deployment id and status.

## Step 7. Check the deployed app

Ask Peter to open these in the browser and paste what each shows. You cannot reach an app URL from
a notebook with a notebook token.

| Open | Expect |
|---|---|
| `<app-url>/healthz` | `ok` |
| `<app-url>/api/_diag` | `template_dir_exists` true, 29 names in `templates_found`, all ending `.html` |
| `<app-url>/` | The stack page, styled, with the menu: The stack, Impact, Brief, The ship, Cost, Audit, Dive deeper, Answer a question |
| `<app-url>/api/live` | `"live": false` and a reason that says no warehouse is bound. Correct for step 1 |
| `<app-url>/explore` | The detail table with rows, and a note that it reads the shipped extracts |

If something is wrong:

| Symptom | Cause | Fix |
|---|---|---|
| Every page says a template is not in this deployment | `.html` files were imported as notebooks, or `templates/` did not travel | Rebuild from the pack with the installer notebook, deploy again |
| Pages render with no styling | `static/` did not travel, or a proxy path changed | Compare `/api/_diag` with `MANIFEST.json` |
| Build fails while installing packages | Pinned versions are not in the allowed index | Use `config/requirements.no-index.txt` |
| App does not start, log shows a resource or `valueFrom` error | The deployed `app.yaml` is not the shipped one | Restore the shipped `app.yaml` |
| 502 or the app never becomes available | Start command or port differs from what the platform expects | Compare with the legacy `app.yaml`; report, do not guess |

## Do not

- Do not restyle, reword, reorder or "improve" any page. A visual difference from the source is a defect.
- Do not add a warehouse, a model endpoint, a volume or a `valueFrom` line in this task.
- Do not bring over MCP A Creator or any MCP server.
- Do not delete the legacy folder. After Peter confirms the new UI is live and correct, ask whether
  to delete it, and delete only on a yes.

## Report

End with one table: gate (G1, G2, G3, deployed checks), result, evidence. Then three short lists:
what you changed (paths), what you set aside (paths), what Peter must do (each with where and how).
Then the legacy-only items from Step 2.5 that need his decision.
