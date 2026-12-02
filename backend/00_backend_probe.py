# Databricks notebook source
# MAGIC %md
# MAGIC # Backend probe for the Air Carrier front UI
# MAGIC
# MAGIC **Purpose.** Measure what this workspace can do, so the backend path is chosen from evidence.
# MAGIC Each probe asks one question, runs one small test, and records PASS, FAIL, SKIP or INFO with the
# MAGIC evidence or the error text. The last cells print a decision and save the results as JSON.
# MAGIC
# MAGIC **What it touches.**
# MAGIC - Reads: catalog and database lists, warehouse list, app list, serving endpoint list.
# MAGIC - Writes (only when `RUN_WRITE_PROBES = True`): objects named `<prefix>zzprobe_<run id>_*` in the
# MAGIC   database or schema you name, one small file in DBFS `/tmp`, one small file beside this notebook.
# MAGIC   The cleanup cell drops every object and file this run created. It drops nothing else.
# MAGIC - Models (only when `RUN_MODEL_PROBES = True`): one request of a few tokens to at most four
# MAGIC   serving endpoints inside this workspace.
# MAGIC - It makes no call to any address outside this workspace. In an accredited environment an attempt
# MAGIC   to reach a public endpoint can itself be a finding, so there is no egress test here.
# MAGIC
# MAGIC **How to run.** Attach a classic cluster. Fill in the settings cell. Run all. Then run it a second
# MAGIC time on a different compute type if one exists (serverless, or a Unity Catalog cluster), because the
# MAGIC answers differ by compute. Keep each JSON result.

# COMMAND ----------

# Settings. Fill in what you know. A blank value makes the matching probes SKIP and say what to set.
HIVE_DB = ""            # Hive metastore database to test in, for example aircarrier_dev. Blank = skip Hive write probes.
UC_CATALOG = ""         # Unity Catalog catalog to test in. Blank = skip Unity Catalog write probes.
UC_SCHEMA = ""          # Unity Catalog schema to test in.
WAREHOUSE_ID = ""       # A SQL warehouse id. Blank = test up to three warehouses that are already RUNNING.
                        # A stopped warehouse is started only if you name it here.
APP_NAME_HINT = "aircarrier"   # Apps whose name contains this text are inspected in detail.
STORE_PREFIX = "aircarrier_"
RUN_WRITE_PROBES = True
RUN_MODEL_PROBES = True

# COMMAND ----------

import datetime
import importlib.util
import json
import os
import re
import sys
import time
import uuid

RUN = uuid.uuid4().hex[:8]
RESULTS: list[dict] = []
CREATED: list[tuple[str, str]] = []     # (kind, name) of every object this run made, for cleanup
STATE: dict = {}


def rec(pid, area, question, result, evidence="", means="", target=""):
    row = {"id": pid, "area": area, "question": question, "result": result,
           "evidence": str(evidence)[:600], "means": means, "target": target}
    RESULTS.append(row)
    print(f"[{result:<4}] {pid:<6} {question}" + (f"  ({target})" if target else ""))
    if evidence:
        print(f"         {str(evidence)[:300]}")
    return row


def attempt(pid, area, question, fn, means="", target=""):
    """Run one probe. fn returns evidence text, or (result, evidence). An exception is a FAIL."""
    try:
        out = fn()
        result, evidence = out if isinstance(out, tuple) else ("PASS", out)
    except Exception as exc:  # noqa: BLE001 - the error text is the finding
        result, evidence = "FAIL", f"{type(exc).__name__}: {str(exc)[:400]}"
    rec(pid, area, question, result, evidence, means, target)
    return result == "PASS"


def skip(pid, area, question, why, means=""):
    rec(pid, area, question, "SKIP", why, means)
    return False


def q(sql):
    return spark.sql(sql).collect()  # noqa: F821


def one(sql):
    rows = q(sql)
    return rows[0][0] if rows else None


_W = None


