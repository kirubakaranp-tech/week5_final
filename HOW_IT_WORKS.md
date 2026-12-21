# How it works

This file explains every file and every function in plain words.
Read it once from top to bottom with the code open next to it.

## The big picture

```
data/ (PDF, Word, Excel)
   -> ingestion: read each file, cut the text into chunks, store them in Qdrant   (Task 1)
   -> search: find the best chunks for a question (BM25 + vector + reranker)      (Task 2)
   -> assistant: decide rag / sql / both, ask the LLM, answer with sources         (Task 3)
   -> evaluation: measure the answers with RAGAS and report                        (Task 4)
```

Every chunk remembers which roles may see it, so a question from the role `employee` never gets
chunks from an HR-only file.

## config.py and config.yaml

`config.yaml` holds the settings: the data folder, the chunk size (500 characters), the overlap
(50), the 3 roles, and which roles may see which file. `salary_revision_2026.pdf` is `hr` only and
`leave_data.xlsx` is `manager` and `hr`; every other file uses `default_roles` (all 3).

- **`load_config()`** reads the YAML file into a dictionary and calls `check_config`.
- **`check_config(config)`** stops with a clear error when a setting is missing, the overlap is not
  smaller than the chunk size, or a role list is empty or has an unknown role.
- **`check_roles(name, roles, known_roles)`** does the role check for one list.
- **`allowed_roles_for(file_name, config)`** returns the roles of one file: its own list from
  `file_roles`, or `default_roles`.

## Task 1: ingestion/

### ingestion/loaders.py: read one file

Every loader returns a list of *items*. One item is one page (PDF), one section (Word) or one row
(Excel): `{"text": ..., "source": "leave_policy.pdf", "page_or_section": "page 2", "method": "text"}`.

- **`make_item(...)`** builds that dictionary. `unicodedata.normalize("NFKC", text)` turns special PDF
  characters into normal ones: the single character "ﬀ" becomes "ff", so "Eﬀective" can be found
  by searching "effective".
- **`load_pdf(path)`** opens the PDF with PyMuPDF and reads the text of each page. A scanned page is
  a picture, so it has almost no text. When a page has fewer than 20 characters, it calls `ocr_page`
  and marks the item `method: "ocr"`.
- **`ocr_page(page)`** turns the page into a picture at 300 dpi and gives it to Tesseract, which
  reads the letters in the picture. If Tesseract is not installed, it raises a clear error.
- **`load_docx(path)`** goes through the Word file block by block (paragraphs and tables, in order).
  A heading starts a new section; normal paragraphs are added to the current section. Tables go
  through `table_lines`.
- **`table_lines(table)`** turns each table row into one line like
  `Grade: G4 to G5, Notice period: 60 days`, using the first row as the headers.
- **`load_xlsx(path)`** reads every sheet. Row 1 gives the headers. Every other row becomes one item
  like `Leave Balances. Employee ID: E017; Employee Name: Ajay Raman; ...` with
  `page_or_section: "Leave Balances row 18"`.
- **`cell_text(value)`** turns a cell into text: dates become `2026-11-30`, `16.0` becomes `16`.
- **`load_document(path)`** looks at the file type (`.pdf`, `.docx`, `.xlsx`) and calls the right loader.
  Any other type raises `Unsupported file type`.
- **`created_date(path)`** reads the creation date from the document's own properties (not the file
  date, which changes when a file is copied).

### ingestion/chunking.py: cut text into chunks

- **`split_into_chunks(text, chunk_size, chunk_overlap)`** adds words to the current chunk until the
  next word would make it longer than `chunk_size` characters. Then it saves the chunk and starts the
  next one with the last few words of the old one (the overlap), so a sentence cut in half is still
  complete in one of the two chunks.
- **`last_words(words, max_length)`** picks those last words, at most `chunk_overlap` characters.

### ingestion/registry.py: remember what was indexed

`index_registry.json` stores, for every file, its sha256 hash, chunk count, roles and settings.

- **`file_hash(path)`** reads the file's bytes and returns its sha256: a fingerprint that changes when
  even one byte of the file changes.
- **`load_registry()`** and **`save_registry(registry)`** read and write the JSON file.

### ingestion/vector_store.py: Qdrant

