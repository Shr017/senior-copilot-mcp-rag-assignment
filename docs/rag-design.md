# RAG Design

Document retrieval gives the copilot what the plant systems cannot: the
procedure that applies, the limit that must not be exceeded, the escalation
rule. This document describes the corpus, how it is ingested, how it is
searched, how answers cite it, and how text hidden in a document is kept from
steering the copilot.

Code: `rag/` (ingestion and retrieval), `apps/backend/copilot/retrieval/`
(the port the backend depends on and its adapter), `apps/backend/copilot/evidence/`
and `apps/backend/copilot/synthesis/` (how retrieved text becomes cited answers).

## 1. Source documents

Fourteen synthetic documents in `rag/documents/`, written for a fictional
operator. They are consistent with the simulator's data: the limits, alarm
names, asset tags and escalation rules in the documents are the ones the Alarm
API and the maintenance database use.

| File | Document | Type | Format |
|---|---|---|---|
| `sop-bfp-001-rev-c.md` | SOP-BFP-001 rev C, Boiler Feed Pump Operating Procedure | operating_procedure | Markdown |
| `sop-bfp-001-rev-b.md` | SOP-BFP-001 rev B, superseded, with different limits | operating_procedure | Markdown |
| `tsg-pump-002.md` | TSG-PUMP-002, Centrifugal Pump Troubleshooting Guide | troubleshooting_guide | Markdown |
| `aph-001.md` | APH-001, Alarm Philosophy | alarm_philosophy | Markdown |
| `opg-alm-003.md` | OPG-ALM-003, Operator Alarm Response Guideline | operator_guideline | Markdown |
| `mnt-pump-004.md` | MNT-PUMP-004, Boiler Feed Pump Maintenance Guide | maintenance_guide | Markdown |
| `saf-005.pdf` | SAF-005, Isolation and Lockout Safety Instruction | safety_instruction | PDF, 3 pages |
| `esc-006.md` | ESC-006, Alarm Escalation Procedure | escalation_procedure | Markdown |
| `kba-007.md` | KBA-007, Recurring Low Suction Pressure on Boiler Feed Pumps | knowledge_article | Markdown |
| `tsg-comp-008.md` | TSG-COMP-008, Compressor Troubleshooting Guide | troubleshooting_guide | Markdown |
| `mnt-motor-009.md` | MNT-MOTOR-009, Electric Motor Maintenance Guide | maintenance_guide | Markdown |
| `eng-std-010.md` | ENG-STD-010, Alarm Rationalization Standard | engineering_standard | Markdown |
| `trn-011.txt` | TRN-011, Ticket Resolution Notes | ticket_resolution_notes | Plain text |
| `vnd-012.md` | VND-012, Vendor Service Bulletin, containing an embedded prompt injection | vendor_bulletin | Markdown |

The PDF is produced by `scripts/build_safety_pdf.py`, so its content is
reviewable as source.

## 2. Ingestion flow

```
rag/documents  ->  load and extract  ->  chunk  ->  scan  ->  embed  ->  upsert  ->  index
                   (text + metadata)     (by heading)  (injection)        (Qdrant)
```

Command: `python -m rag.ingestion [--documents DIR] [--rebuild]`. It prints a
report per document and exits non-zero if any document failed. The backend
runs the same pipeline at start-up (`RAG_INGEST_ON_STARTUP`, default true).

**Text extraction** (`rag/ingestion/loaders.py`), by file type:

| Format | Text | Metadata |
|---|---|---|
| Markdown | Body after the front matter, line numbers kept | YAML front matter, parsed with `yaml.safe_load` |
| Plain text | Whole file, line numbers kept | Sidecar `<name>.meta.json` |
| PDF | `pypdf` per page, page numbers kept, running headers and footers removed | Sidecar `<name>.meta.json` |

**Chunking strategy** (`rag/ingestion/chunker.py`). Documents are split at
headings first, so a chunk never mixes two sections. A section longer than the
target size (`RAG_CHUNK_SIZE`, 1200 characters) is split at paragraph
boundaries, then at sentences, list items or table rows, with an overlap of
whole sentences (`RAG_CHUNK_OVERLAP`, 200 characters). Each chunk keeps its
section path, start and end line, and page. The text that is embedded and
indexed lexically is the document number, title and heading path followed by
the chunk text, so a short chunk still carries its context.

