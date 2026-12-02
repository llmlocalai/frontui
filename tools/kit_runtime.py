"""Air Carrier front UI paste kit: the runtime. Standard library only.

This file travels inside paste unit 000 and is written to <kit folder>/kit_runtime.py.
Every later unit loads it, so a cluster restart between pastes loses nothing:
the state is the files on disk.

Two jobs:
  Paste     plain(), pack(), done(), status(), reuse(), finish()
            Rebuild the folder from pasted units, checking a sha256 at every step.
  Merge     reconcile(), decide(), apply(), rollback(), check()
            Compare a legacy folder with the new front UI, sort every file into a
            bucket, and apply decisions in small batches that can be undone.

Nothing here deletes a legacy file. A file that is replaced is copied to
<kit>/backup/<batch>/ first. A file that is set aside is moved to
<kit>/set_aside/<batch>/. rollback(batch) puts both back.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import tarfile
import time
from collections import Counter, defaultdict

TIER_NAMES = {0: "support files (prompts, probe, contract, tools)", 1: "code, templates, CSS, JS",
              2: "page data", 3: "fonts, icons, thumbnails", 4: "search index",
              5: "full-size photographs"}
START_TIERS = (1, 2)            # the app starts and renders every page with these two
SKIP_DIRS = {".git", "__pycache__", "_kit", "node_modules", ".databricks", ".venv", ".ipynb_checkpoints"}


# ------------------------------------------------------------------ basics
def _kit() -> pathlib.Path:
    return pathlib.Path(globals().get("KIT_DIR") or os.path.join(os.getcwd(), "_kit"))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_NB_LINE = re.compile(r"^# (Databricks notebook source|COMMAND -+)\s*$")


def norm_hash(data: bytes):
    """A hash that ignores what copy and paste changes: line endings, trailing
    spaces, blank lines, and the marker lines a notebook adds. None for binary."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\x00" in text:
        return None
    keep = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.rstrip()
        if line and not _NB_LINE.match(line):
            keep.append(line)
    return hashlib.sha256("\n".join(keep).encode("utf-8")).hexdigest()[:16]


_INDEX = None


def index() -> dict:
    global _INDEX
    if _INDEX is None:
        _INDEX = json.loads((_kit() / "index.json").read_text(encoding="utf-8"))
    return _INDEX


def _parts() -> pathlib.Path:
    return _kit() / "parts"


def _write(path: pathlib.Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _file_ok(path: pathlib.Path, want_sha: str) -> bool:
    return path.is_file() and sha(path.read_bytes()) == want_sha


# ------------------------------------------------------------------ paste
def plain(dest: str, sha256: str, text: str) -> bool:
    """One readable text file. The text starts on the line after the opening quotes."""
    data = (text[1:] if text.startswith("\n") else text).encode("utf-8")
    if sha(data) != sha256:
        print(f"  DAMAGED  {dest}: the pasted text does not match its checksum. Paste this unit again. "
              "If it fails twice, rebuild the kit with --packed and use that unit.")
        return False
    _write(_parts() / dest, data)
    return True


def pack(unit_id: str, sha256: str, text: str) -> bool:
    """A packed unit: base64 of a .tar.gz. Line breaks and spaces in the text do not matter."""
    b64 = "".join(text.split())
    if sha(b64.encode("ascii", "replace")) != sha256:
        print(f"  DAMAGED  unit {unit_id}: the pasted text does not match its checksum "
              f"({len(b64):,} characters arrived). Paste this unit again.")
        return False
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(b64)), mode="r:gz") as tar:
        for m in tar:
            rel = pathlib.PurePosixPath(m.name)
            if not m.isfile() or rel.is_absolute() or ".." in rel.parts:
                continue
            _write(_parts().joinpath(*rel.parts), tar.extractfile(m).read())
    return True


def _part_path(item: dict) -> pathlib.Path:
    return _parts() / f"{item['dest']}.gzpart{item['part']:02d}of{item['parts']:02d}"


def _item_ok(item: dict) -> bool:
    if _file_ok(_parts() / item["dest"], item["sha256"]):
        return True
    return "part" in item and _file_ok(_part_path(item), item["part_sha256"])


def _files() -> dict:
    """dest -> {sha256, tier, items}. One entry per file the kit delivers or derives."""
    out = {}
    for u in index()["units"]:
        for it in u["items"]:
            f = out.setdefault(it["dest"], {"sha256": it["sha256"], "tier": u["tier"], "items": []})
            f["items"].append(it)
    for d in index().get("derived", []):
        out[d["dest"]] = {"sha256": d["sha256"], "tier": d["tier"], "items": [], "derived_from": d["from"]}
    return out