Qdrant is the vector database. It stores each chunk as a *point*: its embedding (384 numbers for its
meaning, made by the `all-MiniLM-L6-v2` model) and a payload with the text and the metadata.
The address comes from `QDRANT_URL` (`http://localhost:6333`, or `http://qdrant:6333` in Docker).

- **`get_client()`** connects to Qdrant once and creates the `company_documents` collection if it is missing.
- **`embed(texts)`** turns texts into embeddings. The model is loaded only the first time.
- **`make_filter(source, role)`** builds a Qdrant filter: only one file, and/or only chunks whose
  `allowed_roles` contains the role.
- **`replace_chunks(source, chunks)`** deletes the old chunks of one file and adds the new ones. Qdrant ids
  must be numbers or UUIDs, so the chunk id is turned into a UUID and also kept in the payload.
- **`delete_source(source)`** deletes all chunks of a file that was removed from `data/`.
- **`mark_synced(source, synced_at)`** only updates `last_synced_at` on the chunks of an unchanged file.
- **`count_chunks(source=None)`** counts all chunks, or the chunks of one file.
- **`all_chunks()`** reads every chunk back, page by page (for BM25).
- **`search(query, k, role)`** returns the `k` chunks closest in meaning that the role may see.

### ingestion/ingest.py: the 3 runs

- **`find_documents(folder)`** lists the PDF, Word and Excel files, and skips Office lock files
  (`~$...`) and hidden files.
- **`change_reason(path, entry, digest, config)`** answers "must this file be indexed again?":
  new file, content changed (another sha256), roles changed, chunk settings changed, or its chunks are
  missing from Qdrant. `None` means unchanged.
- **`make_chunks(path, config, synced_at)`** loads the file, cuts every item into chunks and gives
  each chunk its metadata: source, page_or_section, method, file_type, created, last_synced_at,
  allowed_roles and chunk number.
- **`index_file(...)`** stores the chunks in Qdrant and builds the new registry entry.
- **`ingest_all(config)`** is the main function: for each file, skip it if unchanged or index it,
  save the registry after every file, delete files that are gone, then count everything.
- **`summary_line(result)`** builds `indexed 5 files, 152 chunks` or `5 unchanged -> skipped`.
- **`plural`**, **`describe`** and **`print_result`** only build text for printing.

### ingestion/celery_app.py, ingestion/tasks.py and api/main.py: the queue

Indexing can take a while, so the API does not do it itself. It puts a job on a queue (Redis), and
a separate worker program (Celery) does the job.

- `celery_app.py` creates the Celery app and the hourly `beat_schedule` (`SYNC_EVERY_MINUTES`).
- `tasks.py` has one task, `ingest_documents`, which just calls `ingest_all()`.
- `api/main.py` (FastAPI):
  - `POST /login` checks the user in `api/auth.py` and returns a JWT token with the user's role.
  - `POST /ask` answers a question with `answer_question`, using the role from the token.
  - `GET /health` checks Qdrant, PostgreSQL and Redis and returns 503 if one is down.
  - Every request is logged as one JSON line with a `request_id` (also sent back in `X-Request-ID`).
  - `POST /ingest` (hr only) calls `ingest_documents.delay()`, which puts the job on the queue and returns at
    once with a task id (status 202). If Redis is down it answers 503.
  - `GET /ingest/{task_id}` asks Celery for the status: PENDING, STARTED, SUCCESS (with the result) or
    FAILURE (with the error).

## Task 2: search/

### search/indexes.py: keyword search and meaning search

- **`tokenize(text)`** makes the text small, splits it into words, keeps codes like `HR-LV-01`
  together, and drops small words like "the" and "what" (`STOPWORDS`).
- **`allowed(chunk, role)`** is `True` when the role is in the chunk's `allowed_roles`.
- **`load_chunks()`** reads every chunk back from Qdrant, so BM25 and vector search use exactly the
  same chunks.
- **`build_bm25_index()`** tokenizes every chunk and builds the BM25 index once. It is kept in the
  variables `bm25_model` and `bm25_chunks`, so the next search does not build it again.
  **`reset_bm25_index()`** empties them (the tests use this).
