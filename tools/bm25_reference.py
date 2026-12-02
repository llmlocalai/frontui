#!/usr/bin/env python3
"""Write the BM25 parity reference from the index shipped with the app. Standard library only.

    python tools/bm25_reference.py          (run from the advana-fm-front-ui folder)

For 20 fixed queries it records the top 10 chunk ids and scores that the shipped
Python BM25 (app/_ops/ops/ingest/index.py, class Lexical) returns over the
shipped 2,796-chunk index (app/data/kb). A BM25 built elsewhere, for example in
SQL over Delta tables, is correct when it returns the same chunk ids with the
same scores for these queries over the same chunks. Order among equal scores
may differ.
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "app" / "_ops"))
from ops.ingest.index import B, K1, Lexical, tokenize  # noqa: E402

QUERIES = [
    "advance procurement", "cost cap", "N00024-15-C-2114", "N00024-09-C-2116",
    "subsequent full funding", "P-5c ship cost analysis", "CVN-79 delivery date",
    "Carrier Replacement Program", "SECNAV cost limitation baseline", "outfitting and post delivery",
    "government furnished equipment", "EMALS", "Advanced Arresting Gear", "total obligation authority",
    "program acquisition unit cost", "then-year dollars", "Huntington Ingalls Newport News",
    "RS20643", "estimate at completion", "shipbuilding and conversion navy",
]


def main() -> int:
    kb = HERE / "app" / "data" / "kb"
    lex = Lexical.from_dict(json.loads((kb / "lexical.json").read_text(encoding="utf-8")))
    out = {"what": "BM25 parity reference", "index": "app/data/kb/lexical.json",
           "chunks": len(lex.docs), "avg_len": lex.avg, "k1": K1, "b": B,
           "idf": "ln(1 + (N - df + 0.5) / (df + 0.5))",
           "score": "sum over query terms of idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avg_len))",
           "indexed_text": "for each chunk: text + ' ' + heading + ' ' + ' '.join(legends)  "
                           "(verified: this reproduces every length and term count in lexical.json)",
           "tokenizer": "regex [A-Za-z0-9][A-Za-z0-9\\-/\\.]* , lower-cased, tokens of length 1 dropped, "
                        "query terms de-duplicated",
           "queries": []}
    for qy in QUERIES:
        top = lex.search(qy, k=10)
        out["queries"].append({"query": qy, "terms": sorted(set(tokenize(qy))),
                               "top10": [{"chunk_id": c, "score": round(s, 6)} for c, s in top]})
    dest = HERE / "backend" / "bm25_parity_reference.json"
    dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    empty = [q["query"] for q in out["queries"] if not q["top10"]]
    print(f"wrote {dest.name}: {len(QUERIES)} queries over {len(lex.docs)} chunks"
          + (f"; no hits for: {empty}" if empty else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
