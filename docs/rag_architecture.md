# Two-stage hybrid retrieval

> **Scope:** How a query becomes the chunks `gpt-4o-mini` is allowed to see.
> **Status:** Implemented in the loader, in MCP `ask_knowledge_base` / `search_knowledge_base` (via `knowledge.search_authorized`), and in the operator script `backend/scripts/test_search.py`. Authorized questions go through MCP (`backend/scripts/ask.py`); the operator script does not apply RBAC.

## 1. Why a single dense stage was not enough

The first index stored one cosine vector per chunk (`text-embedding-3-small`, 1536 dimensions) and returned the nearest neighbours. That works when the question and the answer share a topic. It fails when the question is an exact name.

"Top Raices" is a proper name. In a chunk of about 512 tokens the name is a few tokens among many, so the embedding of the chunk is dominated by the surrounding minutes (a concert, a budget, a venue). Cosine similarity then prefers a semantically nearby paragraph that never contains the name. BM25 would have required the tokens themselves; a dense-only collection has thrown them away.

Three choices made that worse:

- Chunks were long enough to dilute a rare term.
- The filename and the spreadsheet tab were not part of the embedded text, so "which file is this" was invisible to the retriever.
- Nothing re-read the candidates. The first nearest neighbours were the context.

## 2. The pipeline

```
extracted blocks
    │  ~256 tokens, 24 of overlap; one spreadsheet row per chunk
    ▼
[Document: filename] [Pestanya: sheet] chunk text
    │
    ├── dense   text-embedding-3-small
    └── sparse  local BM25 term frequencies (token hashes, not the text)
            │
            ▼
     Qdrant reciprocal rank fusion   →  top 50
            │
            ▼
     local cross-encoder (FlashRank) →  top 10
            │
            ▼
     gpt-4o-mini, fail-closed, cited by filename
```

**Chunking.** Text stays a run of whole blocks, now capped at 256 tokens with 24 tokens of overlap (about 200 words). A spreadsheet block is split on lines and is not overlapped with the next row, so one table row remains one citation. The first line of each sheet is a summary (`Summary: Sheet containing columns (…). Total rows: N.`) and becomes its own chunk, so a query can match the tab even when no single row contains every column name. A blank row or a new header starts a new table. Defaults live in `Settings.chunk_max_tokens` and `chunk_overlap_tokens`.

**Metadata prefix.** When the loader passes the filename, every chunk is rewritten as `[Document: <filename>] [Pestanya: <sheet>] <content>`. The sheet marker already written by the Excel extractor is stripped once, so it is not doubled. Both the dense embedder and the sparse encoder see this string, so a query can match the file or the tab by words. Chunks built without a filename (unit tests, older callers) are unchanged.

**Hybrid search.** The collection has two named vectors: `dense` (cosine) and `bm25` (sparse). The sparse side hashes each token with CRC-32 and stores BM25 term-frequency saturation (`k1 = 1.2`). No token is dropped as a stopword, so "Top" and "Raices" survive. Qdrant 1.15 multiplies those weights by corpus IDF (`Modifier.IDF`); an older server still scores the overlap as a sparse dot product. The query runs both prefetches and fuses them with reciprocal rank fusion. The first stage keeps 50 candidates (`RETRIEVAL_CANDIDATES`) so a smaller workbook is not crowded out before reranking.

**Reranking.** FlashRank (`ms-marco-MiniLM-L-12-v2`) scores those 50 passages on CPU and keeps 10 (`RETRIEVAL_TOP_K`) for `gpt-4o-mini`, enough for a list-style answer. The model is an ONNX file downloaded on first use and then kept in the process. It is not an API.

**What Qdrant still does not store.** The payload is `chunk_id`, `document_id`, `chunk_index`, `tag`, and `source_type`. The sparse vector is token hashes and weights, not the minutes. The readable text stays in PostgreSQL `document_chunks`, which the script joins after the search.

## 3. Cost and latency

| Step | Where it runs | Extra cloud cost | What it adds |
| :--- | :--- | :--- | :--- |
| Dense query embedding | OpenAI `text-embedding-3-small` | One short embedding, same as before | The semantic half of the query |
| Sparse query vector | This process | None | A hash of the query tokens |
| Fusion of 50 | Qdrant | None beyond the existing server | Lexical hits that cosine would drop |
| Rerank 50 → 10 | FlashRank, CPU | None | A second reading of the candidates |
| Generation | `gpt-4o-mini` | The same five-chunk prompt | The answer |

The reranker adds a small local delay (model load on the first call, then a forward pass over 50 short passages). It does not add a second paid model, and the generator still sees ten chunks, not fifty, so the completion does not grow with the candidate pool. Ingestion does grow: every chunk is embedded and also encoded sparsely, and a collection created as a single unnamed dense vector cannot gain the sparse channel in place.

## 4. Reloading an existing index

A collection created before this change is dense-only. `ensure_collection` refuses to search or extend it, because mixing the two schemas would look like a successful load and still miss exact names. After pulling the Qdrant 1.15 image:

1. Drop `telecogresca_chunks` (or the Qdrant volume).
2. Reload with `python backend/scripts/load_ingested_data.py --force`.

`--force` is required even when the file bytes have not changed. The loader treats a document as current from its hash, embedding model, and chunk count, not from the chunk size or the vector schema. The new chunks are shorter and prefixed, so the previous points are the wrong units.

Search them with:

```bash
python backend/scripts/test_search.py --top-k 5 "Top Raices"
```

The script prints the fused candidates, the five reranked chunks, and the model answer. It talks to Qdrant and PostgreSQL directly and does not apply MCP tag filters.
