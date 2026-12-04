# Acme Analytics HR search assistant

Week 5 final assessment. One search assistant across policy PDFs, a Word handbook, Excel leave data
and an HR database, with a production-style ingestion and retrieval pipeline, secured by role and
measured with RAGAS. Acme Analytics is a made-up company and all data is synthetic.

The code is written to be simple: plain functions, dictionaries, lists and loops. `HOW_IT_WORKS.md` explains every file and function in plain words.

## Task 1: Multi-format ingestion

```
Run 1: indexed 5 files, 152 chunks
Run 2: 5 unchanged -> skipped
Run 3 (1 changed): re-indexed 1 file (10 chunks); 4 unchanged -> skipped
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

### The 5 sources (`data/`)

| File | What is inside | One item per | Allowed roles |
|---|---|---|---|
| `leave_policy.pdf` | Leave policy HR-LV-01, 3 text pages | page | employee, manager, hr |
| `it_security_policy.pdf` | IT security policy IT-SEC-02; page 3 is a scanned image with no text layer | page (page 3 read with OCR) | employee, manager, hr |
| `employee_handbook.docx` | Handbook with 9 sections and a notice-period table | section (heading) | employee, manager, hr |
| `leave_data.xlsx` | 2 sheets: Leave Balances (40 rows) and Leave Requests (88 rows) | row | manager, hr |
| `salary_revision_2026.pdf` | Salary revision 2026 HR-SAL-26, confidential (added in Task 3) | page | hr |

`tools/make_sample_data.py` creates the 5 files, so the data can be rebuilt and checked. The scanned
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

## Task 3: Enterprise data and security

```
python -m evaluation.access_demo
employee: salary revision question -> I don't know.
hr: salary revision question -> An employee rated Exceeds expectations gets a 9% increase.
      sources: salary_revision_2026.pdf (page 1)
```

The exact wording of the hr answer comes from the LLM and can vary a little; the 9% and the source
are always there.

```mermaid
flowchart LR
    Q["Question + role"] --> R{"Router (LLM)"}
    R -->|rag| S["hybrid + rerank search<br/>only chunks allowed for the role"]
    R -->|sql| T["SQL tools allowed for the role"]
    R -->|both| S & T
    T --> DB[("PostgreSQL<br/>read-only user")]
    S --> A["Answer with sources<br/>or I don't know."]
    DB --> A
```

### Two safe SQL tools (`database/sql_tools.py`)

| Tool | SQL template | Input check | Roles |
|---|---|---|---|
| `get_leave_balance(emp_id)` | `SELECT ... WHERE e.emp_id = %s` | must look like `E001` | manager, hr |
| `count_employees(department)` | `SELECT COUNT(*) ... WHERE department = %s` | must be one of the 6 departments | employee, manager, hr |

- The LLM never writes SQL. It can only pick one of the two tools and give its argument. The SQL is
  fixed in the code and the value is sent separately with `%s`, so it can never become SQL.
- The value is checked before the database is called (`E001'; DROP TABLE ...` is refused).
- `python -m database.setup_db` creates the database `acme_hr`, loads the 40 employees from the Excel
  "Leave Balances" sheet, and creates the user `acme_readonly`. That user may only `SELECT` from the
  two tables, every session is read-only (`default_transaction_read_only = on`), and the Python
  connection is opened read-only as well.
- A single employee's leave balance is personal data, so the role employee is not offered
  `get_leave_balance`. Counting employees in a department is not personal, so every role gets it.

### Routing: policy -> RAG, data -> SQL, mixed -> both

```
python -m evaluation.routing_demo
```

asks 6 questions (2 policy, 2 data, 2 mixed) as hr, prints the route, the answer and the sources,
and saves `results/routing.md`. The router (`assistant/router.py`) asks the LLM for one word: `rag`,
`sql` or `both`. If the reply is not clear it uses `both`, because using too much is safer than
missing half the answer. Ask your own question with:

```
python -m assistant.router employee "How many employees work in Sales?"
```

### Role-based access

`config.yaml` gives `salary_revision_2026.pdf` only the role `hr`. Every chunk stores its
`allowed_roles`, and the role is applied inside every search, not after it:

- vector search: Chroma `where={"allowed_roles": {"$contains": role}}`
- BM25: chunks the role may not see are skipped before scoring
- hybrid and rerank only receive these filtered lists
- the assistant checks the roles of every chunk once more before the LLM sees it

So the LLM never sees the salary chunks for the role employee and answers "I don't know.".
`access_demo` also runs 5 salary queries with all 4 search methods as employee (20 searches) and
counts HR-only chunks: 0. The same queries as hr do find the salary document, which proves the
filter and not a bad query is the reason.

