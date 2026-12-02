# Prompt 3. Build the document knowledge base: fact table, contextual retrieval, BM25 and vector search

How to use. Run after prompt 2 has chosen where tables live. Open Genie Code in Agent mode. The
inputs come from `prompts/INPUTS.md` (prompt 0). Then paste everything below the line, or type:
`Read <path>/advana-fm-front-ui/prompts/3_rag_corpus_build.genie.md and carry it out.`
This is a multi-day build. It is written to be run stage by stage, with a report at each stop.

---

## Role and goal

You are working in the Advana FM Databricks workspace (AWS GovCloud, IL5). Build a knowledge base
over 25 or more years of PDF documents in three families:

- **J-books.** DoD budget justification books: the summary exhibits (P-1, R-1, O-1, M-1, C-1) and
  the justification exhibits (P-40, P-5, P-5a, P-10, P-21, P-27, P-35, R-2, R-2A, R-3, R-4 and others).
- **Acquisition reports.** Selected Acquisition Reports and their successor, the MSAR. The owner
  calls this family MDAR; a file or folder with that name belongs here. Classify every file from
  its own cover page and headers, not from a folder name.
- **CRS reports.** Congressional Research Service reports, in all their dated versions.

The users are financial managers and auditors. A useful answer to them is a number with its
table, its page, its unit of measure and its fiscal year, or a passage with its page. An answer
that is close, or that cannot be traced to a cell, is a wrong answer. Build for that.

The design combines four things: a lossless table and cell store, a fact table derived from it,
contextual retrieval (each chunk indexed together with a short description of where it sits in its
document), and hybrid search (BM25 plus embeddings, fused, then reranked). Anthropic reports that
contextual embeddings with contextual BM25 cut failed top-20 retrievals by 49 percent, and by 67
percent with reranking, on its test sets. Those are its numbers on its data. You will measure the
effect on this corpus in Stage 8, and keep only the components that earn their place.

Read first: `AGENTS.md`, then the probe results from prompt 2 (packages RT-03, endpoints MS-01 to
MS-05, vector search VS-01, storage ST-01 to ST-03). Then read the existing small implementation
this build must stay compatible with: `app/_ops/ops/ingest/index.py` (tokenizer, BM25 constants,
rank fusion), `app/_ops/ops/ingest/search.py` (the shape of a search hit), `app/api/agent.py`
lines 1 to 110 (the answer rules) and `app/data/kb/` (2,796 chunks from 34 PDFs).

## Inputs

If `prompts/INPUTS.md` exists and its status line says CONFIRMED, take these values from its
"Prompt 3" block and do not ask for them again. An empty value there means not found: treat it as blank.

```
CORPUS_ROOT   = <where the PDFs are: a volume path, an S3 path or a DBFS path. Blank = find it, then ask>
TARGET        = <catalog.schema or hive_metastore.database chosen in prompt 2>
PREFIX        = kb_
CHAT_ENDPOINT = <a chat serving endpoint that passed MS-02. Blank = no model stages>
EMBED_ENDPOINT= <an embedding endpoint that passed MS-04. Blank = no vector index>
PILOT_SCOPE   = Ford-class aircraft carrier (CVN 78, 79, 80, 81) in every family and every year
```

## Five rules that decide the design

1. **Retrieval locates. SQL reads.** Search finds the page and the table. Every number in an answer
   is then read from the cell store or the fact table by a query, with its unit. No number is ever
   taken from chunk text, from a model's reading of a page, or from a model's memory. Table chunks
   are indexed with their digits masked so this cannot happen by accident.
2. **The coordinate is captured at extraction, and never rebuilt later.** Document, PDF page number,
   printed page label, table, row, column, the header chain above the cell, the label chain beside
   it, the unit banner, the footnote marks. If it is not captured when the page is parsed, it is lost.
