#!/usr/bin/env python3
"""Check an app/ folder against MANIFEST.json. Standard library only.

    python verify_tree.py <path-to-app-folder> [path-to-MANIFEST.json]

Reports every file that is missing, changed or extra, and exits 0 only when
the folder is byte for byte what the manifest lists. Runs the same way on a
laptop, on a Databricks cluster and inside a notebook (call verify()).

A file listed in ALLOWED_TO_DIFFER may differ without failing, because it is
configuration that is meant to change per workspace. It is still reported.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ALLOWED_TO_DIFFER = {"app.yaml", "requirements.txt"}
IGNORE_DIRS = {"__pycache__"}
IGNORE_SUFFIXES = {".pyc"}


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def walk(root: pathlib.Path) -> dict[str, pathlib.Path]:
    out = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if any(part in IGNORE_DIRS for part in rel.parts) or p.suffix in IGNORE_SUFFIXES:
            continue
        out[rel.as_posix()] = p
    return out


def verify(app_dir, manifest_path=None) -> dict:
    app_dir = pathlib.Path(app_dir)
    manifest_path = pathlib.Path(manifest_path) if manifest_path else app_dir.parent / "MANIFEST.json"
    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    want = {f["path"]: f for f in man["files"]}
    have = walk(app_dir)
    missing = sorted(set(want) - set(have))
    extra = sorted(set(have) - set(want))
    changed, allowed = [], []
    for rel in sorted(set(want) & set(have)):
        if sha256_file(have[rel]) != want[rel]["sha256"]:
            (allowed if rel in ALLOWED_TO_DIFFER else changed).append(rel)
    # A workspace import can turn templates/x.html into a notebook named x.
    renamed = [m for m in missing
               if (app_dir / m).with_suffix("").exists() and not (app_dir / m).exists()]
    ok = not missing and not changed
    return {"ok": ok, "expected_files": len(want), "found_files": len(have),
            "missing": missing, "changed": changed, "changed_but_allowed": allowed,
            "extra": extra, "lost_their_extension": renamed,
            "source_commit": man.get("source_commit")}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    r = verify(argv[1], argv[2] if len(argv) > 2 else None)
    print(f"expected {r['expected_files']} files, found {r['found_files']} "
          f"(source commit {r['source_commit']})")
    for key in ("missing", "changed", "lost_their_extension", "changed_but_allowed", "extra"):
        for rel in r[key]:
            print(f"  {key:<22} {rel}")
    print("RESULT: " + ("PASS, the folder matches the manifest" if r["ok"]
                        else "FAIL, see the lines above"))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