- **`bm25_search(query, k, role)`** scores every chunk for the query words, keeps the chunks with a
  score above 0 that the role may see, sorts them best first and returns the top `k`.
- **`vector_search(query, k, role)`** asks Qdrant for the chunks closest in meaning. The role filter is
  part of the Qdrant query, so chunks the role may not see are never returned.
- **`make_chunk(...)`** builds one result dictionary; **`by_score(chunk)`** tells `sort` to sort by score.

### search/hybrid.py: combine both

- **`reciprocal_rank_fusion(result_lists, k)`**: every chunk gets `1 / (60 + rank)` from each list it
  is in. A chunk ranked 1st gets 1/61, 2nd gets 1/62, and so on. A chunk found by both methods gets
  points twice and moves up.
- **`hybrid_search(query, k, candidates, role)`** takes the top 20 from BM25 and from vector search and
  fuses them.

### search/rerank.py: the cross-encoder

- **`get_model()`** loads `cross-encoder/ms-marco-MiniLM-L-6-v2` the first time it is needed.
- **`rerank(query, chunks, keep)`** gives the model every (question, chunk) pair. The model reads them
  together and gives a score for how well the chunk answers the question. The best `keep` (5) win.
- **`hybrid_rerank_search(query, keep, retrieve, role)`**: hybrid top 20 -> rerank -> best 5.

### evaluation/compare_search.py: hit rate @3

`QUESTIONS` holds 10 questions with the file and a piece of text the right chunk must contain.
- **`run_method(method, question)`** runs one of the 4 methods.
- **`is_hit(...)`** checks whether the right chunk is in the top 3.
- **`compare()`** runs all 4 methods for all 10 questions and counts the hits.
- **`summary_line`**, **`write_report`** and **`main`** print and save `results/search_comparison.md`.

## Task 3: database/, assistant/ and the demos

### database/hr_db.sql and database/setup_db.py

`hr_db.sql` creates 2 tables: `employees` and `leave_balances`.

- **`read_balances()`** reads the 40 rows of the Excel "Leave Balances" sheet.
- **`load_data(conn, balances)`** inserts them. Every value goes in through `%s`, never pasted into
  the SQL text.
- **`create_readonly_user(...)`** creates the user `acme_readonly`, takes all rights away, then gives
  only `SELECT` on the 2 tables and makes every session read-only. `sql.Identifier` puts the user name
  safely into the command.
- **`main()`** reads the 2 database addresses from `.env`, creates the database `acme_hr` if needed,
  loads the data and creates the user.

### database/sql_tools.py: the 2 safe tools

- `LEAVE_BALANCE_SQL` and `COUNT_EMPLOYEES_SQL` are the only SQL the assistant can ever run. The value
  goes in through `%s`, so it can never become SQL.
- **`connect_readonly()`** connects as `acme_readonly` and sets the connection read-only too.
- **`get_leave_balance(emp_id)`** first checks that the id looks like `E001` (`re.fullmatch`), then
  runs the template.
- **`count_employees(department)`** first checks the department is in `DEPARTMENTS`.
- **`TOOLS`** lists both tools with their function, the roles that may use them and their description.
  A single employee's leave balance is personal, so `employee` may not use `get_leave_balance`.
- **`tool_schemas(role)`** builds the tool list for the LLM, only with the tools that role may use.
- **`run_tool(name, arguments_text, role)`** checks the tool exists and the role may use it, reads the
  JSON arguments and runs it. Wrong arguments or a database that is down give an error dictionary.

### assistant/llm.py

- **`chat(messages, tools=None)`** sends the messages (and the tools, if any) to Groq and returns the
  reply message. `temperature=0` gives the same answer for the same question.

### assistant/router.py: rag, sql or both

- **`decide_route(question)`** asks the LLM to answer with one word: `rag` (policy question), `sql`
  (data question) or `both`. If the reply is unclear it uses `both`, because using too much is safer
  than missing half the answer.
- **`check_role(role)`** refuses an unknown role.
- **`find_chunks(question, role, search)`** searches with the role filter and checks `allowed` once more
  for every chunk, so even a mistake in a search function cannot leak an HR-only chunk.