3. **A unit is resolved from what is printed, or it is UNKNOWN.** Never infer thousands or millions
   from the size of a number. Record where the unit came from. An UNKNOWN unit is shown as unknown
   and is never converted.
4. **Two fiscal years on every budget figure.** The year the document belongs to (the budget
   submission or report year) and the year the value is for (the column). The same fiscal year has a
   different value in each later book. Both years are part of the key. Disagreeing values are all
   kept and all shown. Never average them and never pick one silently.
5. **Deterministic first, model second.** Anything a parser can read from the page (exhibit code,
   line item, program element, fiscal year, unit banner) is parsed by code. A model writes context
   only for prose, and what it writes is checked. A model never produces a value.

## Stage 0. Measure before building

1. PDF libraries present (RT-03): PyMuPDF (`fitz`), `pdfplumber`, `pypdf`, `pdfminer`. Pick the best
   one that is present or installable from the internal index. Record the choice and version.
2. OCR: is any engine usable inside the boundary (`pytesseract` with its binary, a document parsing
   function such as `ai_parse_document`, a serving endpoint that reads images)? Test on one scanned
   page. If none, scanned pages are registered and flagged, and the gap is reported by year.
3. Models: `CHAT_ENDPOINT` and `EMBED_ENDPOINT` each answer one request. Record the embedding
   dimension and the input limit. Check whether `ai_query` exists (MS-05) for batch calls.
4. Vector search: is a standard endpoint available (VS-01) and may you create an index? Full-text
   search in Vector Search was not offered in this region when last checked. Assume it is absent.
   BM25 is built here in Delta tables.
5. Corpus inventory, read-only: count files and bytes by family and year under `CORPUS_ROOT`.
   Sample 30 files across the oldest, middle and newest years: page count, whether a text layer
   exists, page size and rotation.

**STOP 0.** Report the inventory, the tool choices, what is missing, and an estimate of pages,
chunks, model calls and tokens for the pilot and for the full corpus. Wait for "go".

## Stage 1. Document registry: `kb_document`

One row per file. Key `doc_id` = sha256 of the bytes. Columns: path, filename, bytes, page_count,
family (JBOOK, SAR, MSAR, CRS, OTHER), title, issuing component, budget_year or report date,
appropriation and volume (J-books), report number and version date (CRS), program name and number
(acquisition reports), has_text_layer, any distribution marking printed on the cover, ingest status.
The same bytes twice is one document with two paths. A CRS report number with several dates is
several documents linked by the number; mark the latest. Fields are parsed from the cover and the
first pages by rules. A field that cannot be parsed is null and listed for review. Do not guess from
the filename alone.

## Stage 2. Pages: `kb_page`

One row per PDF page: doc_id, page_no (from 1), printed_page_label (what the page itself prints,
such as `Volume 1 - 45` or `Page 3 of 12`), text with layout preserved, extraction_method
(text_layer or ocr), ocr_confidence, rotation, and the header fields parsed from the page:
exhibit code, appropriation and budget activity, line item number and title, program element,
project number, the unit banner as printed (for example `$ in Millions`, `Dollars in Thousands`,
`TY $M`, `BY 2012 $M`), footnotes and legend lines, any marking in the page banner.

J-book pages repeat a header block on every page of an exhibit. Parse it on every page. It is the
most reliable metadata in the corpus, and it is what links a page to its line item.

## Stage 3. Tables and cells: `kb_table`, `kb_cell`, `kb_figure`

`kb_table`: table_id, doc_id, page_no, ordinal on the page, caption or title, exhibit code,
unit banner, bounding box, row and column counts, extraction method, and a link to the previous and
next table when one table continues across pages.

`kb_cell`: table_id, row_idx, col_idx, raw_text exactly as printed, the column header chain (every
header level above the cell, top to bottom), the row label chain (every label to its left, including
indentation parents), value_num as DECIMAL(38,6) when the cell is numeric, footnote marks, bounding box.

