# Databricks notebook source
# MAGIC %md
# MAGIC # Install the Air Carrier front UI from the upload pack
# MAGIC
# MAGIC **What this does.** It rebuilds the whole package from the pack files beside this notebook:
# MAGIC the `app/` folder (141 files) and the prompts, probe, contract, tools and documents that go
# MAGIC with it. Then it checks every app file against its sha256 in `MANIFEST.json`. It writes only
# MAGIC inside `TARGET_DIR`. It deletes nothing. It makes no network call.
# MAGIC
# MAGIC **What must be beside this notebook.** Either `front_ui.tar.gz`, or all of the
# MAGIC `front_ui.partNN.b64.txt` files. `pack_info.json` should be there too. With it, the notebook
# MAGIC can prove the archive arrived unchanged before it unpacks anything.
# MAGIC
# MAGIC **How to run.** Attach any cluster (a classic cluster is fine). Edit the three settings in the
# MAGIC next cell if needed. Run all. Read the last cell's output: it must end with `RESULT: PASS`.

# COMMAND ----------

# Settings.
PACK_DIR = ""              # Folder holding the pack files. Blank = the folder this notebook is in.
TARGET_DIR = ""            # Folder to write into. app/, prompts/, backend/ ... go inside it. Blank = <PACK_DIR>/installed
IF_TARGET_EXISTS = "stop"  # "stop" or "set_aside". set_aside renames an existing app/ to app_legacy_<time>.

# COMMAND ----------

import base64
import hashlib
import io
import json
import os
import pathlib
import tarfile
import time


def _notebook_dir() -> str:
    try:
        ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()  # noqa: F821
        p = ctx.notebookPath().get()
        if not p.startswith("/Workspace"):
            p = "/Workspace" + p
        return os.path.dirname(p)
    except Exception:  # not in a notebook, or the context is not readable on this cluster
        return os.getcwd()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def load_archive(pack_dir: pathlib.Path) -> tuple[bytes, list[str]]:
    """The archive bytes, from the .tar.gz or from the text parts, with every check that can be made."""
    notes = []
    info = None
    if (pack_dir / "pack_info.json").exists():
        info = json.loads((pack_dir / "pack_info.json").read_text(encoding="utf-8"))
    else:
        notes.append("pack_info.json is not here, so the archive hash could not be checked before "
                     "unpacking. Each file is still checked against MANIFEST.json afterwards.")
    tgz = pack_dir / "front_ui.tar.gz"
    if tgz.exists():
        blob = tgz.read_bytes()
        notes.append(f"read front_ui.tar.gz, {len(blob):,} bytes")
    else:
        parts = sorted(pack_dir.glob("front_ui.part*.b64.txt"))
        if not parts:
            raise FileNotFoundError(
                f"No pack files in {pack_dir}. Expected front_ui.tar.gz or front_ui.partNN.b64.txt.")
        if info:
            want = [p["name"] for p in info["parts"]]
            have = [p.name for p in parts]
            if want != have:
                raise RuntimeError(f"Part files do not match pack_info.json. Expected {want}, found {have}.")
        text = []
        for i, p in enumerate(parts):
            chunk = "".join(p.read_text(encoding="ascii").split())   # drops any newline an upload added
            if info and _sha(chunk.encode()) != info["parts"][i]["sha256"]:
                raise RuntimeError(f"{p.name} changed in transfer: its sha256 does not match pack_info.json. "
                                   "Upload that file again.")
            text.append(chunk)
        blob = base64.b64decode("".join(text), validate=True)
        notes.append(f"joined {len(parts)} text parts into {len(blob):,} bytes")
    if info:
        if _sha(blob) != info["archive_sha256"]:
            raise RuntimeError("The archive changed in transfer: its sha256 does not match pack_info.json. "
                               "Nothing was unpacked.")
        notes.append("archive sha256 matches pack_info.json")
    return blob, notes


