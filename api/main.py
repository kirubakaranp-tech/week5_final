from celery.result import AsyncResult
from fastapi import FastAPI, HTTPException
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError

from ingestion.celery_app import celery_app
from ingestion.tasks import ingest_documents

QUEUE_DOWN = "The task queue is not reachable. Start Redis and the Celery worker, then try again."

app = FastAPI(title="Acme Analytics document ingestion")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ingest", status_code=202)
def queue_ingestion():
    try:
        task = ingest_documents.delay()
    except OperationalError:
        raise HTTPException(status_code=503, detail=QUEUE_DOWN)
    return {"task_id": task.id, "status": "QUEUED", "check_status": f"/ingest/{task.id}"}


@app.get("/ingest/{task_id}")
def ingestion_status(task_id: str):
    result = AsyncResult(task_id, app=celery_app)
    try:
        status = result.status
        response = {"task_id": task_id, "status": status}
        if status == "SUCCESS":
            response["result"] = result.result
        elif status == "FAILURE":
            response["error"] = str(result.result)
    except (OperationalError, RedisConnectionError):
        raise HTTPException(status_code=503, detail=QUEUE_DOWN)
    return response
