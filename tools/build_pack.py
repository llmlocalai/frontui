#!/usr/bin/env python3
"""Rebuild MANIFEST.json and the upload pack from app/. Standard library only.

    python tools/build_pack.py            (run from the advana-fm-front-ui folder)

Writes:
    MANIFEST.json                       path, bytes and sha256 of every file in app/
    upload-pack/front_ui.tar.gz         the whole package: app/, MANIFEST.json, and the prompts,
                                        probe, contract, tools and documents beside them
    upload-pack/front_ui.partNN.b64.txt the same archive as plain text parts
    upload-pack/pack_info.json          sha256 of the archive and of each part

The archive is deterministic: sorted names, fixed timestamps and owners. The
same app/ always produces the same archive hash, so a hash that differs after
a transfer means the bytes changed on the way.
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
APP = HERE / "app"
PACK = HERE / "upload-pack"
PART_CHARS = 2_400_000          # text characters per part file, about 2.4 MB
SOURCE_REPO = "llmlocalai/gsa-hackathon-mcp-creator-and-agent-for-cvn"
SOURCE_PATH = "the-one-hub/ops-center/app"
CHANGED_FROM_SOURCE = ["app.yaml"]
# Everything outside app/ that the other workspace needs. The paste kit sends the same list.
SUPPORT = ["START_HERE.md", "AGENTS.md", "README.md", "MANIFEST.json", "prompts/*.md",
           "backend/BACKEND_CONTRACT.md", "backend/00_backend_probe.py", "backend/bm25_parity_reference.json",
           "backend/ddl_reference/*", "config/*", "tools/verify_tree.py", "tools/smoke_test.py", "checks/*.py"]
# Only in the upload pack: what prompt 1M needs to set the merge kit up from an uploaded folder.
PACK_EXTRA = ["tools/kit_runtime.py", "paste-kit/index.json", "paste-kit/commands_cell.txt"]

sys.path.insert(0, str(HERE / "tools"))
from verify_tree import sha256_file, walk  # noqa: E402


def build_manifest(source_commit: str) -> dict:
    files = [{"path": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p)}
             for rel, p in walk(APP).items()]
    tree = hashlib.sha256("\n".join(f"{f['sha256']}  {f['path']}" for f in files).encode()).hexdigest()
    return {"what": "Air Carrier front center, the front UI layer, for Advana FM",
            "source_repo": SOURCE_REPO, "source_path": SOURCE_PATH,
            "source_commit": source_commit,
            "changed_from_source": CHANGED_FROM_SOURCE,
            "file_count": len(files), "total_bytes": sum(f["bytes"] for f in files),
            "tree_sha256": tree, "files": files}


def build_tar(manifest_bytes: bytes) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        def add(name: str, data: bytes) -> None:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode = len(data), 0, 0o644
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            tar.addfile(ti, io.BytesIO(data))
        add("MANIFEST.json", manifest_bytes)
        for rel, p in walk(APP).items():
            add("app/" + rel, p.read_bytes())
        for pat in SUPPORT + PACK_EXTRA:
            for p in sorted(HERE.glob(pat)):
                rel = p.relative_to(HERE).as_posix()
                if p.is_file() and rel != "MANIFEST.json":
                    add(rel, p.read_bytes())
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(raw.getvalue())
    return out.getvalue()


def main() -> int:
    old = {}
    if (HERE / "MANIFEST.json").exists():
        old = json.loads((HERE / "MANIFEST.json").read_text(encoding="utf-8"))
    commit = sys.argv[1] if len(sys.argv) > 1 else old.get("source_commit", "unknown")
    man = build_manifest(commit)
    man_bytes = (json.dumps(man, indent=1) + "\n").encode()
    (HERE / "MANIFEST.json").write_bytes(man_bytes)

    PACK.mkdir(exist_ok=True)
    blob = build_tar(man_bytes)
    (PACK / "front_ui.tar.gz").write_bytes(blob)
    text = base64.b64encode(blob).decode("ascii")
    parts = []
    for i in range(0, len(text), PART_CHARS):
        name = f"front_ui.part{len(parts) + 1:02d}.b64.txt"
        chunk = text[i:i + PART_CHARS]
        (PACK / name).write_text(chunk, encoding="ascii", newline="")
        parts.append({"name": name, "chars": len(chunk),
                      "sha256": hashlib.sha256(chunk.encode()).hexdigest()})
    leftovers = [p.name for p in PACK.glob("front_ui.part*.b64.txt")
                 if p.name not in {x["name"] for x in parts}]
    info = {"archive": "front_ui.tar.gz", "archive_bytes": len(blob),
            "archive_sha256": hashlib.sha256(blob).hexdigest(),
            "file_count": man["file_count"], "tree_sha256": man["tree_sha256"],
            "source_commit": commit, "parts": parts}
    (PACK / "pack_info.json").write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8")
    print(f"manifest: {man['file_count']} files, {man['total_bytes']:,} bytes, tree {man['tree_sha256'][:16]}")
    print(f"archive:  {len(blob):,} bytes, sha256 {info['archive_sha256'][:16]}")
    print(f"parts:    {len(parts)} text files of up to {PART_CHARS:,} characters")
    if leftovers:
        print("PART FILES FROM AN OLDER BUILD, delete them by hand before uploading: "
              + ", ".join(sorted(leftovers)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
