# Acme Analytics HR search assistant

Week 5 final assessment. One search assistant across policy PDFs, a Word handbook, Excel leave data
and an HR database, with a production-style ingestion and retrieval pipeline, secured by role and
measured with RAGAS. Acme Analytics is a made-up company and all data is synthetic.

## Task 1: Multi-format ingestion

```
Run 1: indexed 4 files, 150 chunks
Run 2: 4 unchanged -> skipped
Run 3 (1 changed): re-indexed 1 file (10 chunks); 3 unchanged -> skipped
```

```mermaid
flowchart LR
    API["POST /ingest"] -->|task id at once| USER["Client"]
    API --> REDIS[("Redis queue")]
    REDIS --> WORKER["Celery worker"]
    WORKER --> HASH{"sha256 same as<br/>last run?"}
    HASH -->|yes| SKIP["skip, refresh<br/>last_synced_at"]
    HASH -->|no| LOAD["load_document(path)<br/>PDF + OCR, DOCX, Excel"]
    LOAD --> CHUNK["chunks + metadata"]
    CHUNK --> STORE[("Chroma")]
```

### The 4 sources (`data/`)

| File | What is inside | One item per | Allowed roles |
|---|---|---|---|
| `leave_policy.pdf` | Leave policy HR-LV-01, 3 text pages | page | employee, manager, hr |
| `it_security_policy.pdf` | IT security policy IT-SEC-02; page 3 is a scanned image with no text layer | page (page 3 read with OCR) | employee, manager, hr |
| `employee_handbook.docx` | Handbook with 9 sections and a notice-period table | section (heading) | employee, manager, hr |
| `leave_data.xlsx` | 2 sheets: Leave Balances (40 rows) and Leave Requests (88 rows) | row | manager, hr |

`tools/make_sample_data.py` creates the 4 files, so the data can be rebuilt and checked. The scanned
page is a picture of a signed annexure with paper grain, a small tilt and blur, like a real scan.

### load_document(path)

`ingestion/loaders.py` has one entry point for every type:

```python
load_document("data/it_security_policy.pdf")
[{"text": "...", "source": "it_security_policy.pdf", "page_or_section": "page 1", "method": "text"},
 ...,
 {"text": "ANNEXURE A - LOST OR STOLEN DEVICE PROCEDURE ...", "source": "it_security_policy.pdf",
  "page_or_section": "page 3", "method": "ocr"}]
```

- **PDF:** one item per page. If a page has fewer than 20 characters of text, it is a scanned page:
  it is rendered at 300 dpi with PyMuPDF and read with Tesseract (OCR fallback).
- **DOCX:** one item per heading section. Tables are read in their place in the document, each row
  as `Grade: G4 to G5, Notice period: 60 days`.
- **Excel:** every sheet, one item per row, as `Column: value` pairs (`Leave Balances row 2`).
  Dates become `2026-11-30`.

### Metadata on every chunk

| Field | Example | Where it comes from |
|---|---|---|
| `source` | `leave_policy.pdf` | file name |
| `page_or_section` | `page 2`, `Remote Work`, `Leave Requests row 5` | the loader |
| `created` | `2025-04-01` | the document's own properties (PDF metadata, Word and Excel core properties) |
| `last_synced_at` | `2026-12-02T15:52:10` | time of the last run that checked the file |
| `allowed_roles` | `["manager", "hr"]` | `config.yaml` (`default_roles`, `file_roles`) |
| `method`, `file_type`, `chunk` | `ocr`, `pdf`, `3` | extra fields for debugging |

`allowed_roles` is stored as a real list, so a search can filter with
`where={"allowed_roles": {"$contains": "employee"}}` (Chroma 1.5.9 or newer).

### Hashing: only changed files are indexed again

`index_registry.json` keeps the sha256 of every file. A file is indexed again only when:

| Reason | Example |
|---|---|
| new file | first run |
| content changed | the handbook was edited and saved |
| allowed roles changed | `file_roles` in `config.yaml` was changed |
| chunk settings changed | `chunk_size` or `chunk_overlap` was changed |
| missing from the vector store | `chroma_db/` was deleted or the project was cloned fresh |

Otherwise the file is skipped (not read, not embedded), and only `last_synced_at` of its chunks is
refreshed. Saving a file without changing it is still skipped, because the hash is the same. A file
deleted from `data/` has its chunks removed.

### Queue: POST /ingest returns a task id at once

`POST /ingest` only puts the job on the Redis queue and answers `202` with the task id (about 3 ms).
The Celery worker runs the ingestion. `GET /ingest/{task_id}` shows `PENDING`, `STARTED`, `SUCCESS`
(with the run summary) or `FAILURE` (with the error).

- If the worker is stopped, the job waits in Redis and runs when the worker starts.
- If Redis is down, the API answers `503` with a clear message instead of hanging.

## Task 2: Hybrid search and reranking

```
python -m evaluation.compare_search
```

prints Y/N for 10 questions and the hit rate at top 3, and saves `results/search_comparison.md`.