def _materialize(dest: str, f: dict) -> bool:
    """True when the whole file is in parts/ with the right sha. Joins big-file parts on the way."""
    whole = _parts() / dest
    if _file_ok(whole, f["sha256"]):
        return True
    parts = [it for it in f["items"] if "part" in it]
    if parts and all(_file_ok(_part_path(it), it["part_sha256"]) for it in parts):
        blob = b"".join(_part_path(it).read_bytes() for it in sorted(parts, key=lambda i: i["part"]))
        data = gzip.decompress(blob)
        if sha(data) == f["sha256"]:
            _write(whole, data)
            return True
    if f.get("derived_from") == "app/data/kb/chunks.json":
        src = _parts() / f["derived_from"]
        if src.is_file():
            _write(whole, build_lexical(json.loads(src.read_text(encoding="utf-8"))))
            return _file_ok(whole, f["sha256"])
    return False


def build_lexical(chunks: dict) -> bytes:
    """The BM25 index, rebuilt from chunks.json exactly as the source ingest job builds it,
    so the result has the same bytes and the same sha256 as the shipped lexical.json."""
    token = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-/\.]*")
    docs, lens, tfs, df, postings = [], [], [], Counter(), defaultdict(list)
    for cid, c in chunks.items():
        text = " ".join([c["text"], c.get("heading", ""), " ".join(c.get("legends", []))])
        toks = [t.lower() for t in token.findall(text) if len(t) > 1]
        i = len(docs)
        docs.append(cid)
        cnt = Counter(toks)
        tfs.append(cnt)
        lens.append(len(toks))
        for t in cnt:
            df[t] += 1
            postings[t].append(i)
    avg = (sum(lens) / len(lens)) if lens else 0.0
    return json.dumps({"docs": docs, "len": lens, "avg": avg, "df": dict(df),
                       "tf": [dict(c) for c in tfs],
                       "postings": {t: v for t, v in postings.items()}}).encode("utf-8")


def status(quiet: bool = False) -> dict:
    files = _files()
    have = {d: _materialize(d, f) for d, f in files.items()}
    units = index()["units"]
    missing_units = [u["id"] for u in units if not all(have[it["dest"]] or _item_ok(it) for it in u["items"])]
    tiers = {}
    for d, f in files.items():
        t = tiers.setdefault(f["tier"], [0, 0])
        t[1] += 1
        t[0] += have[d]
    can_start = all(tiers.get(t, [0, 1])[0] == tiers.get(t, [0, 1])[1] for t in START_TIERS)
    if not quiet:
        print(f"paste kit, source commit {index()['source_commit'][:7]}: "
              f"{len(units) - len(missing_units)} of {len(units)} units present")
        for t in sorted(tiers):
            need = [u["id"] for u in units if u["tier"] == t and u["id"] in missing_units]
            print(f"  tier {t}  {tiers[t][0]:>3} of {tiers[t][1]:>3} files  {TIER_NAMES[t]:<48}"
                  + ("complete" if not need else "units still needed: " + " ".join(need)))
        print("the app can start: " + ("yes, tiers 1 and 2 are complete" if can_start
                                       else "not yet, tiers 1 and 2 must both be complete"))
    return {"missing_units": missing_units, "tiers": tiers, "can_start": can_start, "have": have}


def done(unit_id: str) -> None:
    u = next((x for x in index()["units"] if x["id"] == unit_id), None)
    bad = [it["dest"] for it in u["items"] if not _item_ok(it)] if u else ["unknown unit"]
    if bad:
        print(f"unit {unit_id} is NOT complete. Missing or damaged: {', '.join(bad[:6])}")
    s = status(quiet=True)
    nxt = s["missing_units"][0] if s["missing_units"] else None
    total = len(index()["units"])
    print((f"unit {unit_id} ok. " if not bad else "") + f"{total - len(s['missing_units'])} of {total} units present. "
          + (f"Next unit still needed: {nxt}." if nxt else "All units present. Run finish()."))


