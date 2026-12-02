#!/usr/bin/env python3
"""Cut the front UI into paste units for a workspace that accepts no file upload at all.

    python tools/build_paste_kit.py [--unit-kb 450] [--packed]      (run from the advana-fm-front-ui folder)

Writes paste-kit/unit_000_bootstrap.txt, unit_001 ... unit_NNN, commands_cell.txt and README.md.
Each unit file is the complete text of one notebook cell: open it, select all, copy, paste into
a cell in the other workspace, run. Every unit checks its own sha256 when it runs, so a paste
that lost or changed characters is reported at once and nothing is written from it.

Units are ordered by tier, so a paste that stops early still leaves something that works:
  tier 0  prompts, probe, contract, tools        tier 3  fonts, icons, thumbnails
  tier 1  code, templates, CSS, JS               tier 4  search index
  tier 2  page data                              tier 5  full-size photographs
The app starts and renders every page with tiers 1 and 2.

Code and documents travel as readable text. Data and binary files travel as base64 of a
.tar.gz. --packed sends everything packed, for an editor that changes pasted text.
--unit-kb sets the size of a unit in thousands of characters.

data/kb/lexical.json (5.8 MB) is not sent. The runtime rebuilds it from chunks.json to the
same bytes; this script checks that before leaving it out.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import pathlib
import sys
import tarfile

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
import kit_runtime as rt  # noqa: E402
from build_pack import SUPPORT  # noqa: E402
from verify_tree import walk  # noqa: E402

OUT = HERE / "paste-kit"
PLAIN_EXT = {".py", ".md", ".html", ".css", ".js", ".yaml", ".yml", ".sql", ".txt"}
PREAMBLE = '''KIT_DIR = ""   # leave blank: the kit folder is "_kit" beside this notebook
import os
if not KIT_DIR:
    try:
        _p = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
        KIT_DIR = os.path.join(os.path.dirname(_p if _p.startswith("/Workspace") else "/Workspace" + _p), "_kit")
    except Exception:
        KIT_DIR = os.path.join(os.getcwd(), "_kit")
'''
LOAD = 'exec(open(os.path.join(KIT_DIR, "kit_runtime.py"), encoding="utf-8").read())\n'


def tier_of(rel: str) -> int:
    if rel.startswith("data/kb/"):
        return 4
    if rel.startswith("static/img/") and not rel.endswith("-thumb.jpg"):
        return 5
    if rel.startswith(("static/fonts/", "static/img/", "static/favicon", "static/apple")):
        return 3
    return 2 if rel.startswith("data/") else 1


def quote_for(data: bytes, ext: str):
    """The triple quote that can hold this file as a raw string, or None if it must be packed."""
    if ext not in PLAIN_EXT:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\r" in text or "\x00" in text or text.endswith("\\"):
        return None
    if any(line.startswith(("# COMMAND -", "# MAGIC", "# Databricks notebook source")) for line in text.split("\n")):
        return None                     # notebook marker lines must not sit as text inside a cell
    for q in ("'''", '"""'):
        if q not in text and not text.endswith(q[0]):
            return q
    return None


def tar_b64(members: list[tuple[str, bytes]]) -> str:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname = len(data), 0, 0o644, 0, 0, "", ""
            tar.addfile(ti, io.BytesIO(data))
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(raw.getvalue())
    return base64.b64encode(out.getvalue()).decode("ascii")


def wrap(b64: str, width: int = 100) -> str:
    return "\n".join(b64[i:i + width] for i in range(0, len(b64), width))


