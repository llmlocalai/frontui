#!/usr/bin/env python3
"""Fingerprint every text file version in the history of one or more Git repositories.

    python tools/build_history.py <repo or folder> [...]    (run from the advana-fm-front-ui folder)

A Git repository contributes every committed version. A plain folder (an old
snapshot kept on disk) contributes the files it holds.

Writes merge/history_fingerprints.json: for every version of every file ever committed,
a short hash of its content (for text, with spacing, line endings and notebook
marker lines removed), and the path and date it first appeared.

Why. A legacy copy in another workspace was built from some earlier state of this
code. With this file, the merge tool there can tell two cases apart without seeing
the history itself:
  the legacy file matches an earlier version   it was never changed there, replace it freely
  the legacy file matches no version           somebody changed it there, look before replacing

Read-only on the repositories. Standard library and the git command only.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
from kit_runtime import norm_hash, sha  # noqa: E402

TEXT = {".py", ".html", ".css", ".js", ".json", ".yaml", ".yml", ".sql", ".md", ".txt", ".toml",
        ".cfg", ".ini", ".sh", ".ps1", ".svg", ".csv"}
MAX_BYTES = 12_000_000
BINARY = {".png", ".jpg", ".jpeg", ".ico", ".woff2", ".woff", ".gif", ".pdf"}


def key(data: bytes) -> str:
    """Text: the normalized hash. Binary: b: and the start of the plain sha256."""
    return norm_hash(data) or "b:" + sha(data)[:16]


def blobs(repo: str) -> dict:
    """blob sha -> (path, date of the first commit that holds it)."""
    out = subprocess.run(
        ["git", "-C", repo, "log", "--all", "--reverse", "--raw", "--no-abbrev", "--root", "-m",
         "--format=C%x09%ad", "--date=short"], capture_output=True, text=True, check=True).stdout
    first, date = {}, "?"
    for line in out.splitlines():
        if line.startswith("C\t"):
            date = line.split("\t")[1]
        elif line.startswith(":"):
            meta, _, paths = line.partition("\t")
            new = meta.split()[3]
            path = paths.split("\t")[-1]
            if set(new) != {"0"} and pathlib.PurePosixPath(path).suffix.lower() in TEXT | BINARY:
                first.setdefault(new, (path, date))
    return first


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    table, seen, skipped = {}, 0, 0
    for repo in argv[1:]:
        if not (pathlib.Path(repo) / ".git").exists():       # a plain snapshot folder
            n = 0
            for f in sorted(pathlib.Path(repo).rglob("*")):
                if (f.is_file() and f.suffix.lower() in TEXT | BINARY and f.stat().st_size <= MAX_BYTES
                        and not {".git", "__pycache__", "node_modules"} & set(f.parts)):
                    nh = key(f.read_bytes())
                    seen += 1
                    n += 1
                    if nh:
                        table.setdefault(nh, [f.relative_to(repo).as_posix(),
                                              "snapshot " + pathlib.Path(repo).name])
            print(f"{repo}: {n} files (snapshot folder)")
            continue
        first = blobs(repo)
        proc = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE)
        for blob, (path, date) in first.items():
            proc.stdin.write((blob + "\n").encode())
            proc.stdin.flush()
            head = proc.stdout.readline().split()
            if len(head) < 3:
                continue
            size = int(head[2])
            data = proc.stdout.read(size)
            proc.stdout.read(1)
            seen += 1
            nh = key(data) if size <= MAX_BYTES else None
            if nh is None:
                skipped += 1
                continue
            old = table.get(nh)
            if old is None or old[1].startswith("snapshot") or date < old[1]:
                table[nh] = [path, date]
        proc.stdin.close()
        proc.wait()
        print(f"{repo}: {len(first)} file versions")
    dest = HERE / "merge" / "history_fingerprints.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps({"what": "normalized content hash -> [path, date first committed]",
                                "versions_read": seen, "skipped_large": skipped,
                                "fingerprints": table}, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {dest.relative_to(HERE)}: {len(table)} distinct contents from {seen} versions "
          f"({skipped} skipped as over {MAX_BYTES:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