def unpack(blob: bytes, target: pathlib.Path) -> dict:
    """Write the package under target. Refuses any path that would land outside it."""
    written = 0
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for m in tar:
            if not m.isfile():
                continue
            rel = pathlib.PurePosixPath(m.name)
            if rel.is_absolute() or ".." in rel.parts or m.name.startswith(("/", "\\")):
                raise RuntimeError(f"Unexpected path in the archive: {m.name}. Nothing more was written.")
            dest = target.joinpath(*rel.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = tar.extractfile(m).read()
            with open(dest, "wb") as f:
                f.write(data)
            written += 1
    return {"written": written}


def verify(target: pathlib.Path) -> dict:
    man = json.loads((target / "MANIFEST.json").read_text(encoding="utf-8"))
    missing, changed = [], []
    for f in man["files"]:
        p = target / "app" / f["path"]
        if not p.is_file():
            missing.append(f["path"])
        elif _sha(p.read_bytes()) != f["sha256"]:
            changed.append(f["path"])
    html = sorted(p.name for p in (target / "app" / "templates").glob("*.html"))
    want_html = sorted(f["path"].split("/", 1)[1] for f in man["files"]
                       if f["path"].startswith("templates/"))
    return {"expected": man["file_count"], "missing": missing, "changed": changed,
            "templates_expected": len(want_html), "templates_found": len(html),
            "source_commit": man["source_commit"], "ok": not missing and not changed and html == want_html}


def install(pack_dir: str = "", target_dir: str = "", if_target_exists: str = "stop") -> dict:
    pack = pathlib.Path(pack_dir or _notebook_dir())
    target = pathlib.Path(target_dir) if target_dir else pack / "installed"
    report = {"pack_dir": str(pack), "target_dir": str(target), "notes": []}
    app = target / "app"
    if app.exists() and any(app.iterdir()):
        if if_target_exists != "set_aside":
            report.update(ok=False, stopped=f"{app} already exists and is not empty. Nothing was changed. "
                          "Set IF_TARGET_EXISTS = \"set_aside\" to rename it and install beside it.")
            return report
        aside = target / ("app_legacy_" + time.strftime("%Y%m%d_%H%M%S"))
        os.rename(app, aside)
        report["notes"].append(f"existing app/ renamed to {aside.name}; nothing was deleted")
    blob, notes = load_archive(pack)
    report["notes"] += notes
    report["archive_sha256"] = _sha(blob)
    try:
        report.update(unpack(blob, target))
    except OSError as exc:
        report.update(ok=False, stopped=(
            f"Could not write under {target} ({type(exc).__name__}: {exc}). Writing workspace files "
            "from a cluster needs Databricks Runtime 11.3 or later with workspace files turned on. "
            "Try another cluster, or set TARGET_DIR to a folder you can write to."))
        return report
    report.update(verify(target))
    return report


# COMMAND ----------

REPORT = install(PACK_DIR, TARGET_DIR, IF_TARGET_EXISTS)
for line in REPORT.get("notes", []):
    print("note:", line)
print("pack folder  :", REPORT["pack_dir"])
print("target folder:", REPORT["target_dir"])
if REPORT.get("stopped"):
    print("STOPPED:", REPORT["stopped"])
else:
    print(f"files written: {REPORT['written']} ({REPORT['expected']} app files, the rest prompts, tools and documents)")
    print(f"templates    : {REPORT['templates_found']} of {REPORT['templates_expected']} .html files")
    for key in ("missing", "changed"):
        for rel in REPORT[key]:
            print(f"  {key}: {rel}")
    print("source commit:", REPORT["source_commit"])
print("RESULT:", "PASS, app/ matches the manifest byte for byte" if REPORT.get("ok") else "FAIL")
try:
    with open(os.path.join(REPORT["target_dir"], "INSTALL_REPORT.json"), "w", encoding="utf-8") as f:
        json.dump(REPORT, f, indent=1)
except OSError:
    pass

# COMMAND ----------

# MAGIC %md
# MAGIC **After `RESULT: PASS`.** The package is at `<TARGET_DIR>`, with the front UI in `<TARGET_DIR>/app`.
# MAGIC Its `app.yaml` is the step 1 file: it starts with no backend. Next, open `START_HERE.md` there
# MAGIC and go on from step 6: give Genie Code `prompts/0_find_inputs.genie.md`, then prompt 1 or 1M, or copy `app/` into the GitLab repository folder that the
# MAGIC Dragon pipeline deploys.
