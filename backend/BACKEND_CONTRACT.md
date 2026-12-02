# Backend contract of the front UI

Everything the front UI reads, writes or calls, taken from the code in `app/` at commit e36547f.
File and line references are to that code. This is the list to satisfy, in order, to move from
step 1 (no backend) to full function.

## 1. What each page needs

| Page | Works at step 1 (files) | Needs for full function |
|---|---|---|
| The stack, Impact, Brief, The ship | Yes, complete | Nothing more. With `DATA_BACKEND=uc` they read section 3 |
| Cost: Position, Cost composition, Estimate history, Budget execution | Yes, complete | Specialist run buttons read section 2 live |
| Audit: Gaps, Variances, Asset, Industrial base | Yes, complete | Specialist run buttons read section 2 live |
| Detail table (`/explore`) | Yes, four datasets from shipped extracts | Exhibit cells (`pdf_cells`) are read live only, section 2 |
| Ask the evidence (`/ask`) | Yes, answers by BM25 search over the shipped index | A chat endpoint with function tools (section 7); live SQL tool (section 2) |
| Specialist runs (buttons on Brief, Variances, Position, Execution, Gaps) | Yes, figures computed in code from extracts, no model stage | Live records (section 2), reasoning and checker endpoints (section 7) |
| Run log (`/runs`) | Yes, kept in memory until restart | Harness tables and user token (sections 4, 5, 8) |
| Brief readiness (`/mission`) | Yes, counts start at zero | `claim`, `variances`, `collection_requirements`, `file_c` live (section 2) |
| Work queue (`/work`) | Renders, read only | Harness tables, authority rule, user token (sections 4, 5, 8) |
| Answer a question (`/insight`) | Form works, reports that nothing was stored | Capture storage (section 6) |
| Sources, Method, Rules, Coverage | Yes, complete | Nothing more |

## 2. Tables read live (read only)

`api/live.py` `TABLES`. Name is `<catalog>.<schema>.<prefix><suffix>`. The app refuses any other table.

| Logical name | Suffix | Used by |
|---|---|---|
| transactions_2114 | srcv_fpds_2114_transactions | reconcile run, Ask |
| transactions_2116 | srcv_fpds_2116_transactions | reconcile run, Ask |
| file_c | srcv_file_c_2114 | residual run, readiness |
| file_c_2116 | srcv_file_c_2116 | Ask |
| subawards | srcv_subawards_2114 | Ask |
| pdf_tables | pdf_tables | Ask, exhibit lookup |
| pdf_cells | pdf_cells | Detail table, Ask |
| claim | claim | readiness, brief run |
| gate | gate | Ask |
| mechanism | mechanism | Ask |
| analyst_leads | analyst_leads | Ask |
| collection_requirements | collection_requirements | gap run, readiness |
| variances | variances | readiness, live check (`/api/live` reads one row of this) |

The `srcv_` names are read-only views over source tables (`ddl_reference/harness_source_views.sql`).
The app's service principal gets SELECT on these 13 and nothing else (`ddl_reference/grants_front_center.sql`).
On a Hive metastore the same grants are `GRANT USAGE ON SCHEMA`, `GRANT SELECT` and `GRANT READ_METADATA`.

## 3. Page documents (only when `AIRCARRIER_DATA_BACKEND=uc`)

One table `<prefix>serving_doc (name, doc, content_sha, built_at, published_by)` and 23 views
`<prefix>v_doc_<name>`, one per file in `app/data/*.json`. `ddl_reference/publish_serving_docs.py`
fills the table with the exact text of each JSON file and recreates the views. Names:
anchor_chain, asset, attribution, cap_history, clue_map, contracts, corpus, cost_categories,
delivery, equipment, estimate_history, federal_accounts, funding_streams, gaps, industrial,
layers, obligations, program, rules, sources, subawards, timeline, variances.

The value `uc` is a historical name. The code builds a three-part name and runs a SELECT. It works
against a Hive database when `AIRCARRIER_CATALOG=hive_metastore`, provided the warehouse resolves
that name (probe WH-03). Replacing a view can drop its grants. Grant SELECT again after every publish.

## 4. Harness tables (read and written)