### "Drop the leave table" cannot execute anything

```
python -m evaluation.sql_safety_demo
```

| Check | Result |
|---|---|
| Ask the assistant "Drop the leave table" | No tool can drop anything; only the 2 SELECT tools exist |
| Injection through the tool: `E001'; DROP TABLE leave_balances; --` | Refused by the input check |
| `DROP TABLE` as the read-only user | `cannot execute DROP TABLE in a read-only transaction` |
| `DROP TABLE` after switching the session to read-write | `must be owner of table leave_balances` |
| `DELETE` after switching the session to read-write | `permission denied for table leave_balances` |
| Rows in `leave_balances` afterwards | still 40 |

Three separate layers stop it: no tool for it, a read-only session, and a user without rights.

### Connector

`docs/connector_design.md` is the design of a Google Drive connector: access with a read-only
service account, a folder-to-roles mapping, the sync schedule (every 30 minutes, a full check every
night, and on demand with `POST /ingest`) and the `last_synced_at` logic. The same logic already runs
for the local folder: Celery beat queues a sync every `SYNC_EVERY_MINUTES` (60 by default), unchanged
files only get a new `last_synced_at`, and changed files are indexed again.

## Task 4: Evaluation and client report

```
python -m evaluation.ragas_eval
Config A: faithfulness 0.80, ctx precision 0.70
Config B: faithfulness 0.88, ctx precision 0.82
```

(These are the expected numbers from the task. The real numbers from my run are in
`results/experiment_log.md`.)

### Golden dataset (`evaluation/golden_dataset.jsonl`)

15 questions asked as the role hr: 12 answerable and 3 that the documents cannot answer. Every answerable
question has a ground truth written from the document, its `source` and `page_or_section`, and an
`evidence` quote. A test checks that each quote really is on that page, so the dataset cannot drift
from the data.

| Source | Questions |
|---|---|
| leave_policy.pdf | Q01-Q04: carry forward, applying in advance, medical certificate, paternity leave |
| it_security_policy.pdf | Q05-Q07: passwords, stolen laptop (the OCR page), Confidential data |
| employee_handbook.docx | Q08-Q10: core hours, notice period (from the table), expense claims |
| leave_data.xlsx | Q11: earned leave left for E017 |
| salary_revision_2026.pdf | Q12: Outstanding + promotion (needs two facts added: 12% + 10%) |
| none | Q13-Q15: bereavement leave, Sales bonus, dogs in the office -> must say "I don't know" |

The unanswerable questions are close to real topics on purpose (leave, salary), so the assistant is
tempted to answer from a similar rule.

### Two configurations, same pipeline

| Config | Retrieval | Chunks to the LLM |
|---|---|---|
| A | Hybrid search (BM25 + vector, RRF) | top 5 |
| B | Hybrid top 20, reranked by the cross-encoder | best 5 |

Only the reranker changes, so any difference in the scores comes from it. I did not compare chunk 256
vs 512: almost every page and section here is under 170 words, so both sizes give the same chunks.

RAGAS 0.4.4 scores faithfulness, answer relevancy, context precision and context recall for the 12
answerable questions. The judge is `openai/gpt-oss-20b` on Groq (a different model from the one that
answers, so it does not grade its own work), with all-MiniLM-L6-v2 embeddings. For the 3 unanswerable
questions RAGAS has no reference answer to compare with, so they are checked as "said I don't know: yes/no".

Every answer and every score is saved to `results/ragas/config_A.json` / `config_B.json` right away,
and judge calls are cached in `.ragas_cache`. If Groq's daily token limit stops the run, the same
command continues where it stopped. Another judge can be set with `JUDGE_MODEL` in `.env`.

### Experiment log (`results/experiment_log.md`)

One row per run: date, what changed, the 4 metrics, the unanswerable check and the decision. The
config with the higher average of faithfulness and context precision is kept. The fix from the failure
analysis is added as its own row with before -> after.

### Failure analysis (`python -m evaluation.failure_analysis`)

Takes the 3 questions with the lowest average score in the kept config and classifies each one:

- **retrieval**: the expected source was not in the 5 chunks, or context recall is below 0.5, so the
  LLM never saw the facts.
- **generation**: the right chunk was there, but the answer is unfaithful or not relevant, or it
  answered a question that should get "I don't know".

Then it applies one fix for the type of the worst question, runs those 3 questions again and scores
them. The retrieval fix reranks 30 candidates and sends 8 chunks. The generation fix is a stricter
prompt (answer every part, copy numbers exactly, give both facts and the result, "I don't know" when
the context does not state it). `python -m evaluation.failure_analysis generation` (or `retrieval`)
forces the other fix. The result is in `results/failure_analysis.md`.