`kb_figure`: figure_id, doc_id, page_no, caption, number as printed (`Figure 3`), bounding box. This
is what lets an answer point at a chart.

Parsing rules that matter here:

- Parentheses and a leading minus are negative. A dash, a blank and `N/A` are different things:
  keep the raw text and leave value_num null unless the cell is a number.
- A superscript footnote digit printed against a number must not become part of the number.
  Where the library exposes font size, use it. Otherwise test each numeric column for a consistent
  decimal pattern and flag the cells that break it.
- Merged and multi-line headers are common. Build the header chain from position. Check it on
  samples by eye before trusting it.
- A table that continues on the next page repeats its header. Link the parts. Do not merge rows
  across pages unless the page text says continued.
- Money is DECIMAL. No float at any step.
- A page whose table cannot be parsed with confidence goes to `kb_quarantine` with the reason.
  It still has its page text and its chunks. It contributes no cells and no facts.

## Stage 4. The fact table: `kb_fact`

One row per numeric cell that has resolved coordinates. Derived from Stages 1 to 3 by rules.

| Group | Columns |
|---|---|
| Where | fact_id, doc_id, page_no, printed_page_label, table_id, row_idx, col_idx |
| Document | family, budget_year or report_date, component |
| Budget line | appropriation code and title, budget activity, line item number and title, program element, project number, exhibit code |
| Program | program_key, resolved through `kb_program_alias` (for example CVN 79, CVN-79, John F. Kennedy, Carrier Replacement Program) |
| Measure | measure_raw (the row label chain as printed), measure_std (from a controlled list, or null) |
| Period | period_raw (the column header chain as printed), period_fy, period_kind (prior_years, fiscal_year, to_complete, total, other), funding_kind (base, oco or supplemental, total, null) |
| Value | value_raw, value_num, unit_kind (USD, quantity, percent, months, other, UNKNOWN), unit_scale (1, 1000, 1000000, 1000000000), unit_text_raw, unit_source (cell, column_header, row_label, table_banner, page_banner, none), dollar_basis (then_year, constant, unknown), base_year, value_usd (only when the unit is USD with a known scale) |
| Trust | extraction_method, footnote marks and text, crossfoot_status, verified |

Rules:

- **Unit precedence.** Cell, then column header, then row label, then table banner, then page banner.
  One exhibit can mix scales, for example unit cost in thousands beside totals in millions. Resolve
  per cell. Record `unit_source`. If nothing is printed, `unit_kind` is UNKNOWN.
- **Then-year and constant dollars.** Acquisition reports print both. Read the basis and the base
  year from the header. Never mix the two in one result without labeling each.
- **Period.** Column sets changed over 25 years: single and two-year budgets, base and war funding
  splits under several names, different out-year spans. Parse what the header says. Do not
  hard-code a column layout by year.
- **Verification by arithmetic.** Where a table prints components and a total, add the components.
  A match within rounding marks those facts `crossfoot_status = pass`. Where the same figure is
  printed twice in a document (summary and detail), compare them. `verified` is true only when a
  check passed. OCR facts are never verified without a passing check.
- **The spine.** P-1 and R-1 list every line item of a year with its number and title. Load them
  first into `kb_line_item` (budget_year, appropriation, budget activity, line number, line item or
  program element, title). Link every justification exhibit to its line through the page header.
  A page that links to no line is listed.
- Do not try to give every row a `measure_std`. Start with the controlled list for the exhibits
  that carry the most questions: P-1, R-1, P-40, P-5 and its ship variant, R-2, and the cost,
  funding and unit cost sections of the acquisition reports. Leave the rest null. `measure_raw`
  always holds what was printed.

## Stage 5. Chunks and contextual text: `kb_chunk`

Three kinds of chunk, each with doc_id, page range, section path, exhibit, program_key, budget_year,
and the ids of the tables and figures it covers:

- **Prose.** Split on headings and paragraphs, about 1,400 characters with about 220 overlap, as
  the existing code does.