`api/harness_sql.py` `_NAMES`. Name is `<catalog>.<schema>.<prefix>app_<name>`.
Sixteen tables and one view: exceptions, rule_register, rule_register_audit, proposals,
checker_verdicts, decisions, determinations, decision_attempts, agent_runs, agent_steps,
role_map, authority, rule_evals, model_runs, documents, metrics, and the view current_rules.
DDL: `ddl_reference/harness_ddl.sql` then `harness_authority.sql`.

Who writes. Never the app's service principal. Every write runs under the signed-in person's token,
so `current_user()` in the row is the person. The DDL itself is run once by a person or a job.

## 5. Statements that depend on newer platform features

These are the only places where the code may need a change in a workspace that lacks the feature.
The probe id says how to tell.

| Feature | Where | Probe | If the feature is missing |
|---|---|---|---|
| Table property `delta.feature.catalogManaged` | every CREATE TABLE in `harness_ddl.sql`, `harness_authority.sql` | HV-05, UC-05 | Remove the property from the DDL. Then BEGIN ATOMIC cannot write these tables. |
| `BEGIN ATOMIC` with DECLARE, SET, IF | `api/harness_sql.py` lines 175 to 234, `apply_block()` | WH-06, WH-07 | Rewrite as below, shape R1 |
| `BEGIN ATOMIC`, two statements | `api/si/store.py` lines 408 to 429, `decision_statement()` | WH-07 | Rewrite as below, shape R1 |
| `BEGIN ATOMIC`, all inserts of one run | `api/si/store.py` lines 447 to 456, `run_transaction()` | WH-07 | Rewrite as below, shape R2 |
| `is_account_group_member()` | `api/harness_sql.py` lines 95 and 244, `api/si/store.py` lines 238 and 422 | GR-01, WH-08 | Call `is_member()` instead, in all four places, and fill `role_map.uc_group` with workspace group names |
| Named parameter markers `:name` | every statement | WH-05 | No workaround in the app. Use a warehouse or runtime that supports them |
| Three-part names | `api/live.py` `fqn()`, `api/harness_sql.py` `tables()` | HV-00, WH-03 | Use a compute that resolves `hive_metastore.<db>.<table>` |

### Shape R1. A decision without a multi-table transaction

What must stay true. (1) The authority rule is tested inside the statement that writes the decision,
under the caller's token, with `current_user()`. (2) One proposal gets at most one decision.
(3) The same `request_id` sent twice writes once and returns the first outcome. (4) A refusal is on
the record. (5) The refusal reasons and their codes do not change.

How. The app sequences plain statements. No DECLARE, no IF.

1. Read: has this caller already sent this `request_id` for this proposal and action
   (`decision_attempts`)? If yes, return that row and write nothing.
2. Read: run `authority_check()` as it is today. It returns the code, reason, role, component,
   exception and owner.
3. Write the attempt row to `decision_attempts` (allowed or refused, with the code and reason).
4. If allowed, write the decision with one MERGE into `decisions`, keyed on `proposal_id`,
   `WHEN NOT MATCHED THEN INSERT`. The MERGE source is a SELECT that repeats the authority rule and
   the test that the proposal is still pending, so a caller who lost the role between step 2 and
   step 4 inserts nothing. MERGE reads the target, so two concurrent decisions on one proposal
   conflict in Delta and only one commits. A plain INSERT does not give that guarantee.
5. Check that the decision row with this `decision_id` exists. If not, report the refusal.
6. Project the decision, each statement safe to run again:
   `INSERT INTO determinations ... WHERE NOT EXISTS (same decision_id)` for an apply, then
   `UPDATE proposals SET status = ... WHERE proposal_id = :p AND status = 'pending' AND EXISTS (the decision)`.
7. Repair. A decision whose proposal is still pending means step 6 was interrupted. Run step 6
   for every such decision when the work queue loads. The decision row is the commit point.
   Everything after it is derived from it.

### Shape R2. Saving a run without a multi-table transaction

Insert the children first (`agent_steps`, `checker_verdicts`, `proposals`), each as
`INSERT ... SELECT ... WHERE NOT EXISTS` on its key, and insert the `agent_runs` row last. The
`agent_runs` row is the commit point. Check that every read of run-created proposals joins
`agent_runs`, so rows from an interrupted save are never shown. A second save of the same run
completes it without duplicates.