def api(method, path, body=None, query=None):
    """One REST call to this workspace. Uses the SDK's raw client, which every SDK version has.
    Falls back to the notebook's own token when the SDK cannot be imported."""
    global _W
    try:
        if _W is None:
            from databricks.sdk import WorkspaceClient
            _W = WorkspaceClient()
        return _W.api_client.do(method, path, query=query, body=body) or {}
    except ImportError:
        import urllib.parse
        import urllib.request
        ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()  # noqa: F821
        url = ctx.apiUrl().get() + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        req = urllib.request.Request(url, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + ctx.apiToken().get(),
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 - workspace URL only
            raw = r.read()
        return json.loads(raw) if raw else {}


def conf(key, default="(not set)"):
    try:
        return spark.conf.get(key)  # noqa: F821
    except Exception:  # noqa: BLE001
        return default


print("probe run id:", RUN)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. This compute, this identity

# COMMAND ----------

def _runtime():
    info = {"runtime": conf("spark.databricks.clusterUsageTags.sparkVersion"),
            "cluster_id": conf("spark.databricks.clusterUsageTags.clusterId"),
            "access_mode": conf("spark.databricks.clusterUsageTags.dataSecurityMode"),
            "unity_catalog_enabled": conf("spark.databricks.unityCatalog.enabled"),
            "table_acls_enabled": conf("spark.databricks.acl.dfAclsEnabled"),
            "is_serverless": os.environ.get("IS_SERVERLESS", "(not set)"),
            "python": sys.version.split()[0]}
    STATE["runtime"] = info
    return "INFO", json.dumps(info)


attempt("RT-01", "runtime", "Which runtime and access mode is this notebook running on", _runtime,
        means="A cluster whose access mode is NONE or LEGACY_* cannot read Unity Catalog. "
              "Results below apply to this compute only.")


def _identity():
    STATE["user"] = one("SELECT current_user()")
    return "INFO", f"current_user() = {STATE['user']}"


attempt("RT-02", "runtime", "Who does SQL run as on this compute", _identity)


def _packages():
    names = ["fastapi", "uvicorn", "jinja2", "databricks.sdk", "databricks.sql", "mlflow",
             "pypdf", "pdfplumber", "fitz", "pdfminer", "pytesseract", "PIL", "rank_bm25",
             "numpy", "pandas", "pyarrow", "tiktoken", "sentence_transformers"]
    have, lack = [], []
    for n in names:
        try:
            (have if importlib.util.find_spec(n) else lack).append(n)
        except (ImportError, ValueError):
            lack.append(n)
    idx = os.environ.get("PIP_INDEX_URL", "")
    idx = re.sub(r"//[^@/]+@", "//***@", idx) or "(PIP_INDEX_URL not set)"   # never print a credential
    return "INFO", f"present: {', '.join(have)} | absent: {', '.join(lack)} | pip index: {idx}"


attempt("RT-03", "runtime", "Which Python packages are already on this compute", _packages,
        means="fitz is PyMuPDF. An absent package must come from the internal package index, "
              "or the build must use one that is present.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Metastores: Unity Catalog and the workspace Hive metastore

# COMMAND ----------

def _catalogs():
    cats = [r[0] for r in q("SHOW CATALOGS")]
    STATE["catalogs"] = cats
    return "INFO", f"{len(cats)} catalogs: {', '.join(cats[:25])}"


attempt("MT-01", "metastore", "Which catalogs does this compute see", _catalogs,
        means="Only spark_catalog or hive_metastore listed means this compute has no Unity Catalog.")

STATE["uc_attached"] = attempt(
    "MT-02", "metastore", "Is a Unity Catalog metastore attached to this compute",
    lambda: f"current_metastore() = {one('SELECT current_metastore()')}",
    means="FAIL here means Unity Catalog is not usable from this compute. It may still be usable "
          "from a SQL warehouse or a different cluster; see WH-09.")


def _hive_dbs():
    try:
        dbs = [r[0] for r in q("SHOW SCHEMAS IN hive_metastore")]
        how = "SHOW SCHEMAS IN hive_metastore"
    except Exception:  # noqa: BLE001 - older compute without the hive_metastore catalog name
        dbs = [r[0] for r in q("SHOW DATABASES")]
        how = "SHOW DATABASES"
    hits = [d for d in dbs if any(k in d.lower() for k in ("aircarrier", "cvn", "carrier", "fm_"))]
    return "INFO", f"{len(dbs)} Hive databases via {how}. Names that look related: {', '.join(hits[:20]) or 'none'}"


attempt("MT-04", "metastore", "Which Hive metastore databases exist", _hive_dbs)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Can this compute create and change the backend tables
# MAGIC The same suite runs against the Hive database and against the Unity Catalog schema, when each is named.

# COMMAND ----------

def ddl_suite(pfx, area, ns):
    """pfx HV or UC. ns is the namespace in front of the table name, such as hive_metastore.mydb."""
    base = f"{ns}.{STORE_PREFIX}zzprobe_{RUN}"
    t = base + "_t"

    def create():
        q(f"""CREATE TABLE {t} (
                id STRING NOT NULL, amt DECIMAL(20,2), tags MAP<STRING,STRING>,
                items ARRAY<STRUCT<name:STRING, n:INT>>, at TIMESTAMP) USING DELTA""")
        CREATED.append(("TABLE", t))
        return f"created {t}"

    if not attempt(f"{pfx}-01", area, "Create a Delta table with the column types the harness tables use",
                   create, target=ns,
                   means="FAIL: read the error. A permission error means you lack CREATE on this "
                         "database or schema. A storage error means this compute cannot write to the "
                         "location behind it."):
        return None

    def dml():
        q(f"INSERT INTO {t} VALUES ('a', 1.25, map('k','v'), array(named_struct('name','x','n',1)), current_timestamp())")
        q(f"UPDATE {t} SET amt = 2.50 WHERE id = 'a'")
        q(f"""MERGE INTO {t} d USING (SELECT 'b' AS id, CAST(3.75 AS DECIMAL(20,2)) AS amt) s ON d.id = s.id
              WHEN MATCHED THEN UPDATE SET amt = s.amt
              WHEN NOT MATCHED THEN INSERT (id, amt) VALUES (s.id, s.amt)""")
        return f"rows now {one(f'SELECT count(*) FROM {t}')}, sum {one(f'SELECT sum(amt) FROM {t}')}"

    attempt(f"{pfx}-02", area, "INSERT, UPDATE and MERGE on that table", dml, target=ns)

    def alter():
        q(f"ALTER TABLE {t} ADD COLUMNS (note STRING)")
        q(f"ALTER TABLE {t} ADD CONSTRAINT zz_amt_nonneg CHECK (amt >= 0)")
        return "added a column and a CHECK constraint"

    attempt(f"{pfx}-03", area, "ALTER TABLE: add a column and a CHECK constraint", alter, target=ns)

    def view():
        q(f"CREATE VIEW {base}_v AS SELECT id, amt FROM {t}")
        CREATED.append(("VIEW", base + "_v"))
        return f"view returns {one(f'SELECT count(*) FROM {base}_v')} rows"

    attempt(f"{pfx}-04a", area, "Create a view over the table", view, target=ns,
            means="The app reads its page documents and source data through views.")

    def scalar_fn():
        q(f"CREATE FUNCTION {base}_f(x STRING) RETURNS STRING RETURN upper(x)")
        CREATED.append(("FUNCTION", base + "_f"))
        got = one("SELECT " + base + "_f('ok')")
        return f"function returns {got}"

    attempt(f"{pfx}-04b", area, "Create a SQL scalar function", scalar_fn, target=ns)

    def table_fn():
        q(f"""CREATE FUNCTION {base}_tf(x STRING) RETURNS TABLE (id STRING, amt DECIMAL(20,2))
              RETURN SELECT id, amt FROM {t} WHERE id = x""")
        CREATED.append(("FUNCTION", base + "_tf"))
        got = one("SELECT count(*) FROM " + base + "_tf('a')")
        return f"table function returns {got} row"

    attempt(f"{pfx}-04c", area, "Create a SQL table function", table_fn, target=ns,
            means="The seven aircarrier_tool_get_* functions in harness_tools.sql are of this kind. "
                  "They serve the batch agents, and the front UI does not call them.")

    def catalog_managed():
        q(f"CREATE TABLE {base}_cm (id STRING) USING DELTA "
          "TBLPROPERTIES ('delta.feature.catalogManaged'='supported')")
        CREATED.append(("TABLE", base + "_cm"))
        return "accepted"

    attempt(f"{pfx}-05", area, "Does CREATE TABLE accept the table property delta.feature.catalogManaged",
            catalog_managed, target=ns,
            means="Every table in harness_ddl.sql sets this property. FAIL means that DDL will not "
                  "run here as written: remove the property. Without it BEGIN ATOMIC cannot write "
                  "these tables, so the two atomic blocks need the rewrite in BACKEND_CONTRACT.md section 5.")

    def detail():
        d = q(f"DESCRIBE DETAIL {t}")[0].asDict()
        kind = [r[1] for r in q(f"DESCRIBE TABLE EXTENDED {t}") if r[0] == "Type"]
        return "INFO", f"format={d.get('format')}; type={kind[0] if kind else '?'}; location={d.get('location')}"

    attempt(f"{pfx}-06", area, "Where is the table stored, and is it managed or external", detail, target=ns,
            means="A SQL warehouse must be able to read this location, or it cannot read the table (WH-03).")

    def scripting():
        rows = q("BEGIN DECLARE v INT DEFAULT 41; SET v = v + 1; SELECT v AS v; END")
        return f"compound statement returned {rows[0][0] if rows else None}"

    attempt(f"{pfx}-07", area, "Does this compute run a SQL compound statement (BEGIN ... END)", scripting,
            target=ns, means="Needed only if statements are sent to a cluster instead of a warehouse.")

    def params():
        return f"named parameter returned {spark.sql('SELECT :p AS v', args={'p': 7}).collect()[0][0]}"  # noqa: F821

    attempt(f"{pfx}-08", area, "Does this compute accept named parameter markers (:name)", params, target=ns,
            means="Every statement the app sends binds its values as :name parameters.")
    return t


def hive_namespace():
    """The spelling of the Hive namespace that works on this compute, tried in order."""
    for ns in (f"hive_metastore.{HIVE_DB}", HIVE_DB, f"spark_catalog.{HIVE_DB}"):
        try:
            q(f"SHOW TABLES IN {ns}")
            return ns
        except Exception:  # noqa: BLE001
            continue
    return None


STATE["hive_table"] = STATE["uc_table"] = None
if not HIVE_DB:
    skip("HV-01", "hive", "Create a Delta table in the Hive metastore", "Set HIVE_DB to a database you may create tables in.")
elif not RUN_WRITE_PROBES:
    skip("HV-01", "hive", "Create a Delta table in the Hive metastore", "RUN_WRITE_PROBES is False.")
else:
    ns = hive_namespace()
    if ns is None:
        rec("HV-00", "hive", "Can this compute see the Hive database", "FAIL",
            f"None of hive_metastore.{HIVE_DB}, {HIVE_DB}, spark_catalog.{HIVE_DB} could be listed.",
            "Check the database name, and USAGE on it.")
    else:
        rec("HV-00", "hive", "Which spelling of the Hive namespace works on this compute", "INFO", ns,
            "The app builds three-part names. If only the two-part spelling works on a compute, "
            "that compute cannot serve the app without a code change to api/live.py fqn().")
        STATE["hive_ns"] = ns
        STATE["hive_table"] = ddl_suite("HV", "hive", ns)

if not (UC_CATALOG and UC_SCHEMA):
    skip("UC-01", "unity", "Create a Delta table in Unity Catalog", "Set UC_CATALOG and UC_SCHEMA to a schema you may create tables in.")
elif not RUN_WRITE_PROBES:
    skip("UC-01", "unity", "Create a Delta table in Unity Catalog", "RUN_WRITE_PROBES is False.")
else:
    STATE["uc_table"] = ddl_suite("UC", "unity", f"{UC_CATALOG}.{UC_SCHEMA}")


def _groups():
    out = []
    for fn, arg in (("is_member", "users"), ("is_account_group_member", "account users")):
        try:
            got = one("SELECT " + fn + "('" + arg + "')")
            out.append(f"{fn}('{arg}') = {got}")
        except Exception as exc:  # noqa: BLE001
            out.append(f"{fn}: {type(exc).__name__}")
    return "INFO", "; ".join(out)


attempt("GR-01", "authority", "Which group membership functions work on this compute", _groups,
        means="The authority rule calls is_account_group_member(). Where only is_member() works, "
              "the rule must call that instead (four places, listed in BACKEND_CONTRACT.md section 5).")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. SQL warehouses, through the same API the app uses

# COMMAND ----------

def wh_exec(wid, statement, params=None, catalog=None, timeout_s=90):
    """Statement Execution API, the call api/live.py makes. Returns the rows as lists of strings."""
    body = {"statement": statement, "warehouse_id": wid, "wait_timeout": "30s",
            "on_wait_timeout": "CONTINUE"}
    if catalog:
        body["catalog"] = catalog
    if params:
        body["parameters"] = params
    r = api("POST", "/api/2.0/sql/statements", body=body)
    sid, deadline = r.get("statement_id"), time.time() + timeout_s
    while (r.get("status") or {}).get("state") in ("PENDING", "RUNNING"):
        if time.time() > deadline:
            try:
                api("POST", f"/api/2.0/sql/statements/{sid}/cancel")
            finally:
                raise TimeoutError(f"no result in {timeout_s}s")
        time.sleep(2)
        r = api("GET", f"/api/2.0/sql/statements/{sid}")
    st = r.get("status") or {}
    if st.get("state") != "SUCCEEDED":
        raise RuntimeError(f"{st.get('state')}: {(st.get('error') or {}).get('message', 'no message')}")
    return (r.get("result") or {}).get("data_array") or []


def _warehouses():
    whs = api("GET", "/api/2.0/sql/warehouses").get("warehouses", [])
    STATE["warehouses"] = whs
    lines = [f"{w.get('name')} id={w.get('id')} state={w.get('state')} type={w.get('warehouse_type')}"
             f" serverless={w.get('enable_serverless_compute')} channel={(w.get('channel') or {}).get('name')}"
             for w in whs]
    return "INFO", f"{len(whs)} warehouses visible. " + " | ".join(lines[:10])


attempt("WH-00", "warehouse", "Which SQL warehouses can this identity see", _warehouses,
        means="None visible means nobody has granted this identity Can use on any warehouse.")

targets = []
if WAREHOUSE_ID:
    targets = [WAREHOUSE_ID]
else:
    targets = [w["id"] for w in STATE.get("warehouses", []) if w.get("state") == "RUNNING"][:3]
    if not targets:
        skip("WH-01", "warehouse", "Run SELECT 1 on a SQL warehouse",
             "No warehouse is RUNNING and WAREHOUSE_ID is blank. Name one to let the probe start it.")

for wid in targets:
    first_wait = 600 if WAREHOUSE_ID else 90      # a named warehouse may need to start
    if not attempt("WH-01", "warehouse", "Run SELECT 1 on the warehouse through the Statement Execution API",
                   lambda: f"returned {wh_exec(wid, 'SELECT 1 AS ok', timeout_s=first_wait)}", target=wid,
                   means="This is the call the app makes. FAIL: read the error. PERMISSION_DENIED means "
                         "no Can use on this warehouse."):
        continue
    attempt("WH-02", "warehouse", "Who and where is SQL on the warehouse",
            lambda: ("INFO", f"current_user, current_catalog = {wh_exec(wid, 'SELECT current_user(), current_catalog()')}"),
            target=wid)
    attempt("WH-02b", "warehouse", "Which SQL version does the warehouse run",
            lambda: ("INFO", f"dbsql_version = {wh_exec(wid, 'SELECT current_version().dbsql_version')}"),
            target=wid)

    if STATE.get("hive_table"):
        bare = STATE["hive_table"].split(".")[-1]
        for label, name, cat in (("three-part name", f"hive_metastore.{HIVE_DB}.{bare}", None),
                                 ("three-part name, catalog parameter hive_metastore",
                                  f"hive_metastore.{HIVE_DB}.{bare}", "hive_metastore")):
            attempt("WH-03", "warehouse",
                    f"Can the warehouse read the Hive table the cluster just created ({label})",
                    lambda: f"count = {wh_exec(wid, f'SELECT count(*) FROM {name}', catalog=cat)}",
                    target=wid,
                    means="This is the decisive test for the Hive path. FAIL with a storage or "
                          "credential error means the warehouse has no access to the table's location. "
                          "FAIL with a permission error means a missing table grant.")
        def _wh_insert():
            wh_exec(wid, "INSERT INTO hive_metastore." + HIVE_DB + "." + bare + " (id, amt) VALUES (:id, 9.00)",
                    params=[{"name": "id", "value": "wh"}])
            return "one row inserted through the warehouse"

        attempt("WH-04", "warehouse", "Can the warehouse INSERT into that Hive table", _wh_insert,
                target=wid, means="Saved runs, decisions and attempts are written through the warehouse.")
    else:
        skip("WH-03", "warehouse", "Can the warehouse read a Hive table created by the cluster",
             "No Hive probe table exists (HV-01 did not pass or was skipped).")

    if STATE.get("uc_table"):
        attempt("WH-09", "warehouse", "Can the warehouse read the Unity Catalog table the cluster just created",
                lambda: f"count = {wh_exec(wid, 'SELECT count(*) FROM ' + STATE['uc_table'])}", target=wid)
    else:
        attempt("WH-09", "warehouse", "Does the warehouse have a Unity Catalog metastore",
                lambda: f"current_metastore() = {wh_exec(wid, 'SELECT current_metastore()')}", target=wid,
                means="PASS here with MT-02 FAIL means Unity Catalog exists for warehouses but not for "
                      "the cluster this notebook is on.")

    attempt("WH-05", "warehouse", "Does the warehouse accept named parameter markers (:name)",
            lambda: f"returned {wh_exec(wid, 'SELECT :p AS v', params=[{'name': 'p', 'value': '7', 'type': 'INT'}])}",
            target=wid, means="Every statement the app sends uses them. FAIL blocks all live reads.")
    attempt("WH-06", "warehouse", "Does the warehouse run a SQL compound statement (BEGIN ... END)",
            lambda: f"returned {wh_exec(wid, 'BEGIN DECLARE v INT DEFAULT 41; SET v = v + 1; SELECT v AS v; END')}",
            target=wid, means="The apply-decision statement is a compound statement with DECLARE and SET.")

    atomic_target = STATE.get("uc_table") or (f"hive_metastore.{HIVE_DB}." + STATE["hive_table"].split(".")[-1]
                                              if STATE.get("hive_table") else None)
    if atomic_target:
        def _atomic():
            wh_exec(wid, "BEGIN ATOMIC INSERT INTO " + atomic_target + " (id, amt) VALUES ('at1', 1.00); "
                         "INSERT INTO " + atomic_target + " (id, amt) VALUES ('at2', 2.00); END")
            return "both inserts committed in one atomic block"

        attempt("WH-07", "warehouse", "Does the warehouse run BEGIN ATOMIC with two INSERTs", _atomic,
                target=wid,
                means="The app saves a run and applies a decision inside BEGIN ATOMIC. FAIL means "
                      "AIRCARRIER_SI_PERSIST=delta and the work queue's Apply will fail until the two "
                      "blocks are rewritten (BACKEND_CONTRACT.md section 5).")
    else:
        skip("WH-07", "warehouse", "Does the warehouse run BEGIN ATOMIC", "No probe table to write to.")

    def _wh_groups():
        out = []
        for fn, arg in (("is_member", "users"), ("is_account_group_member", "account users")):
            try:
                got = wh_exec(wid, "SELECT " + fn + "('" + arg + "')")
                out.append(f"{fn} = {got}")
            except Exception as exc:  # noqa: BLE001
                out.append(f"{fn}: {str(exc)[:80]}")
        return "INFO", "; ".join(out)

    attempt("WH-08", "warehouse", "Which group membership functions work on the warehouse", _wh_groups, target=wid)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. The app as deployed: resources, scopes, service principal, last deployment message

# COMMAND ----------

def _apps():
    apps, token = [], None
    while True:
        page = api("GET", "/api/2.0/apps", query={"page_token": token} if token else None)
        apps += page.get("apps", [])
        token = page.get("next_page_token")
        if not token:
            break
    STATE["apps"] = apps
    return "INFO", f"{len(apps)} apps visible: " + ", ".join(a.get("name", "?") for a in apps[:40])


attempt("AP-01", "app", "Which Databricks Apps can this identity see", _apps,
        means="FAIL with a 404 or a feature error means Apps is not enabled for this workspace or identity.")

for a in [x for x in STATE.get("apps", []) if APP_NAME_HINT and APP_NAME_HINT.lower() in x.get("name", "").lower()]:
    name = a.get("name")
    dep = a.get("active_deployment") or {}
    res = a.get("resources") or []
    summary = {"url": a.get("url"),
               "app_status": (a.get("app_status") or {}).get("state"),
               "app_message": (a.get("app_status") or {}).get("message"),
               "compute_status": (a.get("compute_status") or {}).get("state"),
               "service_principal_client_id": a.get("service_principal_client_id"),
               "service_principal_name": a.get("service_principal_name"),
               "user_api_scopes": a.get("user_api_scopes"),
               "resource_keys": [r.get("name") for r in res],
               "deployment_source": dep.get("source_code_path"),
               "deployment_state": (dep.get("status") or {}).get("state"),
               "deployment_message": (dep.get("status") or {}).get("message")}
    rec("AP-02", "app", "How is this app deployed", "INFO", json.dumps(summary), target=name,
        means="user_api_scopes must include sql for the work queue to act as the signed-in person. "
              "resource_keys are the only names a valueFrom line may use.")

    def _value_from():
        src = dep.get("source_code_path") or a.get("default_source_code_path")
        if not src:
            return "SKIP", "The app has no source path to read."
        if not src.startswith("/Workspace"):
            src = "/Workspace" + src
        try:
            text = open(os.path.join(src, "app.yaml"), encoding="utf-8").read()
        except OSError as exc:
            return "SKIP", f"Could not read {src}/app.yaml from this compute ({type(exc).__name__}). Compare by hand."
        wanted = re.findall(r"^\s*valueFrom:\s*[\"']?([\w.-]+)", text, flags=re.MULTILINE)
        declared = {r.get("name") for r in res}
        missing = [k for k in wanted if k not in declared]
        if missing:
            STATE["value_from_missing"] = True
            return "FAIL", (f"app.yaml asks for resource keys {missing} that the app does not declare. "
                            f"Declared: {sorted(declared)}.")
        return "PASS", f"valueFrom keys {wanted} are all declared."

    attempt("AP-03", "app", "Does every valueFrom key in app.yaml match a declared app resource", _value_from,
            target=name,
            means="FAIL is a known cause of an app that will not deploy, or that starts without its "
                  "warehouse. Either declare the resource in the deployment, or use a plain value.")

    sp = a.get("service_principal_client_id")
    for wid in targets:
        def _acl():
            acl = None
            for kind in ("warehouses", "sql/warehouses"):
                try:
                    acl = api("GET", f"/api/2.0/permissions/{kind}/{wid}")
                    break
                except Exception:  # noqa: BLE001
                    continue
            if acl is None:
                return "SKIP", "This identity cannot read the warehouse's permissions. Ask a warehouse manager."
            for e in acl.get("access_control_list", []):
                if sp and sp in (e.get("service_principal_name"), e.get("user_name")):
                    levels = [p.get("permission_level") for p in e.get("all_permissions", [])]
                    return "PASS", f"service principal {sp} holds {levels}"
            return "FAIL", (f"service principal {sp} is not named in the warehouse's permissions. "
                            "It may still hold access through a group; check with SELECT 1 from the app (/api/live).")

        attempt("AP-04", "app", "Does the app's service principal have permission on the warehouse", _acl,
                target=f"{name} on {wid}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. File storage: volumes, DBFS, workspace files

# COMMAND ----------

def _volumes():
    if not os.path.isdir("/Volumes"):
        return "FAIL", "/Volumes is not present on this compute."
    return "PASS", f"/Volumes lists {sorted(os.listdir('/Volumes'))[:15]}"


attempt("ST-01", "storage", "Are Unity Catalog volumes reachable from this compute", _volumes,
        means="The app stores captures and reads a rebuilt search index from volume paths. FAIL means "
              "both need the replacement in BACKEND_CONTRACT.md section 6.")


def _dbfs():
    p = f"dbfs:/tmp/zzprobe_{RUN}.txt"
    dbutils.fs.put(p, "probe", True)  # noqa: F821
    CREATED.append(("DBFS", p))
    return f"wrote and read back: {dbutils.fs.head(p)}"  # noqa: F821


if RUN_WRITE_PROBES:
    attempt("ST-02", "storage", "Can this compute write and read DBFS", _dbfs,
            means="An app cannot mount DBFS. It can reach DBFS only through the REST API.")


def _wsfile():
    ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()  # noqa: F821
    folder = os.path.dirname("/Workspace" + ctx.notebookPath().get())
    p = os.path.join(folder, f"zzprobe_{RUN}.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("probe")
    CREATED.append(("FILE", p))
    STATE["notebook_dir"] = folder
    return f"wrote and read back a file in {folder}: {open(p, encoding='utf-8').read()}"


if RUN_WRITE_PROBES:
    attempt("ST-03", "storage", "Can this compute write workspace files beside this notebook", _wsfile,
            means="Needed by upload-pack/install_front_ui.py and for saving this probe's result.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Models and search services inside the boundary

# COMMAND ----------

def _endpoints():
    eps = api("GET", "/api/2.0/serving-endpoints").get("endpoints", [])
    STATE["endpoints"] = eps
    lines = [f"{e.get('name')} task={e.get('task')} ready={(e.get('state') or {}).get('ready')}" for e in eps]
    return "INFO", f"{len(eps)} endpoints. " + " | ".join(lines[:40])


attempt("MS-01", "models", "Which model serving endpoints exist", _endpoints,
        means="The app names endpoints in three environment variables. Only names listed here can be used.")

chat = [e["name"] for e in STATE.get("endpoints", [])
        if "chat" in str(e.get("task", "")) and (e.get("state") or {}).get("ready") == "READY"][:4]
embed = [e["name"] for e in STATE.get("endpoints", [])
         if "embedding" in str(e.get("task", "")) and (e.get("state") or {}).get("ready") == "READY"][:2]

if RUN_MODEL_PROBES:
    for ep in chat:
        attempt("MS-02", "models", "Does the chat endpoint answer a five-token request",
                lambda: "answered: " + str(api("POST", f"/serving-endpoints/{ep}/invocations", body={
                    "messages": [{"role": "user", "content": "Reply with the single word OK."}],
                    "max_tokens": 16})["choices"][0]["message"].get("content"))[:80],
                target=ep)

        def _tools():
            r = api("POST", f"/serving-endpoints/{ep}/invocations", body={
                "messages": [{"role": "user", "content": "Call the report tool with value ok."}],
                "max_tokens": 64,
                "tools": [{"type": "function", "function": {
                    "name": "report", "description": "Report a value.",
                    "parameters": {"type": "object", "properties": {"value": {"type": "string"}},
                                   "required": ["value"]}}}]})
            calls = r["choices"][0]["message"].get("tool_calls") or []
            return ("PASS", f"tool call: {calls[0]['function']}") if calls else ("FAIL", "answered without a tool call")

        attempt("MS-03", "models", "Does the chat endpoint make a function tool call", _tools, target=ep,
                means="Ask the evidence needs function tools. An endpoint that fails here can still "
                      "serve the reasoning and checker roles, which use no tools.")
    for ep in embed:
        attempt("MS-04", "models", "Does the embedding endpoint return a vector",
                lambda: "dimension " + str(len(api("POST", f"/serving-endpoints/{ep}/invocations",
                                                   body={"input": ["probe"]})["data"][0]["embedding"])),
                target=ep)
    if not chat:
        skip("MS-02", "models", "Does a chat endpoint answer", "No READY endpoint with a chat task was listed.")
    if not embed:
        skip("MS-04", "models", "Does an embedding endpoint answer", "No READY endpoint with an embedding task was listed.")

attempt("MS-05", "models", "Is the SQL function ai_query available on this compute",
        lambda: f"{len(q('DESCRIBE FUNCTION ai_query'))} description rows",
        means="ai_query lets a batch job call an endpoint from SQL. Without it, call the endpoint over REST.")

attempt("VS-01", "search", "Are vector search endpoints available",
        lambda: ("INFO", "endpoints: " + ", ".join(
            f"{e.get('name')} ({e.get('endpoint_type')}, {(e.get('endpoint_status') or {}).get('state')})"
            for e in api("GET", "/api/2.0/vector-search/endpoints").get("endpoints", [])) or "none listed"),
        means="FAIL means the vector search API is not enabled here. Keyword search does not depend on it.")

attempt("JB-01", "jobs", "Can this identity use the Jobs API",
        lambda: f"listed {len(api('GET', '/api/2.1/jobs/list', query={'limit': 1}).get('jobs', []))} job",
        means="Jobs are the fallback path for writes when no warehouse path works.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8. Cleanup: drop only what this run created

# COMMAND ----------

left = []
for kind, name in reversed(CREATED):
    try:
        if kind in ("TABLE", "VIEW", "FUNCTION"):
            q(f"DROP {kind} IF EXISTS {name}")
        elif kind == "DBFS":
            dbutils.fs.rm(name)  # noqa: F821
        elif kind == "FILE":
            os.remove(name)
    except Exception as exc:  # noqa: BLE001
        left.append(f"{kind} {name}: {type(exc).__name__}")
rec("CL-01", "cleanup", "Were all probe objects removed", "PASS" if not left else "FAIL",
    f"{len(CREATED)} created, {len(left)} left. " + "; ".join(left),
    "Anything left is named <prefix>zzprobe_<run id>_* and is safe to drop by hand.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 9. Decision

# COMMAND ----------

def passed(pid):
    return any(r["id"] == pid and r["result"] == "PASS" for r in RESULTS)


def failed(pid):
    return any(r["id"] == pid and r["result"] == "FAIL" for r in RESULTS)


lines = []
if passed("WH-01") and passed("UC-01") and passed("WH-09"):
    path = "A"
    lines.append("PATH A. SQL warehouse plus Unity Catalog. This is the source design. Use it.")
elif passed("WH-01") and passed("HV-01") and passed("WH-03"):
    path = "B"
    lines.append("PATH B. SQL warehouse plus the workspace Hive metastore. The app needs only "
                 "AIRCARRIER_CATALOG=hive_metastore and the Hive grants. Move to Unity Catalog later "
                 "by changing that one value.")
elif passed("HV-01") or passed("UC-01"):
    path = "C"
    lines.append("PATH C. A cluster can create the tables, and no warehouse can read them yet. "
                 "First try to fix the warehouse (permission, table grants, storage access for the "
                 "warehouse). Only if that cannot be fixed, serve reads by publishing JSON snapshots "
                 "from a job and keep the app on the files backend.")
elif passed("WH-01"):
    path = "W"
    lines.append("A warehouse works, and no table could be created from this compute. Set HIVE_DB or "
                 "UC_CATALOG and UC_SCHEMA to a place you may create tables in, and run again.")
else:
    path = "E"
    lines.append("PATH E. No working SQL path was found from this compute. Keep the app on the files "
                 "backend (step 1). Fill in the settings cell and run again on another compute.")

if failed("WH-07") or failed("HV-05") or failed("UC-05"):
    lines.append("Atomic blocks: NOT available on at least one target. Remove the catalogManaged table "
                 "property from the DDL and rewrite the two BEGIN ATOMIC blocks (section 5).")
elif passed("WH-07"):
    lines.append("Atomic blocks: available. The DDL and the two BEGIN ATOMIC blocks run as written.")
if failed("WH-05"):
    lines.append("Named parameters FAIL on a warehouse. No live statement from the app will run there.")
if failed("WH-06"):
    lines.append("Compound statements FAIL on a warehouse. The apply-decision statement must be rewritten.")
if STATE.get("value_from_missing"):
    lines.append("An app.yaml asks for a resource the app does not declare. Fix this before anything else.")
if failed("ST-01"):
    lines.append("No volumes on this compute. Leave AIRCARRIER_KB_DIR and AIRCARRIER_CAPTURE_VOLUME unset "
                 "until section 6 of the contract is done.")
if not passed("MS-02"):
    lines.append("No chat endpoint answered. Keep AIRCARRIER_SI_MODELS=off; Ask answers by search.")

for pid, label in (("WH-03", "Warehouses that read the Hive probe table"),
                   ("WH-09", "Warehouses that read Unity Catalog"),
                   ("WH-07", "Warehouses where BEGIN ATOMIC ran")):
    good = sorted({r["target"] for r in RESULTS if r["id"] == pid and r["result"] == "PASS"})
    if good:
        lines.append(f"{label}: {', '.join(good)}")
STATE["decision_path"] = path
print("\n".join("- " + s for s in lines))

# COMMAND ----------

summary = {"run_id": RUN, "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "settings": {"HIVE_DB": HIVE_DB, "UC_CATALOG": UC_CATALOG, "UC_SCHEMA": UC_SCHEMA,
                        "WAREHOUSE_ID": WAREHOUSE_ID, "APP_NAME_HINT": APP_NAME_HINT,
                        "STORE_PREFIX": STORE_PREFIX},
           "runtime": STATE.get("runtime"), "decision_path": path, "decision": lines,
           "counts": {k: sum(1 for r in RESULTS if r["result"] == k) for k in ("PASS", "FAIL", "SKIP", "INFO")},
           "results": RESULTS}
out = None
try:
    folder = STATE.get("notebook_dir") or os.getcwd()
    out = os.path.join(folder, f"backend_probe_result_{RUN}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    print("saved:", out)
except OSError as exc:
    print("could not save the result file:", exc)
print(json.dumps(summary["counts"]))
try:
    display(spark.createDataFrame(  # noqa: F821
        [(r["id"], r["result"], r["target"], r["question"], r["evidence"], r["means"]) for r in RESULTS],
        "id string, result string, target string, question string, evidence string, means string"))
except Exception:  # noqa: BLE001 - the printed lines above already hold everything
    pass