- **Table.** One chunk per table: title, unit banner, column headers, row labels, footnotes. Digits
  in the body are masked. The chunk exists so search can find the table. The cells are read by SQL.
- **Figure.** Caption and the paragraph that refers to it.

Each chunk gets `context_text`, placed in front of the chunk text for both indexes. This is the
contextual part.

- **Table and exhibit chunks: built by code.** One line from parsed fields, for example
  `FY 2015 President's Budget, Navy, Shipbuilding and Conversion, BA 01, line 2001 Carrier
  Replacement Program, Exhibit P-5c, page 3 of 6, dollars in millions`. No model is involved.
- **Prose chunks: written by the model, then checked.** Send `CHAT_ENDPOINT` the document card
  (family, title, date, program, the section path) and the surrounding section, then the chunk.
  Ask for 50 to 100 tokens that say which report and year this is, which program and section, and
  what the chunk is about, with no numbers. A whole J-book volume does not fit in a request. Use
  the document card plus the section, never the whole file. Reject a context that contains a number,
  a name or a year that is not in the card or the section, and fall back to a context built by code.
- Cache by sha256 of (chunk text, card, prompt version, endpoint). A rerun makes no repeat call.
- With no `CHAT_ENDPOINT`, every context is built by code. The build still works.

## Stage 6. Indexes

**BM25 in Delta.** Tables: `kb_bm25_posting (term, chunk_id, tf)` clustered by term,
`kb_bm25_term (term, df)`, `kb_bm25_doc (chunk_id, dl)`, `kb_bm25_stats (n_docs, avg_dl, tokenizer_version)`.
Index `context_text` plus the chunk text. Use the tokenizer and constants of
`app/_ops/ops/ingest/index.py` (identifiers such as `N00024-09-C-2116`, `0604567N` and `P-5c` stay
one token; k1 1.5, b 0.75), and add normalization for the forms this corpus varies: `FY 2015`,
`FY15`, `FY2015`; `CVN 79`, `CVN-79`, `CVN79`. Put the tokenizer in one module that both the index
build and the query import, with a version. A query is one SQL statement over the postings for its
terms, with filters on family, year and program applied before ranking.

Parity test, required: load the 2,796 shipped chunks (`app/data/kb/chunks.json`) as a small corpus
and run the 20 queries in `backend/bm25_parity_reference.json` through this SQL BM25, with the
added normalization turned off. That file holds the top 10 chunk ids and scores the shipped Python
`Lexical` class returns for each query, with the formula it uses. Your results must match: the same
chunk ids, scores equal to six decimals, order free only among equal scores. This proves the SQL is
BM25 and not something near it. The shipped index was built from each chunk's `text`, `heading` and
`legends` joined by single spaces, in that order. Index the same string for this test.

**Vectors.** Embed `context_text` plus the chunk text with `EMBED_ENDPOINT`. If a vector search
endpoint is available, create an index over `kb_chunk`. If not, store the vectors in Delta and
score by cosine over the candidates that survive the metadata filters and the BM25 top 300. With no
embedding endpoint, run BM25 only and report it.

**Fusion and rerank.** Reciprocal rank fusion, constant 60, as in the existing `fuse()`. Take the
top 150 from each side, fuse, keep 20. If a reranking model is available in the boundary, rerank
those to the final 5 to 8. Whether the reranker stays is decided by Stage 8.

## Stage 7. The query path

Deliver one Python module and matching SQL views with three functions:

- `find_facts(program, measure, period_fy, budget_year, family, exhibit)` returns fact rows with
  every coordinate and unit. For a number, this is the answer path.
- `search(query, k, filters)` returns hits in the same shape as the existing `KnowledgeBase.search`
  (chunk_id, score, citation, filename, page, heading, exhibits, text) plus table_ids and figure_ids.
- `get_cells(table_id)` returns the full table with header chains and resolved units.

