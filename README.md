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
docker run -d --name qdrant -p 6333:6333 qdrant/qdrant
python -m database.setup_db
```

Fill in `.env` first (Groq API key, `SECRET_KEY`, Tesseract path, PostgreSQL passwords).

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

## Docker (production)

```
docker compose up -d --build
docker compose ps
docker compose exec api python -m evaluation.smoke_test
```

- Services: `api` (FastAPI), `worker` (Celery), `db` (PostgreSQL), `qdrant`, `redis`.
- `setup` runs once at start: it fills the HR database and loads the documents into Qdrant. The api
  and worker start after it finishes.
- `.env` needs `OPENAI_API_KEY`, `SECRET_KEY`, `POSTGRES_PASSWORD` and `READONLY_DB_PASSWORD`.
  It is passed at start time and never copied into the image.
- The image is multi-stage and runs as `appuser`, not root.
- Only the api port (8000) is published. PostgreSQL, Qdrant and Redis are reachable only inside the
  Docker network.
- `/health` checks PostgreSQL, the LLM (Groq, checked at most once a minute), Qdrant and Redis.
- Log in with `POST /login` and ask with `POST /ask`:

| User | Password | Role |
|---|---|---|
| asha | asha@123 | employee |
| ravi | ravi@123 | manager |
| meena | meena@123 | hr |

## Deploy to EC2

1. Launch an Ubuntu 24.04 instance (t3.medium, 30 GB disk). Security group: SSH (22) and 8000 from
   **My IP** only. Nothing else is open.
2. On the server:

```
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
git clone -b feature/production https://github.com/kirubakaranp-tech/week5_final.git
cd week5_final
nano .env
chmod 600 .env
docker compose up -d --build
```

3. From my laptop: open `http://<ec2-public-ip>:8000/health`, then
   `$env:API_URL="http://<ec2-public-ip>:8000"; python -m evaluation.smoke_test`

The `.env` on the server has new production values (new `SECRET_KEY` and passwords) and is never
copied to GitHub.

## Tests

```
python -m pytest
```

## Decisions

- OCR is used only for scanned pages (pages with almost no text).
- A file is skipped when its sha256 hash did not change.
- The search filters by role, so an employee never gets HR-only chunks.
- Qdrant replaced Chroma so the vector store runs as its own service.
- The LLM can only use 2 fixed SQL tools, with a read-only database user.
- Task 4 compares the search with and without the reranker.

How each file works is explained in `HOW_IT_WORKS.md`.