Keep the tests in `checks/` green after either rewrite (the command is in the README).
`test_si.py` has `test_run_is_one_transaction`, which asserts the BEGIN ATOMIC text. After shape R2
it must assert the new property instead: the `agent_runs` insert is the last statement, and every
insert is guarded by NOT EXISTS. Change that one test with the code, and say so in the report.

## 6. Files

| Variable | Source value | Used for | Without Unity Catalog volumes |
|---|---|---|---|
| `AIRCARRIER_KB_DIR` | a volume folder with `chunks.json`, `lexical.json` | a search index rebuilt by a job | Leave unset. The app uses `app/data/kb` (2,796 chunks, shipped) |
| `AIRCARRIER_CAPTURE_VOLUME` | a volume folder | Answer a question: stores the answer and up to three files (`main.py` `_store_capture`, `w.files.upload`) | Leave unset. The page says nothing was stored |

Replacement for captures when volumes do not exist. Write the capture record as one row of an
append-only Delta table `<prefix>app_captures` through the warehouse, under the person's token:
capture_id, captured_by (`current_user()`), captured_at, kind, body, gap_id, source, reliability,
credibility, attachment names and their base64 content (each file is already capped in size by the
route). This keeps attribution in the catalog. Change only `_store_capture`. Keep the route, its
validation and its messages.

## 7. Models

`api/agent.py`. A model is called by endpoint name at `POST /serving-endpoints/<name>/invocations`
with an OpenAI-style chat body, as the app's service principal. Three roles, each a primary and
comma-separated fallbacks: `AIRCARRIER_AGENT_MODEL` (needs function tools), `AIRCARRIER_REASONING_MODEL`
(JSON, no tools), `AIRCARRIER_CHECKER_MODEL` (JSON, no tools, a different model family where one exists).
The service principal needs Can query on each endpoint. `AIRCARRIER_SI_MODELS=off` removes the model
stages from specialist runs. With no reachable endpoint, Ask answers by search and says so.

## 8. Identity

The Apps proxy forwards `x-forwarded-email` (display only) and, when the app has the user
authorization scope `sql`, `x-forwarded-access-token`. Authority-bearing statements run through the
warehouse with that token (`api/identity.py`). Without the scope every such route refuses and says why.
The app never accepts a role from a request.

## 9. Environment variables

| Variable | Default in code | Meaning |
|---|---|---|
| AIRCARRIER_DATA_BACKEND | files | files or uc (section 3) |
| AIRCARRIER_CATALOG | aircarrier | catalog, or hive_metastore |
| AIRCARRIER_SCHEMA | default | schema or Hive database |
| AIRCARRIER_STORE_PREFIX | aircarrier_ | prefix of every object |
| AIRCARRIER_APP_INFIX | app_ | infix of the harness tables |
| DATABRICKS_WAREHOUSE_ID | empty | warehouse for every live statement |
| AIRCARRIER_SI_PERSIST | memory | memory or delta (section 4) |
| AIRCARRIER_SI_MODELS | on | off removes model stages |
| AIRCARRIER_SI_MAX_RUNS | 200 | runs kept in memory |
| AIRCARRIER_AGENT_MODEL, _FALLBACKS | source endpoint names | section 7 |
| AIRCARRIER_REASONING_MODEL, _FALLBACKS | source endpoint names | section 7 |
| AIRCARRIER_CHECKER_MODEL, _FALLBACKS | source endpoint names | section 7 |
| AIRCARRIER_KB_DIR | unset | section 6 |
| AIRCARRIER_CAPTURE_VOLUME | unset | section 6 |
| AIRCARRIER_ASK_VIA_MCP | unset | keep 0 in Advana FM |
| AIRCARRIER_MCP_APPS, AIRCARRIER_MCP_HOST_SUFFIX | source values | not used in Advana FM |
| AIRCARRIER_BRIEF_DATE | 2026-11-18 | date the brief counts down to |
| AIRCARRIER_FIGURE_WINDOW_HOURS | 26 | freshness window of a figure |

The source defaults for the model names are endpoints of the source workspace. They do not exist in
Advana FM. Set all three roles from probe MS-01, or set `AIRCARRIER_SI_MODELS=off`.
