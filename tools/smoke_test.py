#!/usr/bin/env python3
"""Start the front UI from a folder and check every page. No extra packages.

    python smoke_test.py <path-to-app-folder> [path-to-app.yaml] [--json out.json]

It needs only what the app itself needs (fastapi, uvicorn, jinja2). It starts
`uvicorn main:app` on a free local port with the environment variables from
the app.yaml (the one in the app folder unless another is named), then:

  1. fetches every page in the menu, the hidden pages and the read-only APIs
  2. follows every same-site link and every /static asset those pages name
  3. posts one specialist run and one capture, the two write paths
  4. fails on: a status other than expected, an unrendered template tag,
     a stylesheet, script, font or image loaded from another host

Exit code 0 means every check passed. The app is stopped at the end.
`valueFrom:` entries are skipped, since a resource cannot resolve on a laptop
or a cluster; the report names them.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PAGES = ["/stack", "/impact", "/brief", "/kennedy", "/position", "/cost", "/baseline",
         "/execution", "/gaps", "/variances", "/asset", "/industrial", "/ask", "/work",
         "/mission", "/runs", "/explore", "/sources", "/method", "/insight",
         "/rules", "/coverage"]
APIS = [("/healthz", 200), ("/api/_diag", 200), ("/api/tables", 200),
        ("/api/table/program", 200), ("/api/table/nope", 404), ("/api/openapi.json", 200),
        ("/api/live", 200), ("/api/impact", 200), ("/api/ladder", 200),
        ("/api/explore/transactions", 200), ("/api/search?q=advance+procurement", 200)]
LOADS = re.compile(r"<(?:script|img|source)\b[^>]*\bsrc=[\"'](https?:)?//[^\"']+|"
                   r"<link\b[^>]*\bhref=[\"'](https?:)?//[^\"']+", re.IGNORECASE)
CSS_URL = re.compile(r"url\(\s*[\"']?(?:https?:)?//", re.IGNORECASE)
HREF = re.compile(r"(?:href|src|data-full)=[\"'](/[^\"'#]*)")


def read_env(app_yaml: pathlib.Path) -> tuple[dict, list[str]]:
    """The env block of an app.yaml, without a YAML parser."""
    env, skipped, name = {}, [], None
    for line in app_yaml.read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].rstrip() if not re.search(r"[\"'].*#.*[\"']", line) else line.rstrip()
        m = re.match(r"\s*-\s*name:\s*(\S+)", s)
        if m:
            name = m.group(1).strip("\"'")
            continue
        m = re.match(r"\s*value:\s*(.*)", s)
        if m and name:
            env[name] = m.group(1).strip().strip("\"'")
            name = None
            continue
        if re.match(r"\s*valueFrom:", s) and name:
            skipped.append(name)
            name = None
    return env, skipped


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fetch(base: str, path: str, data: bytes | None = None, headers: dict | None = None):
    req = urllib.request.Request(base + path, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    out_json = argv[argv.index("--json") + 1] if "--json" in argv else None
    if out_json in args:
        args.remove(out_json)
    if not args:
        print(__doc__)
        return 2
    app_dir = pathlib.Path(args[0]).resolve()
    app_yaml = pathlib.Path(args[1]).resolve() if len(args) > 1 else app_dir / "app.yaml"
    env_yaml, skipped = read_env(app_yaml)
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIRCARRIER_")}
    env.update(env_yaml)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    log_path = pathlib.Path(tempfile.gettempdir()) / "front_ui_smoke_test_app.log"
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
                             "--port", str(port), "--log-level", "warning"],
                            cwd=str(app_dir), env=env, stdout=log, stderr=subprocess.STDOUT)
    fails, rows = [], []

    def record(kind: str, what: str, ok: bool, note: str = "") -> None:
        rows.append({"kind": kind, "what": what, "ok": ok, "note": note})
        if not ok:
            fails.append(f"{kind} {what}: {note}")
        print(f"  [{'ok  ' if ok else 'FAIL'}] {kind:<7} {what:<44} {note}")

    try:
        up = False
        for _ in range(120):
            if proc.poll() is not None:
                break
            try:
                if fetch(base, "/healthz")[0] == 200:
                    up = True
                    break
            except OSError:
                time.sleep(0.5)
        if not up:
            print(f"The app did not start. Its output is in {log_path}.")
            return 1
        print(f"app folder : {app_dir}\napp.yaml   : {app_yaml}")
        print("environment: " + ", ".join(f"{k}={v}" for k, v in sorted(env_yaml.items())))
        if skipped:
            print("skipped (valueFrom): " + ", ".join(skipped))

        linked: set[str] = set()
        for path in PAGES:
            code, body = fetch(base, path)
            text = body.decode("utf-8", "replace")
            problems = []
            if code != 200:
                problems.append(f"status {code}")
            if "{{" in text or "{%" in text:
                problems.append("unrendered template tag")
            if LOADS.search(text):
                problems.append("loads an asset from another host")
            if len(re.findall(r"<h1[ >]", text)) != 1:
                problems.append("expected exactly one h1")
            record("page", path, not problems, "; ".join(problems) or f"{len(body):,} bytes")
            linked.update(HREF.findall(text))
        code, _ = fetch(base, "/")
        record("page", "/ (start page redirect)", code == 200, f"status {code}")

        for path, want in APIS:
            code, _ = fetch(base, path)
            record("api", path, code == want, f"status {code}, expected {want}")

        statics = sorted(p for p in linked if p.startswith("/static/"))
        others = sorted(p for p in linked if not p.startswith("/static/")
                        and not p.startswith("/api/docs") and p.split("?")[0] not in PAGES)
        bad = [p for p in statics if fetch(base, p)[0] != 200]
        record("assets", f"{len(statics)} static files named by the pages", not bad,
               ", ".join(bad[:5]))
        bad = []
        for p in others:
            code, _ = fetch(base, p)
            if code >= 400:
                bad.append(f"{p} -> {code}")
        record("links", f"{len(others)} other same-site links", not bad, "; ".join(bad[:5]))

        css = (app_dir / "static" / "css" / "app.css").read_text(encoding="utf-8")
        record("css", "no font or image fetched from another host", not CSS_URL.search(css))

        hdr = {"Content-Type": "application/json", "Origin": base}
        code, body = fetch(base, "/api/capture", json.dumps(
            {"kind": "pointer", "body": "smoke test, nothing to store"}).encode(), hdr)
        record("write", "POST /api/capture", code == 200, f"status {code}")
        code, body = fetch(base, "/api/v1/si/runs", json.dumps(
            {"task_id": "reconcile_obligations", "subject": "N0002415C2114", "params": {},
             "page": "/variances"}).encode(), hdr)
        note, done = f"status {code}", code == 202
        if done:
            run_id = json.loads(body)["run_id"]
            status = "?"
            for _ in range(90):
                _c, b = fetch(base, f"/api/v1/si/runs/{run_id}?full=1")
                status = json.loads(b).get("status", "?")
                if status in ("ready", "blocked", "failed", "decided"):
                    break
                time.sleep(1)
            note += f", run {run_id} ended as {status}"
            done = status in ("ready", "blocked", "decided")
        record("write", "POST /api/v1/si/runs (specialist run)", done, note)
        code, body = fetch(base, "/api/search?q=advance+procurement")
        hits = json.loads(body).get("count", 0) if code == 200 else 0
        record("search", "shipped BM25 index answers a query", hits > 0, f"{hits} hits")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()

    total = len(rows)
    print(f"\nRESULT: {total - len(fails)} of {total} checks passed"
          + ("" if not fails else "\n  " + "\n  ".join(fails)))
    if out_json:
        pathlib.Path(out_json).write_text(json.dumps(
            {"app_dir": str(app_dir), "app_yaml": str(app_yaml), "env": env_yaml,
             "skipped_valueFrom": skipped, "passed": total - len(fails), "total": total,
             "checks": rows}, indent=1), encoding="utf-8")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