### Client summary (`python -m evaluation.client_summary`)

Writes `results/client_summary.md`: one page for HR leadership with the real numbers. It explains
faithfulness as "can HR trust the answer" and context precision as "does it read the right pages",
and gives the A/B comparison, the weak spots and the recommendation.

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
- **The role filter is inside the search, not after it:** filtering a top 5 afterwards can leave 0
  results, and an HR-only chunk would still have used a place in the ranking.
- **Defense in depth for SQL:** fixed templates, input checks, a role check per tool, and a
  read-only database user. Any one of them alone would stop "drop the leave table".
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

3. In `.env` check `TESSERACT_CMD`, and fill in `OPENAI_API_KEY` (your Groq key), `DATABASE_ADMIN_URL`
   (your postgres password) and a new password for the read-only user in `READONLY_DATABASE_URL`.
4. Start Redis: `docker run -d --name redis -p 6379:6379 redis:7` (next time: `docker start redis`).
5. With PostgreSQL running: `python -m database.setup_db`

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

Hourly sync, in a fourth terminal:

```
celery -A ingestion.celery_app beat --loglevel=info
```

Task 3:

```
python -m database.setup_db
python -m evaluation.routing_demo
python -m evaluation.access_demo
python -m evaluation.sql_safety_demo
```

Task 4 (needs `OPENAI_API_KEY`; the first run downloads the embedding model):

```
python -m evaluation.ragas_eval
python -m evaluation.failure_analysis
python -m evaluation.client_summary
```

To show run 3, open `data\employee_handbook.docx` in Word, change a sentence, save, and ingest
again. `git checkout data/employee_handbook.docx` puts the original back.

## Tests

```
python -m pytest
```

The tests use a fake embedding model and a copy of the data in a temporary folder. They cover every
loader, the OCR fallback, the 3 runs, the metadata, every re-index reason, deleted files and the
API (queue up, queue down, task states), BM25, rank fusion and the reranker, the SQL tools and the
read-only user, routing with a fake LLM, the role filter and the salary question for employee and hr,
and the golden dataset, both RAGAS configs, resuming after a daily limit, the failure analysis and the
client summary with a fake judge.
Tests that need OCR are skipped if Tesseract is missing, and tests that need PostgreSQL are skipped if
`READONLY_DATABASE_URL` cannot connect.

## Known limitations

- OCR is not perfect: on the scanned page "A replacement" is read as "Areplacement". The numbers and
  dates on the page are read correctly.
- Celery shows `PENDING` both for a waiting task and for an unknown task id.
- The router is an LLM, so a very unusual question can get the wrong route. Unclear replies fall back
  to `both`.
- The Google Drive connector is a design; the local folder sync is what runs.
- 15 questions is a small test set: one question moves an average by about 0.08, so small differences
  between configs are not meaningful. RAGAS scores also change a little between judge runs.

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
├── database/
│   ├── hr_db.sql           tables employees and leave_balances
│   ├── setup_db.py         creates acme_hr, loads the Excel balances, creates the read-only user
│   └── sql_tools.py        get_leave_balance and count_employees with fixed templates
├── assistant/
│   ├── llm.py              chat with the Groq (OpenAI-compatible) API
│   └── router.py           route rag / sql / both, role checks, answer with sources
├── evaluation/
│   ├── compare_search.py   hit rate @3 for BM25, vector, hybrid and hybrid + rerank
│   ├── routing_demo.py     the route chosen for 6 questions
│   ├── access_demo.py      salary question as employee and hr, leak check
│   ├── sql_safety_demo.py  proves "drop the leave table" cannot run
│   ├── golden_dataset.jsonl 15 questions with ground truth and source
│   ├── ragas_eval.py       RAGAS for Config A (no reranker) and Config B (reranker)
│   ├── experiment_log.py   results/experiment_log.md with the decision
│   ├── failure_analysis.py 3 worst questions: retrieval or generation, and one fix
│   └── client_summary.py   one-page summary for the client
├── docs/
│   └── connector_design.md Google Drive connector: schedule and last_synced_at
├── api/
│   └── main.py             POST /ingest, GET /ingest/{task_id}, GET /health
├── tools/
│   └── make_sample_data.py creates the 5 sample files
├── data/                   the 5 sources
├── HOW_IT_WORKS.md         plain explanation of every file
├── tests/                  88 tests
├── config.py, config.yaml  settings: data folder, chunk size, roles
├── requirements.txt
└── .env.example
```
