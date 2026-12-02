#!/usr/bin/env python3
"""Rebuild everything that is generated, in the order the pieces depend on each other.

    python tools/build_all.py [--unit-kb 450] [--packed]     (run from the advana-fm-front-ui folder)

1. MANIFEST.json            from app/
2. paste-kit/               from app/ and the support files (needs the manifest)
3. upload-pack/             from app/, the support files and the paste kit's index

Run it after any change to app/, to a prompt, or to any other file that travels.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_pack  # noqa: E402
import build_paste_kit  # noqa: E402

if __name__ == "__main__":
    extra = sys.argv[1:]
    sys.argv = sys.argv[:1]
    build_pack.main()                                   # writes the manifest (and a first pack)
    build_paste_kit.main(["build_paste_kit"] + extra)
    sys.exit(build_pack.main())                         # the pack, now with the fresh paste-kit index
