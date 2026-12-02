import os

from celery import Celery
from dotenv import load_dotenv

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
SYNC_EVERY_MINUTES = int(os.getenv("SYNC_EVERY_MINUTES", "60"))

celery_app = Celery("acme_ingestion", broker=REDIS_URL, backend=REDIS_URL, include=["ingestion.tasks"])
celery_app.conf.update(
    task_track_started=True,
    result_expires=3600,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "sync-documents": {"task": "ingest_documents", "schedule": SYNC_EVERY_MINUTES * 60},
    },
)