Route each question. A question that asks for an amount, a quantity, a date or a comparison of
figures goes to `find_facts` first; search is used only to find the right line item or table when
the question's words do not resolve. A question that asks why, what or how goes to `search`. A mixed
question uses both.

Answer rules, the same as the existing agent's: every figure is cited as file, page, table, row
and column, with its unit as printed and its two fiscal years. When several documents state the
figure differently, list each. After the answer is written, check by code that every numeral in it
appears in the fact rows that were supplied. If one does not, do not return the answer.

Also provide views named `aircarrier_pdf_tables` and `aircarrier_pdf_cells` with the columns the
front UI already reads (`app/api/agent.py` near line 279, `app/api/explore.py` near line 246), so the
existing exhibit lookup and detail table work on the larger corpus with no UI change.

## Stage 8. Evaluation and gates

Build the test set before tuning anything:

- At least 150 lookup questions generated from verified facts, spread over all decades, families
  and exhibit types, each with its gold document, page, table, value and unit.
- At least 30 questions written by the owner. Ask him for them.
- At least 30 questions with no answer in the corpus. The right result is a refusal.
- The regression anchor, two parts. (1) Figures already in `app/data` that name their source
  document and table: `cap_history.json` (CRS RS20643 footnotes), `estimate_history.json` (CRS
  RS20643 Table 2), `funding_streams.json` (PB2027 Exhibit P-5c deduction block). The pilot must
  find every one of those values in the named document and report its page and cell.
  (2) `app/data/extracts/exhibits.json` lists 753 tables the earlier reader found, each with its
  file, page and row and column counts. The pilot must find a table at every one of those
  locations, or explain each miss.

Measure, and report as one table, for each configuration: BM25 only; vectors only; hybrid; hybrid
with contextual text; hybrid with contextual text and rerank.

| Metric | Gate |
|---|---|
| Gold page in the top 20 | at least 0.90 |
| Gold table in the top 5, for lookup questions | at least 0.90 |
| Value exactly right, on verified facts | at least 0.98 |
| Unit and scale right, on every answered question | 1.00 |
| Refusal on the no-answer set | at least 0.95 |
| Regression anchor: figures found, and tables found at the 753 locations | all, or each miss explained |

A component that does not improve the table on this corpus is removed. A gate that fails is
reported with the failing questions. Do not adjust a gate or drop a question to pass.

Also report coverage: by family and year, pages total, pages with text, pages by OCR, pages in
quarantine, tables parsed, facts, facts verified. The owner needs to see where the corpus is thin.

## How to run it

- Every stage is a notebook and a job. A stage reads the previous stage's table, writes its own,
  and records status per document. A rerun skips what is done. Nothing in a chat session runs for
  more than ten minutes; anything longer is a job you start and then report on.
- Failures go to `kb_quarantine` with document, stage, error and time. One bad file never stops a run.
- **Pilot first.** Run all stages on `PILOT_SCOPE` only. The existing app already covers 34 of
  these PDFs, 7,804 pages, with known figures. Pass every gate on the pilot.
- **STOP 1** after the pilot: the gate table, the coverage table, the ablation table, 50 sampled
  facts with their page coordinates for the owner to check by eye, and the cost estimate for the
  full corpus. Wait for "go".
- Then scale by family and by year, newest years first, with the gate and coverage tables rerun
  at each step.

## Do not

- Do not call any model or service outside this workspace. Do not download a model or a package
  from a public address.
- Do not let a model read a number off a page into the fact table, or transcribe a table.
- Do not drop pages, files or questions that are hard. Flag them and count them.
- Do not change anything under `app/`. The front UI consumes this through the two views and the
  search function.

## Final report

The gate, coverage and ablation tables. Every table created, with row counts and location. The
tool and endpoint choices with versions. What is in quarantine and why. What the owner must
decide or supply: the 30 questions, OCR, endpoints, the next scope to scale to.
