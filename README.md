# HR Search Assistant

Week 5 final project. It answers HR questions from PDF, Word and Excel files and an HR database.
Each role (employee, manager, hr) only sees the documents it is allowed to see.

## Setup

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
docker run -d --name redis -p 6379:6379 redis:7
python -m database.setup_db
```

Fill in `.env` first (Groq API key, Tesseract path, PostgreSQL passwords).

## How to run

- Task 1 - Load the documents: `python -m ingestion.ingest`
  - With the queue: `celery -A ingestion.celery_app worker --pool=solo`, `uvicorn api.main:app`,
    then `POST /ingest`
- Task 2 - Compare the searches: `python -m evaluation.compare_search`
- Task 3 - Routing, roles and SQL safety: `python -m evaluation.routing_demo`,
  `python -m evaluation.access_demo`, `python -m evaluation.sql_safety_demo`
- Task 4 - RAGAS and reports: `python -m evaluation.ragas_eval`, `python -m evaluation.failure_analysis`,
  `python -m evaluation.client_summary`

The results are saved in the `results/` folder.

## Tests

```
python -m pytest
```

## Decisions

- OCR is used only for scanned pages (pages with almost no text).
- A file is skipped when its sha256 hash did not change.
- The search filters by role, so an employee never gets HR-only chunks.
- The LLM can only use 2 fixed SQL tools, with a read-only database user.
- Task 4 compares the search with and without the reranker.

How each file works is explained in `HOW_IT_WORKS.md`.