def reuse(app_root: str) -> None:
    """Take every file that an existing folder already holds with the right bytes, so its unit
    need not be pasted. app_root is a folder laid out like app/ (main.py directly inside)."""
    root, n = pathlib.Path(app_root), 0
    for dest, f in _files().items():
        if not _file_ok(_parts() / dest, f["sha256"]):
            # app files sit in app_root; prompts, tools and the rest sit beside it in an uploaded folder
            src = root / dest[4:] if dest.startswith("app/") else root.parent / dest[len("support/"):]
            if _file_ok(src, f["sha256"]):
                _write(_parts() / dest, src.read_bytes())
                n += 1
    print(f"reused {n} files from {root} that already match the new version byte for byte")
    status()


def finish(target_dir: str = "", if_exists: str = "stop") -> dict:
    """Write what has arrived into target_dir as a normal folder: app/, prompts/, backend/ ..."""
    target = pathlib.Path(target_dir) if target_dir else _kit().parent / "advana-fm-front-ui"
    if (target / "app").exists() and any((target / "app").iterdir()):
        if if_exists != "set_aside":
            print(f"STOPPED: {target / 'app'} exists and is not empty. Nothing was changed. "
                  "Use finish(target, if_exists=\"set_aside\") to rename it, or apply() to merge into it.")
            return {"ok": False}
        os.rename(target / "app", target / ("app_legacy_" + time.strftime("%Y%m%d_%H%M%S")))
    s = status()
    written = 0
    for dest, ok in s["have"].items():
        if ok:
            out = target / (dest[len("support/"):] if dest.startswith("support/") else dest)
            _write(out, (_parts() / dest).read_bytes())
            written += 1
    missing = sorted(d for d, ok in s["have"].items() if not ok)
    rep = {"ok": s["can_start"], "target": str(target), "written": written, "missing": missing,
           "complete": not missing, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _write(_kit() / "FINISH_REPORT.json", json.dumps(rep, indent=1).encode())
    print(f"wrote {written} files to {target}; {len(missing)} not yet pasted")
    print("RESULT: " + ("COMPLETE, every file matches its checksum" if not missing else
                        "PARTIAL, the app can start" if s["can_start"] else
                        "NOT READY, paste the units listed above"))
    return rep


# ------------------------------------------------------------------ merge
ZONE_TEXT = {
    "UI": "front UI layer. The new version wins. A legacy edit here is kept only if the owner asks",
    "SEAM": "backend seam. A legacy edit here may be the thing that works in this workspace. Review before replacing",
    "PIPELINE": "pipeline and deployment files. The legacy version wins",
    "BACKEND": "backend build: DDL, ETL, loaders, jobs. Keep, and map to the contract",
    "OTHER": "not classified. Ask",
}
SEAM = {"app.yaml", "requirements.txt", "api/live.py", "api/data.py", "api/harness_sql.py",
        "api/si/store.py", "api/identity.py", "api/agent.py", "api/mcp_host.py"}
_PIPE = re.compile(r"(^|/)(\.gitlab-ci[^/]*\.ya?ml|databricks\.ya?ml|\.gitlab/|Dockerfile|Makefile)|dragon|pipeline",
                   re.IGNORECASE)
_BACK = re.compile(r"\.(sql|ipynb|dbc)$|(^|/)(etl|ddl|deploy|ingest|jobs?|loaders?|notebooks?|seed|schema|grants?)(/|_|\.|$)",
                   re.IGNORECASE)


def _rel(path: pathlib.Path, root: pathlib.Path):
    """path relative to root as a posix string, or None when path is not under root."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return None


def _zone(rel_new, rel_in_legacy: str, inside_app: bool) -> str:
    """rel_new is the path inside app/ when the new front UI has this file, else None."""
    if rel_new is not None:
        return "SEAM" if rel_new in SEAM else "UI"
    if _PIPE.search(rel_in_legacy):
        return "PIPELINE"
    if _BACK.search(rel_in_legacy):
        return "BACKEND"
    if inside_app:
        return "UI"                     # a legacy front UI file the new UI does not have
    return "BACKEND" if rel_in_legacy.endswith(".py") else "OTHER"


def _read(path: pathlib.Path):
    try:
        return path.read_bytes()
    except OSError:
        return None


def _find_app_root(legacy: pathlib.Path, want: set) -> pathlib.Path:
    best, score = legacy, -1
    for d, dirs, names in os.walk(legacy):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        if "main.py" in names or "app.yaml" in names:
            root = pathlib.Path(d)
            n = sum(1 for w in want if (root / w).is_file())
            if n > score:
                best, score = root, n
    return best


def _ledger_path() -> pathlib.Path:
    return _kit() / "LEDGER.json"


def ledger() -> dict:
    p = _ledger_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"entries": []}


def _save_ledger(led: dict) -> None:
    _write(_ledger_path(), json.dumps(led, indent=1).encode())
    rows = led["entries"]
    by = Counter((e["zone"], e["bucket"], e["action"]) for e in rows)
    lines = ["# Merge ledger", "",
             f"Legacy folder: `{led.get('legacy_dir')}`", f"App root: `{led.get('app_root')}`",
             f"Last scan: {led.get('scanned_at')}", "",
             "| Zone | Bucket | Default action | Files |", "|---|---|---|---|"]
    lines += [f"| {z} | {b} | {a} | {n} |" for (z, b, a), n in sorted(by.items())]
    lines += ["", "## Needs a decision", "",
              "| Id | Zone | Bucket | Path | Proposed | Decision | Status | Note |", "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {e['id']} | {e['zone']} | {e['bucket']} | `{e['path']}` | {e['action']} | "
              f"{e.get('decision') or ''} | {e['status']} | {e.get('note', '')} |"
              for e in rows if not e["auto"] and e["status"] not in ("verified",)]
    lines += ["", "## Backend pieces already built here: keep, catalog, map to the contract", "",
              "| Id | Bucket | Path | Note |", "|---|---|---|---|"]
    lines += [f"| {e['id']} | {e['bucket']} | `{e['path']}` | {e.get('note', '')} |"
              for e in rows if e["zone"] in ("BACKEND", "PIPELINE")]
    lines += ["", "## Zones", ""] + [f"- **{z}**: {t}." for z, t in ZONE_TEXT.items()]
    _write(_kit() / "LEDGER.md", ("\n".join(lines) + "\n").encode())


def reconcile(legacy_dir: str, app_root: str = "") -> dict:
    """Scan a legacy folder against the new front UI and write the ledger. Reads only.
    Run it again at any time: decisions already made are kept unless the file changed."""
    man = {f["path"]: f for f in index()["manifest"]["files"]}
    new_norm = {f["norm"]: p for p, f in man.items() if f.get("norm")}
    hist = index().get("history", {})
    legacy = pathlib.Path(legacy_dir)
    root = pathlib.Path(app_root) if app_root else _find_app_root(legacy, set(man))
    old = {e["path"]: e for e in ledger().get("entries", [])}
    entries, seen = [], set()

    def add(path, zone, bucket, action, auto, legacy_sha, note):
        e = {"id": hashlib.sha1(path.encode()).hexdigest()[:8], "path": path, "zone": zone,
             "bucket": bucket, "action": action, "auto": auto, "legacy_sha": legacy_sha,
             "status": "pending", "decision": None, "note": note}
        prev = old.get(path)
        if prev and prev.get("legacy_sha") == legacy_sha and prev.get("bucket") == bucket:
            e.update(status=prev["status"], decision=prev.get("decision"),
                     note=prev.get("note") or note, batch=prev.get("batch"))
        elif prev and prev.get("status") != "pending":
            e["note"] = "changed since the last scan; decide again. " + note
        if bucket == "IDENTICAL":
            e["status"] = "verified"
        entries.append(e)

    count = 0
    for d, dirs, names in os.walk(legacy):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("_legacy")
                         and not x.startswith("app_legacy_"))
        for name in sorted(names):
            p = pathlib.Path(d) / name
            if p.suffix == ".pyc":
                continue
            count += 1
            if count > 20000:
                break
            rel_legacy = p.relative_to(legacy).as_posix()
            rel_app = _rel(p, root)
            data = _read(p)
            if data is None:
                add(rel_legacy, "OTHER", "UNREADABLE", "ask", False, None,
                    "could not be read as a file; it may be a notebook. Export its source and scan again")
                continue
            raw, nh = sha(data), norm_hash(data)
            in_new = rel_app in man if rel_app is not None else False
            zone = _zone(rel_app if in_new else None, rel_legacy, rel_app is not None)
            h = hist.get(nh or "b:" + raw[:16])
            if in_new:
                seen.add(rel_app)
                if raw == man[rel_app]["sha256"]:
                    add(rel_legacy, zone, "IDENTICAL", "keep", True, raw, "")
                elif nh and nh == man[rel_app].get("norm"):
                    add(rel_legacy, zone, "WHITESPACE_ONLY", "take_new", True, raw,
                        "same content as the new file apart from spacing or line endings")
                elif h:
                    add(rel_legacy, zone, "OLD_VERSION", "take_new", True, raw,
                        f"an unmodified earlier version of the source repository ({h[1]}, {h[0]})")
                elif zone == "SEAM":
                    add(rel_legacy, zone, "LOCALLY_CHANGED", "review_merge", False, raw,
                        "matches no version of the source repository: it was changed in this workspace. "
                        "Read the difference before anything replaces it")
                else:
                    add(rel_legacy, zone, "LOCALLY_CHANGED", "take_new", False, raw,
                        "changed in this workspace. The new version wins in this zone; "
                        "the legacy copy goes to backup. Confirm")
            elif nh and nh in new_norm:
                add(rel_legacy, zone, "MOVED", "set_aside", rel_app is not None, raw,
                    f"same content as the new file {new_norm[nh]}, at a different path")
            elif h:
                inside = rel_app is not None and zone not in ("PIPELINE",)
                add(rel_legacy, zone, "FROM_SOURCE_REPO", "set_aside" if inside else "keep", True, raw,
                    f"a file of the source repository ({h[1]}, {h[0]}) that the new front UI no longer has"
                    if inside else f"from the source repository ({h[1]}, {h[0]}); reusable as it is")
            elif zone == "PIPELINE":
                add(rel_legacy, zone, "LOCAL_ONLY", "keep", True, raw, "deployment file; never replaced")
            elif zone == "BACKEND":
                add(rel_legacy, zone, "LOCAL_ONLY", "keep", True, raw,
                    "built in this workspace. Catalog what it creates or reads and map it to the contract")
            elif zone == "UI":
                add(rel_legacy, zone, "LOCAL_ONLY", "set_aside", False, raw,
                    "a legacy front UI file the new front UI does not have. Proposed: set aside. "
                    "Confirm it holds nothing still needed")
            else:
                add(rel_legacy, zone, "LOCAL_ONLY", "ask", False, raw,
                    "built in this workspace, purpose unknown. Ask the owner")
    for rel in sorted(set(man) - seen):
        add(_rel(root / rel, legacy) or rel, _zone(rel, rel, True), "NEW_ONLY", "add", True, None, "")
    led = {"legacy_dir": str(legacy), "app_root": str(root), "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "entries": entries}
    _save_ledger(led)
    by = Counter(e["bucket"] for e in entries)
    print(f"scanned {count} legacy files under {legacy}\napp root: {root}")
    for b in ("IDENTICAL", "WHITESPACE_ONLY", "OLD_VERSION", "LOCALLY_CHANGED", "MOVED",
              "FROM_SOURCE_REPO", "LOCAL_ONLY", "UNREADABLE", "NEW_ONLY"):
        if by.get(b):
            print(f"  {b:<17} {by[b]:>4}")
    hold = [e for e in entries if not e["auto"] and e["status"] == "pending"]
    print(f"{len(hold)} files need a decision; see LEDGER.md in {_kit()}")
    reuse(str(root))
    return led


def decide(entry_id: str, decision: str, note: str = "") -> None:
    """decision: take_new, keep_legacy, set_aside, merged (you edited the file by hand), defer."""
    led = ledger()
    for e in led["entries"]:
        if e["id"] == entry_id:
            e["decision"], e["status"] = decision, "pending"
            if note:
                e["note"] = note
            _save_ledger(led)
            print(f"{e['path']}: decision recorded: {decision}")
            return
    print("no ledger entry with id", entry_id)


def apply(ids=None, auto: bool = False, limit: int = 40) -> str:
    """Carry out pending entries: the listed ids, or with auto=True every entry that needs no
    decision. At most `limit` files per call. Returns the batch id, which rollback() takes."""
    led, files = ledger(), _files()
    legacy, root = pathlib.Path(led["legacy_dir"]), pathlib.Path(led["app_root"])
    batch = time.strftime("b%Y%m%d_%H%M%S")
    done_n, waiting, skipped = 0, [], []
    for e in led["entries"]:
        if e["status"] != "pending" or done_n >= limit:
            continue
        act = e.get("decision") or e["action"]
        chosen = (ids and e["id"] in ids) or (auto and e["auto"] and not e.get("decision")) \
            or (auto and e.get("decision") in ("take_new", "set_aside", "keep_legacy", "merged"))
        if not chosen or act in ("ask", "review_merge", "defer"):
            continue
        path = legacy / e["path"]
        now = sha(path.read_bytes()) if path.is_file() else None
        if now != e["legacy_sha"]:
            skipped.append(e["path"])
            e["note"] = "the file changed after the scan; run reconcile() again before applying"
            continue
        if act in ("keep", "keep_legacy", "merged"):
            e["status"], e["batch"] = "applied", batch
        elif act in ("take_new", "add"):
            dest = "app/" + (_rel(path, root) or e["path"])
            if dest not in files or not _materialize(dest, files[dest]):
                waiting.append(e["path"])
                continue
            if now:
                _write(_kit() / "backup" / batch / e["path"], path.read_bytes())
            _write(path, (_parts() / dest).read_bytes())
            e["status"], e["batch"] = "applied", batch
        elif act == "set_aside":
            aside = _kit() / "set_aside" / batch / e["path"]
            aside.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(aside))
            e["status"], e["batch"] = "applied", batch
        else:
            continue
        done_n += 1
    _save_ledger(led)
    print(f"batch {batch}: {done_n} entries applied")
    if waiting:
        print(f"  {len(waiting)} wait for a paste unit that has not arrived, for example {waiting[:3]}. Run status().")
    if skipped:
        print(f"  {len(skipped)} skipped because the file changed after the scan: {skipped[:5]}")
    left = sum(1 for e in led["entries"] if e["status"] == "pending")
    print(f"  {left} entries still pending")
    return batch


def rollback(batch: str) -> None:
    """Undo one batch: restore replaced files, put set-aside files back, remove files it added."""
    led = ledger()
    legacy = pathlib.Path(led["legacy_dir"])
    n = 0
    for e in led["entries"]:
        if e.get("batch") != batch or e["status"] not in ("applied", "verified"):
            continue
        path = legacy / e["path"]
        saved = _kit() / "backup" / batch / e["path"]
        aside = _kit() / "set_aside" / batch / e["path"]
        if saved.is_file():
            _write(path, saved.read_bytes())
        elif aside.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(aside), str(path))
        elif e["bucket"] == "NEW_ONLY" and path.is_file():
            os.remove(path)             # a file this kit added; nothing of the legacy is lost
        e["status"], e["batch"] = "pending", None
        n += 1
    _save_ledger(led)
    print(f"batch {batch} rolled back: {n} entries are pending again")


def check() -> dict:
    """Is the merged app root sound? Compiles every .py, then compares with the manifest.
    A difference is accepted only where the ledger records keep_legacy or merged."""
    led = ledger()
    legacy, root = pathlib.Path(led["legacy_dir"]), pathlib.Path(led["app_root"])
    man = {f["path"]: f["sha256"] for f in index()["manifest"]["files"]}
    accepted = {_rel(legacy / e["path"], root) for e in led["entries"]
                if e.get("decision") in ("keep_legacy", "merged")} - {None}
    syntax, same, differ, missing = [], 0, [], []
    for rel, want in man.items():
        p = root / rel
        if not p.is_file():
            missing.append(rel)
            continue
        data = p.read_bytes()
        if rel.endswith(".py"):
            try:
                compile(data, rel, "exec")
            except SyntaxError as exc:
                syntax.append(f"{rel}: line {exc.lineno}: {exc.msg}")
        if sha(data) == want:
            same += 1
        elif rel not in accepted:
            differ.append(rel)
    bad = set(differ) | set(missing)
    for e in led["entries"]:
        if e["status"] == "applied" and _rel(legacy / e["path"], root) not in bad:
            e["status"] = "verified"
    _save_ledger(led)
    acc = sorted(a for a in accepted if a in man)
    print(f"app root {root}: {same} of {len(man)} files identical to the new front UI; "
          f"{len(acc)} differ by a recorded decision; {len(differ)} differ with no decision; "
          f"{len(missing)} missing; {len(syntax)} syntax errors")
    for label, items in (("differs, no decision", differ), ("missing", missing), ("syntax error", syntax)):
        for x in items[:15]:
            print(f"  {label}: {x}")
    tiers = {d: f["tier"] for d, f in _files().items()}
    ok = not differ and not syntax and not [m for m in missing if tiers.get("app/" + m, 9) in START_TIERS]
    print("RESULT: " + ("PASS" if ok and not missing else "PASS for starting; optional files still missing"
                        if ok else "FAIL"))
    return {"ok": ok, "identical": same, "accepted": acc, "differ": differ, "missing": missing, "syntax": syntax}