- **`build_context(chunks)`** joins the chunks with their source, for the LLM to read.
- **`assistant_entry(message)`** puts the LLM's tool calls back in the format the API expects.
- **`answer_question(question, role, ...)`**:
  1. decide the route
  2. for rag/both: find the allowed chunks and remember their sources
  3. for sql/both: get the tools this role may use
  4. no chunks and no tools -> answer "I don't know." without asking the LLM at all
  5. otherwise ask the LLM; if it calls a tool, run it, add the result, and ask again (at most 4 rounds)
  It returns the route, the answer, the sources, the chunk texts (`contexts`) and the tool calls.
- **`describe_call(name, arguments_text)`** builds `get_leave_balance(E017)` for printing.

### The Task 3 demos (evaluation/)

- **`routing_demo.py`** asks 6 questions (2 rag, 2 sql, 2 both) as hr, prints the route chosen and
  saves `results/routing.md`.
- **`access_demo.py`** asks the salary question as `employee` (answer: I don't know) and as `hr`
  (answer with the source). **`leak_check(role)`** runs 5 salary searches with all 4 search methods
  (20 searches) and lists every HR-only chunk that came back: 0 for employee.
  **`count_hr_hits()`** shows that the same searches as hr do find the salary file.
- **`sql_safety_demo.py`** proves "drop the leave table" cannot run: the assistant has no tool for it,
  the injection `E001'; DROP TABLE ...` is refused by the id check, and **`try_sql`** shows that the
  read-only user cannot DROP or DELETE even when it tries to switch to read-write. **`table_rows`**
  shows the 40 rows are still there.

### docs/connector_design.md

The design of a Google Drive connector: a read-only service account, which Drive folder gives which
roles, the sync schedule, and how `last_synced_at` is used. The same sync logic already runs for the
local `data/` folder through Celery beat.

## Task 4: evaluation/ with RAGAS

### evaluation/golden_dataset.jsonl

15 questions, one JSON object per line: `id`, `question`, `ground_truth` (the correct answer written
from the document), `source`, `page_or_section` and `evidence` (a short quote from that page). The
last 3 have `source: "none"` and `ground_truth: "I don't know"`.

### evaluation/ragas_eval.py

- **`CONFIGS`** holds the 2 setups. A is `search_without_reranker` (hybrid top 5), B is
  `search_with_reranker` (hybrid top 20 -> reranker -> best 5). The search function is stored in the
  dictionary and passed to `answer_question`.
- **`load_golden()`** reads the 15 questions.
- **`answer_item(item, search, prompt)`** asks the assistant one question with `route="rag"` and keeps
  the answer, the chunk texts and the sources.
- **`make_metrics()`** sets up the RAGAS judge (`openai/gpt-oss-20b` on Groq, a different model from
  the one that answers) and the 4 metrics. The `ragas` imports are inside this function because ragas
  is slow to load, and only this step needs it.
- **`run_metric(metric, name, row)`** runs one metric with the inputs it needs:
  - faithfulness: question, answer, chunks. Is every fact in the answer in the chunks?
  - answer relevancy: question, answer. Does the answer answer the question?
  - context precision: question, correct answer, chunks. Are the useful chunks at the top?
  - context recall: question, correct answer, chunks. Do the chunks hold everything the correct
    answer needs?
- **`score_row(metrics, row)`** scores one question. An unanswerable question is only checked for
  "I don't know". If a metric fails it gets `None`, except for Groq's daily limit, which stops the run.
- **`score_rows(rows, state)`** scores every row that is not scored yet and saves after each one.
- **`load_state(name)`** and **`save_state(state)`** read and write `results/ragas/config_A.json`.
  Because every answer and score is saved at once, a run stopped by the daily limit continues where
  it stopped the next time.
- **`summarize(rows)`** averages each metric over the 12 answerable questions and counts the
  "I don't know" answers. **`average(values)`** skips the `None` values.
- **`run_config(name)`** = answer the questions that are not answered yet, score them, summarize, save.
- **`write_report(state)`** writes `results/ragas/config_A.md` with one table row per question.
- **`main()`** runs A and B, prints `Config A: faithfulness ..., ctx precision ...` and writes the
  experiment log.

### evaluation/experiment_log.py

- **`finished_configs()`** loads the configs that have all 15 questions scored.
- **`key_score(summary)`** = (faithfulness + context precision) / 2.
- **`best_config(finished)`** returns the config with the highest key score.
- **`config_decision(name, finished)`** writes `Keep B (faithfulness +0.08, ctx precision +0.12 vs A)`.
- **`write_experiment_log()`** writes `results/experiment_log.md`: one row per run with what changed,
  the 4 metrics, the "I don't know" check and the decision, plus the fix row when it exists.

### evaluation/failure_analysis.py

- **`question_score(scores)`** = the average of a question's 4 metrics (1 or 0 for an unanswerable one).
- **`worst_rows(rows)`** sorts by that score and takes the 3 lowest.
- **`classify(row)`** decides retrieval or generation:
  - the expected file is not in the sources, or context recall is below 0.5 -> **retrieval**
    (the LLM never saw the facts)
  - otherwise -> **generation** (the facts were there, but the answer was wrong or not relevant, or it
    answered a question that should get "I don't know")
- **`FIXES`** holds one fix per type: `search_with_more_chunks` (8 chunks instead of 5) for retrieval,
  and `FIXED_PROMPT` (a stricter prompt) for generation.
- **`apply_fix(...)`** asks the 3 questions again with the fix and scores them.
- **`main()`** picks the fix for the worst question's type, or the one you give
  (`python -m evaluation.failure_analysis generation`), compares before and after, saves
  `results/failure_analysis.md` and adds a row to the experiment log.

### evaluation/client_summary.py

- **`build_summary(finished)`** writes the one-page summary for HR leadership with the real numbers.
  **`percent`** turns 0.88 into `88%`, **`out_of_10`** turns it into `9 out of 10`, and
  **`failure_lines`** describes the 3 weakest answers and the fix.

## tools/make_sample_data.py

Creates the 5 files in `data/` (the PDFs, the scanned page, the Word handbook, the Excel file). It is
only a helper that made the sample data; you do not need to change it.

## tests/

- **`helpers.py`**: `fake_embed` (a fake embedding model, so tests need no download),
  `FakeCrossEncoder` (scores a chunk by how many question words it contains), and the markers
  `needs_ocr` and `needs_db`, which skip a test when Tesseract or PostgreSQL is missing.
- **`conftest.py`**: the `project` fixture copies `data/` to a temporary folder and points the
  registry to a temporary file and uses an in-memory Qdrant, so tests never touch your real index. `indexed` also runs the
  ingestion and puts the fake cross-encoder in place.
- One test file per part: `test_loaders`, `test_chunking`, `test_ingest`, `test_api`, `test_search`,
  `test_sql_tools`, `test_router`, `test_evaluation`. The tests use fake LLM replies and a fake RAGAS
  judge, so they never call Groq.

Run one file with `python -m pytest tests/test_search.py`, or one test with
`python -m pytest -k salary`.

## Where to change things

| I want to... | Change this |
|---|---|
| give a file to other roles | `file_roles` in `config.yaml`, then run `python -m ingestion.ingest` |
| make chunks bigger or smaller | `chunk_size` and `chunk_overlap` in `config.yaml` |
| support another file type | write a loader in `loaders.py` and add it to `load_document` and `SUPPORTED_TYPES` |
| send more or fewer chunks to the LLM | `KEEP` in `search/rerank.py` |
| add a stopword | `STOPWORDS` in `search/indexes.py` |
| add a department | `DEPARTMENTS` in `database/sql_tools.py` |
| let another role see leave balances | `roles` of `get_leave_balance` in `TOOLS` |
| change what the assistant is told | `ROUTER_PROMPT` and `ANSWER_PROMPT` in `assistant/router.py` |
| use another RAGAS judge | `JUDGE_MODEL` in `.env` |

## How to find a bug

1. Read the error from the bottom up: the last line says what went wrong, the lines above say in
   which file and line.
2. Check one layer at a time: `python -m ingestion.ingest` (are the files indexed?), then
   `python -m evaluation.compare_search` (does search find the right chunk?), then
   `python -m assistant.router hr "your question"` (what route, answer and sources?).
3. Open `index_registry.json` to see what was indexed, and when.
4. Run only the failing test with `python -m pytest -k <part of the test name>`.