def main(argv: list[str]) -> int:
    cap = 450_000
    if "--unit-kb" in argv:
        cap = int(argv[argv.index("--unit-kb") + 1]) * 1000
    packed_only = "--packed" in argv

    manifest = json.loads((HERE / "MANIFEST.json").read_text(encoding="utf-8"))
    app = walk(HERE / "app")
    for f in manifest["files"]:
        f["norm"] = rt.norm_hash(app[f["path"]].read_bytes())

    files = []                                   # (tier, dest, bytes)
    for pat in SUPPORT:
        for p in sorted(HERE.glob(pat)):
            if p.is_file():
                files.append((0, "support/" + p.relative_to(HERE).as_posix(), p.read_bytes()))
    derived = []
    for rel, p in app.items():
        data = p.read_bytes()
        if rel == "data/kb/lexical.json":
            chunks = json.loads(app["data/kb/chunks.json"].read_text(encoding="utf-8"))
            if rt.sha(rt.build_lexical(chunks)) == rt.sha(data):
                derived.append({"dest": "app/" + rel, "sha256": rt.sha(data), "tier": 4,
                                "from": "app/data/kb/chunks.json"})
                continue
            print("lexical.json could not be reproduced from chunks.json; it will be sent in full")
        files.append((tier_of(rel), "app/" + rel, data))
    files.sort(key=lambda f: (f[0], f[1]))

    units = []                                   # {tier, mode, items, body}

    def new_unit(tier, mode, items, body):
        units.append({"tier": tier, "mode": mode, "items": items, "body": body})

    plain_buf, plain_size, pack_buf, pack_size = [], 0, [], 0

    def flush_plain(tier):
        nonlocal plain_buf, plain_size
        if plain_buf:
            body = "".join(f'plain({dest!r}, "{rt.sha(data)}", r{q}\n{data.decode("utf-8")}{q})\n'
                           for dest, data, q in plain_buf)
            new_unit(tier, "plain", [{"dest": d, "sha256": rt.sha(b), "bytes": len(b)} for d, b, _ in plain_buf], body)
            plain_buf, plain_size = [], 0

    def flush_pack(tier):
        nonlocal pack_buf, pack_size
        if pack_buf:
            b64 = tar_b64(pack_buf)
            new_unit(tier, "packed", [{"dest": d, "sha256": rt.sha(b), "bytes": len(b)} for d, b in pack_buf],
                     f'pack("@ID@", "{rt.sha(b64.encode())}", """\n{wrap(b64)}\n""")\n')
            pack_buf, pack_size = [], 0

    for tier in sorted({f[0] for f in files}):
        for _t, dest, data in [f for f in files if f[0] == tier]:
            q = None if packed_only else quote_for(data, pathlib.PurePosixPath(dest).suffix.lower())
            if q and tier in (0, 1):
                if plain_size + len(data) > cap and plain_buf:
                    flush_plain(tier)
                plain_buf.append((dest, data, q))
                plain_size += len(data)
                continue
            gz = gzip.compress(data, 9, mtime=0)
            est = len(gz) * 4 // 3
            if est > cap:                        # a big file: its gzip stream is cut into parts
                step = cap * 3 // 4
                pieces = [gz[i:i + step] for i in range(0, len(gz), step)]
                for n, piece in enumerate(pieces, 1):
                    b64 = tar_b64([(f"{dest}.gzpart{n:02d}of{len(pieces):02d}", piece)])
                    new_unit(tier, "packed", [{"dest": dest, "sha256": rt.sha(data), "bytes": len(data),
                                               "part": n, "parts": len(pieces), "part_sha256": rt.sha(piece)}],
                             f'pack("@ID@", "{rt.sha(b64.encode())}", """\n{wrap(b64)}\n""")\n')
                continue
            if pack_size + est > cap and pack_buf:
                flush_pack(tier)
            pack_buf.append((dest, data))
            pack_size += est
        flush_plain(tier)
        flush_pack(tier)
    units.sort(key=lambda u: (u["tier"], u["mode"] != "plain"))

    total = len(units)
    history = {}
    hp = HERE / "merge" / "history_fingerprints.json"
    if hp.exists():
        history = json.loads(hp.read_text(encoding="utf-8"))["fingerprints"]
    index = {"source_commit": manifest["source_commit"], "manifest": manifest, "derived": derived,
             "units": [{"id": f"{n:03d}", "tier": u["tier"], "mode": u["mode"], "items": u["items"]}
                       for n, u in enumerate(units, 1)],
             "history": history}

    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("unit_*.txt"):
        old.unlink()
    rows = []
    for n, u in enumerate(units, 1):
        uid = f"{n:03d}"
        head = (f"# Air Carrier front UI paste kit. Unit {uid} of {total:03d}. Tier {u['tier']}: "
                f"{rt.TIER_NAMES[u['tier']]}. {len(u['items'])} file(s), {u['mode']}.\n"
                "# Paste this whole text into one notebook cell and run it. Unit 000 must have run first.\n")
        text = head + PREAMBLE + LOAD + u["body"].replace("@ID@", uid) + f'done("{uid}")\n'
        name = f"unit_{uid}_tier{u['tier']}_{u['mode']}.txt"
        (OUT / name).write_text(text, encoding="utf-8", newline="")
        what = u["items"][0]["dest"] + (f" part {u['items'][0]['part']} of {u['items'][0]['parts']}"
                                        if "part" in u["items"][0] else
                                        f" ... ({len(u['items'])} files)" if len(u["items"]) > 1 else "")
        rows.append((uid, u["tier"], u["mode"], len(text), what))

    def emb(name: str, data: bytes) -> str:
        b64 = base64.b64encode(gzip.compress(data, 9, mtime=0)).decode()
        return f'_put({name!r}, "{rt.sha(data)}", """\n{wrap(b64)}\n""")\n'

    runtime = (HERE / "tools" / "kit_runtime.py").read_bytes()
    q = quote_for(runtime, ".py")
    boot = (f"# Air Carrier front UI paste kit. Unit 000 of {total:03d}: the bootstrap. Paste into one notebook cell and run.\n"
            "# It creates the folder _kit beside this notebook and writes two files there: the kit's own\n"
            "# code (readable below) and its index. It changes nothing else.\n"
            + PREAMBLE +
            "import base64, gzip, hashlib\n"
            "def _put(name, sha256, text, packed=True):\n"
            "    data = gzip.decompress(base64.b64decode(''.join(text.split()))) if packed else text[1:].encode('utf-8')\n"
            "    assert hashlib.sha256(data).hexdigest() == sha256, name + ': the pasted text is damaged. Paste unit 000 again.'\n"
            "    os.makedirs(KIT_DIR, exist_ok=True)\n"
            "    with open(os.path.join(KIT_DIR, name), 'wb') as f:\n"
            "        f.write(data)\n"
            + (f'_put("kit_runtime.py", "{rt.sha(runtime)}", r{q}\n{runtime.decode("utf-8")}{q}, packed=False)\n'
               if q and not packed_only else emb("kit_runtime.py", runtime))
            + emb("index.json", json.dumps(index, separators=(",", ":")).encode())
            + LOAD + 'print("kit folder:", KIT_DIR)\nstatus()\n')
    (OUT / "unit_000_bootstrap.txt").write_text(boot, encoding="utf-8", newline="")
    rows.insert(0, ("000", "-", "bootstrap", len(boot), "kit_runtime.py, index.json"))

    (OUT / "commands_cell.txt").write_text(
        "# Air Carrier front UI paste kit: commands. Keep this in its own notebook cell.\n"
        "# Remove the # in front of one command, run the cell, put the # back.\n"
        + PREAMBLE + LOAD +
        "status()                                   # what has arrived, which units are still needed\n"
        "# reuse('/Workspace/path/to/legacy/app')    # take files a legacy folder already has, byte for byte\n"
        "# finish()                                  # write the folder advana-fm-front-ui beside this notebook\n"
        "# finish('/Workspace/path/target', if_exists='set_aside')\n"
        "# --- merging with a legacy version ---\n"
        "# reconcile('/Workspace/path/to/legacy')    # scan, sort every file into a bucket, write _kit/LEDGER.md\n"
        "# decide('1a2b3c4d', 'keep_legacy', 'has the working Hive connection')   # or take_new, set_aside, merged, defer\n"
        "# batch = apply(auto=True)                  # carry out everything that needs no decision, at most 40 files\n"
        "# batch = apply(ids=['1a2b3c4d'])           # carry out named entries\n"
        "# rollback('b20261201_203000')              # undo one batch\n"
        "# check()                                   # compile every .py and compare the app root with the manifest\n",
        encoding="utf-8", newline="")

    by_tier = {}
    for uid, tier, mode, chars, what in rows[1:]:
        t = by_tier.setdefault(tier, [0, 0])
        t[0] += 1
        t[1] += chars
    lines = ["# Paste kit", "",
             "For a workspace where nothing can be uploaded and everything is copied and pasted.",
             f"Built from source commit {manifest['source_commit'][:7]}. {total + 1} units, "
             f"{sum(r[3] for r in rows):,} characters in all.", "",
             "## How", "",
             "1. In the other workspace create one notebook in an empty folder and attach a cluster.",
             "2. Open `unit_000_bootstrap.txt` here, select all, copy. Paste into a cell there. Run.",
             "3. Paste `commands_cell.txt` into a second cell. It holds `status()` and the other commands.",
             "4. For each further unit: open the file, select all, copy, paste into a third cell, run, read",
             "   the last line (`unit NNN ok`), then replace the cell's content with the next unit.",
             "   The files are kept on disk under `_kit/`, so the cell can be reused and a restart loses nothing.",
             "5. Units may be pasted in any order and repeated. `status()` lists what is still needed.",
             "6. When tiers 1 and 2 are complete the app can start. Run `finish()` or, to merge into a legacy",
             "   folder, `reconcile()` and `apply()`.", "",
             "If a unit reports DAMAGED, the editor or the clipboard changed the text. Paste it again. If a",
             "readable unit fails twice, rebuild with `python tools/build_paste_kit.py --packed`.", "",
             "## Size by tier", "", "| Tier | What | Units | Characters |", "|---|---|---|---|"]
    lines += [f"| {t} | {rt.TIER_NAMES[t]} | {by_tier[t][0]} | {by_tier[t][1]:,} |" for t in sorted(by_tier)]
    lines += ["", "## Units", "", "| Unit | Tier | Form | Characters | Contents |", "|---|---|---|---|---|"]
    lines += [f"| {uid} | {tier} | {mode} | {chars:,} | `{what}` |" for uid, tier, mode, chars, what in rows]
    (OUT / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "index.json").write_text(json.dumps(index, separators=(",", ":")), encoding="utf-8")

    print(f"{total + 1} units in {OUT.relative_to(HERE)}/, {sum(r[3] for r in rows):,} characters; "
          f"history fingerprints: {len(history)}; derived, not sent: {[d['dest'] for d in derived]}")
    for t in sorted(by_tier):
        print(f"  tier {t}: {by_tier[t][0]:>2} units, {by_tier[t][1]:>9,} characters  {rt.TIER_NAMES[t]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