- **BM25** (`search/indexes.py`): a keyword index built from the same chunks as the vector store
  (read back from Chroma, so both indexes always cover exactly the same chunks). The tokenizer keeps
  codes together (`HR-LV-01`, `LR-1042`, `E017`) and drops small words like "what", "is", "the".
- **Vector search**: the Chroma collection from Task 1 (all-MiniLM-L6-v2 embeddings).
- **Hybrid** (`search/hybrid.py`): each method returns its top 20, and Reciprocal Rank Fusion adds
  `1 / (60 + rank)` from each list. A chunk found by both methods moves up.
- **Hybrid + rerank** (`search/rerank.py`): the hybrid top 20 is scored by the cross-encoder
  `cross-encoder/ms-marco-MiniLM-L-6-v2`, which reads the question and the chunk together, and the
  top 5 are kept.

The 10 questions: 5 with exact codes (`HR-LV-01`, `IT-SEC-02`, `LR-1042`, `E017`, extension `4357`)
and 5 meaning-based questions written without the document's own words (for example "Do my
remaining days off roll over into January?" for "earned leave can be carried forward"). A hit means
the one chunk that holds the answer is in the top 3.

Why these questions: with my first meaning-based questions BM25 scored 9/10, because they reused
the document's words ("unused", "stolen laptop"). Real users do not know the document's words, so
the final questions are true paraphrases. BM25 now finds all 5 codes and only 1 of the 5
paraphrases (6/10).

The first run downloads the cross-encoder (about 90 MB).

## Decisions

- **OCR with PyMuPDF + Tesseract, no Poppler:** PyMuPDF renders the page image itself, so only
  Tesseract has to be installed.
- **Text is normalized (Unicode NFKC):** PDFs store "ff" and "fi" as single ligature characters, so
  "Effective" would not match a search for "effective" without this.
- **One chunk per Excel row:** a row is one fact (one balance or one request), and its location is
  exact (`Leave Requests row 5`).
- **`created` from the document properties,** not the file date, because copying or cloning a file
  changes its file date.
- **Roles in `config.yaml`,** so access can change without code changes, and a change re-indexes
  only that file.
- **The registry is saved after every file,** so a crash in the middle never leaves the registry and
  the vector store out of step.
- **Word and Excel lock files (`~$...`) are ignored,** so a run while the handbook is open in Word
  does not fail.
- **`load_document` adds a `method` field** (`text` or `ocr`) to the required three, so it is visible
  which pages came from OCR.

## Setup (Windows)

1. Install Python 3.13, [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and Docker Desktop.
2. In the project folder:

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
```

3. Check `TESSERACT_CMD` in `.env`.
4. Start Redis: `docker run -d --name redis -p 6379:6379 redis:7` (next time: `docker start redis`).

The first run downloads Chroma's embedding model (about 80 MB) if it is not on the PC yet.

## Run

Ingest from the command line (the same code the worker runs):

```
python -m ingestion.ingest
```

Through the queue, with three terminals:

```
celery -A ingestion.celery_app worker --pool=solo --loglevel=info
uvicorn api.main:app --reload
Invoke-RestMethod -Method Post http://localhost:8000/ingest
Invoke-RestMethod http://localhost:8000/ingest/<task_id>
```

`--pool=solo` is needed for Celery on Windows. It also runs one ingestion at a time, so two runs
never write the registry at once.

To show run 3, open `data\employee_handbook.docx` in Word, change a sentence, save, and ingest
again. `git checkout data/employee_handbook.docx` puts the original back.

## Tests

```
python -m pytest
```

The tests use a fake embedding model and a copy of the data in a temporary folder. They cover every
loader, the OCR fallback, the 3 runs, the metadata, every re-index reason, deleted files and the
API (queue up, queue down, task states), BM25, rank fusion and the reranker. Tests that need OCR are skipped if Tesseract is missing.

## Known limitations

- OCR is not perfect: on the scanned page "A replacement" is read as "Areplacement". The numbers and
  dates on the page are read correctly.
- Celery shows `PENDING` both for a waiting task and for an unknown task id.

## Project structure

```
week5_final/
├── ingestion/
│   ├── loaders.py          load_document(path) for PDF (with OCR fallback), DOCX and Excel
│   ├── chunking.py         splits text into chunks with overlap
│   ├── registry.py         sha256 hashes in index_registry.json
│   ├── vector_store.py     Chroma: replace, delete, refresh last_synced_at, count
│   ├── ingest.py           incremental ingestion and the run summary
│   ├── celery_app.py       Celery app on Redis
│   └── tasks.py            the ingest_documents task
├── search/
│   ├── indexes.py          BM25 index and vector search over the same chunks
│   ├── hybrid.py           hybrid_search with Reciprocal Rank Fusion
│   └── rerank.py           cross-encoder reranker: top 20 in, top 5 out
├── evaluation/
│   └── compare_search.py   hit rate @3 for BM25, vector, hybrid and hybrid + rerank
├── api/
│   └── main.py             POST /ingest, GET /ingest/{task_id}, GET /health
├── tools/
│   └── make_sample_data.py creates the 4 sample files
├── data/                   the 4 sources
├── tests/                  44 tests
├── config.py, config.yaml  settings: data folder, chunk size, roles
├── requirements.txt
└── .env.example
```