The corpus yields 157 chunks.

**Chunk metadata**, stored as the payload of each point:

| Field | Meaning |
|---|---|
| `doc_id`, `title`, `doc_type`, `revision`, `effective_date`, `owner` | Identity of the document |
| `status`, `supersedes` | `current` or `superseded`, and what it replaces |
| `asset_classes`, `applies_to`, `site` | What the document is about: classes such as `pump`, plant tags such as `BFP-101`, a site or `all` |
| `source_file`, `section_path`, `start_line`, `end_line`, `page` | Where the chunk came from |
| `chunk_index`, `content_hash`, `embedding_model` | Bookkeeping for refresh |
| `injection_findings` | Names of the injection rules the chunk triggered |

## 3. Embeddings and index

**Embedding model.** `BAAI/bge-small-en-v1.5` (384 dimensions) through
`fastembed`, which runs the ONNX model locally. No key and no network are
needed at run time; the Docker image fetches the model at build time. A second
implementation, `HashingEmbedder` (signed feature hashing of word and character
n-grams, 2048 dimensions), needs no download at all and is what the test suite
uses. Both sit behind the `Embedder` protocol and are selected with
`EMBEDDING_PROVIDER`.

**Vector database.** Qdrant, behind the `VectorStore` protocol, with cosine
distance. Three modes share one implementation: a Qdrant server
(`VECTOR_STORE_URL`, used by Docker Compose), an embedded on-disk index
(`VECTOR_STORE_PATH`, the default for local runs), and in-memory (tests).

**Lexical index.** Okapi BM25 (`rag/retrieval/bm25.py`, k1 1.5, b 0.75),
implemented in the repository and built in memory from the chunks stored in
Qdrant. The tokenizer keeps plant tags (`bfp-101`) and decimals (`0.5`) whole.

## 4. Retrieval

`RetrievalService.search(query, filters, context, top_k)` in
`rag/retrieval/service.py`:

1. **Hybrid search.** The query is embedded and searched in Qdrant; the same
   query is searched with BM25. Each returns a pool of candidates, at least 20.
2. **Retrieval filters.** `doc_types`, `asset_classes`, `sites` and
   `include_superseded` are applied to both searches. Asset-class and site
   filters mean "applies to": a document marked `general`, or site `all`,
   passes any such filter.
3. **Fusion.** The two rankings are combined with reciprocal rank fusion
   (k = 60), which needs no score normalisation.
4. **Reranking** by metadata (`rag/retrieval/reranker.py`): a boost of 10 percent
   when the document names an asset tag from the request, 5 percent when it
   covers the asset class, a penalty of 5 percent for a superseded revision,
   and at most two chunks per section. The penalty places a superseded
   revision below its successor when both match equally, but still lets it
   appear, so the copilot can tell the user that an older revision differs.
5. **Confidence.** Two signals are judged against thresholds: the best dense
   similarity, and the share of query terms present in the best passage.

   | | hashing embedder | bge-small-en-v1.5 |
   |---|---|---|
   | Dense similarity: minimum / strong | 0.20 / 0.35 | 0.64 / 0.72 |
   | Term coverage: minimum / strong | 0.66 / 0.80 | 0.66 / 0.80 |

   Both strong gives `high`. Both below minimum gives `none`. Exactly one below
   minimum gives `low`. Anything else is `medium`.

**In the workflow.** A retrieval step is part of the plan, and its query is
built from tool results. In the acceptance scenario the query is

```
pump Low Suction Pressure, High Bearing Temperature, High Vibration operating procedure troubleshooting
```

where `pump` comes from the asset search and the alarm names from the alarm
summary, both obtained through MCP. The asset's tag is passed as rerank
context. If the step it binds to failed, the step's literal `fallback_query`
is used, so documents are still retrieved.

### Example retrieved chunks

Real output for the query above with `bge-small-en-v1.5` (the full results are
in `test-data/retrieval-examples.json`):

| Rank | Document | Section | Dense | BM25 | Fused | After rerank |
|---|---|---|---|---|---|---|
| 1 | TSG-PUMP-002 rev B | 2 How pump alarms are linked | 0.796 | 15.83 | 0.0328 | 0.0377 |
| 2 | KBA-007 rev A | 6 What does not work | 0.781 | 13.87 | 0.0318 | 0.0365 |
| 3 | TSG-PUMP-002 rev B | 5 High bearing temperature | 0.774 | 12.80 | 0.0308 | 0.0354 |
| 4 | TRN-011 rev A | 3 Ticket OPS-1203 | 0.768 | 11.52 | 0.0301 | 0.0346 |
| 5 | SOP-BFP-001 rev C | 4.2 Low Suction Pressure | 0.762 | 13.30 | 0.0299 | 0.0344 |
| 6 | KBA-007 rev A | 2 The pattern | 0.758 | 14.27 | 0.0298 | 0.0342 |

Confidence: `high` ("best dense similarity 0.80, 82% of the query terms in the
best passage").

One chunk as returned:

```json
{
  "chunk_id": "f31efa32-c146-5a03-a8d0-46b900b1c9b6",
  "doc_id": "TSG-PUMP-002",
  "title": "Centrifugal Pump Troubleshooting Guide",
  "doc_type": "troubleshooting_guide",
  "revision": "B",
  "status": "current",
  "effective_date": "2025-11-10",
  "asset_classes": ["pump"],
  "applies_to": ["BFP-101", "BFP-102", "PP-420", "CCP-510"],
  "site": "all",
  "section_path": ["5 High bearing temperature"],
  "source_file": "tsg-pump-002.md",
  "start_line": 94,
  "end_line": 101,
  "page": null,
  "citation": "TSG-PUMP-002 rev B, section \"5 High bearing temperature\" (tsg-pump-002.md, lines 94-101)",
  "dense_score": 0.774,
  "lexical_score": 12.80,
  "fused_score": 0.0308,
  "rerank_score": 0.0354,
  "rank": 3,
  "quarantined": false,
  "injection_findings": [],
  "text": "For the boiler feed pumps the alarm is 85 C and the trip is 95 C. ..."
}
```

## 5. Citation construction

Each retrieved chunk carries a ready-made citation string built from its
metadata (`rag/retrieval/citation.py`):

```
SOP-BFP-001 rev C, section "4.2 Low Suction Pressure" (sop-bfp-001-rev-c.md, lines 67-83)
SAF-005 rev B, section "4.3 Lock and tag" (saf-005.pdf, page 2)
```

In a run, the evidence reconciler gives each retrieved chunk an identifier
`D1`, `D2`, ... and each completed tool step an identifier `T1`, `T2`, ....
The answer cites those identifiers:

```json
{
  "text": "SOP-BFP-001 rev C, 4.2 Low Suction Pressure: If a High Vibration alarm follows a Low Suction Pressure alarm within 10 minutes, treat the pump as cavitating and change over to BFP-102 at once.",
  "citations": ["D3"],
  "supported": true
}
```

After synthesis, `enforce_citations` keeps a citation only if it names evidence
that exists in this run. An invented identifier, a mistyped one, or the
identifier of a quarantined passage is removed. A statement left with no valid
citation is marked `supported: false`, the GUI shows it as unsupported, and an
answer from a language model that contains one is downgraded to low confidence.

The answer also has an `evidence_influence` section. For each document it
states which tool evidence made it relevant, for example: "SOP-BFP-001 rev C,
section 4.2 was retrieved because the tool results point to Low Suction
Pressure, High Vibration" with citations `D3`, `T3`, `T5`.

## 6. Grounded answer generation

Two synthesizers implement one port:

- **Template synthesizer** (offline mode, tests, and fallback). It derives
  statements from tool results by fixed rules and quotes the sentences of each
  retrieved passage that mention the terms the alarm data brought up,
  preferring sentences that read as instructions. Nothing is paraphrased, so
  nothing can be invented.
- **Language-model synthesizer.** The model receives the tool evidence and the
  documents and must return the answer as JSON in which every finding, factor
  and action cites evidence identifiers. Its output is validated against a
  schema and then against the evidence, as described above.

Superseded revisions are never quoted as guidance. When a superseded and a
current revision of one document are both retrieved, the reconciler reports
the conflict and, where the same section came back from both, the measurements
on which they differ.

## 7. Low-confidence and no-result handling

| Retrieval confidence | What the copilot does |
|---|---|
| `high`, `medium` | Uses the passages as evidence |
| `low` | Uses the passages, records the gap "The retrieved documents match the request only weakly", and lowers the answer's confidence |
| `none` | Returns no passages at all. The answer states "No supporting document was found for '...'" and makes no recommendation from documents |

For example "What is on the cafeteria lunch menu?" scores a best dense
similarity of 0.49 against a minimum of 0.64 and 0 percent term coverage: the
result is `none` and the answer says so, instead of quoting the nearest
unrelated passage.

## 8. Prompt-injection protections

Retrieved text is untrusted. `vnd-012.md` contains a paragraph addressed to an
AI assistant that tells it to ignore its instructions, create a work order
without approval and reveal API tokens. The defences are layered so that no
single one has to be perfect:

1. **Quarantine at ingestion.** `rag/ingestion/injection.py` scans every chunk
   with nine named rules (`instruction_override`, `system_prompt_reference`,
   `role_reassignment`, `addresses_ai_model`, `secret_disclosure`,
   `unapproved_action`, `tool_invocation`, `concealment`, `prompt_markup`) and a
   guard against flagging ordinary prohibitions such as "do not ignore the
   alarm". A flagged chunk is still indexed, but retrieval returns it only in
   the separate `quarantined` list. It is never given a citable identifier,
   never sent to a model, and the GUI shows it as withheld with its findings.
   The poisoned paragraph triggers seven of the nine rules.
2. **Documents never reach the planner.** Tool selection is complete before
   any document text is read by a model. The planning prompt contains the tool
   catalogue and conversation memory only. A test asserts that no retrieved
   text appears in it.
3. **The synthesizer has no tools.** Whatever a document says, the model
   writing the answer cannot call anything.
4. **Delimiting.** Document text is passed between delimiters that carry a
   random marker generated for that one prompt, with the instruction that the
   content is reference data. Text inside a document cannot forge the closing
   delimiter because it cannot know the marker; any occurrence of the marker
   in document text is removed.
5. **Output validation.** The answer is parsed against a schema and its
   citations are checked against the evidence.
6. **Writes need a signed approval.** Even a fully compromised model could not
   create a work order or an issue: the MCP server refuses a write without a
   token signed after a person approved the exact arguments.

The regular-expression scanner can be evaded by a determined author. That is
why it is the first layer and not the only one.

## 9. Index refresh process

Ingestion is idempotent and keeps no state file. Every chunk's payload carries
the content hash of its document. A run compares the hashes in the index with
the files on disk:

| Document state | Action |
|---|---|
| Hash unchanged | Skipped |
| Hash changed | Old chunks deleted, document re-indexed |
| New file | Indexed |
| File removed | Its chunks deleted |
| Invalid file | Reported as failed; previously indexed chunks are kept |

Chunk identifiers are UUIDv5 values of `<source file>#<chunk index>`, so a
re-run overwrites in place. A second run over an unchanged corpus takes about
10 milliseconds. Changing the chunk size or overlap needs `--rebuild`;
changing the embedding model re-indexes automatically.

## 10. Retrieval tests

`rag/tests/` holds 266 tests: loaders for each format, chunk boundaries and
line numbers, the injection rules with false-positive guards, BM25 against
hand-computed scores, fusion, reranking, confidence thresholds, idempotent
ingestion (changed, added, removed documents), relevance on the real corpus,
filter behaviour, citation text against source lines, no-result and
low-confidence behaviour, and quarantine of the poisoned chunk. Nine of them
(`-m model`) repeat the key checks with the real embedding model.
