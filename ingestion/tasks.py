from ingestion.celery_app import celery_app
from ingestion.ingest import ingest_all


@celery_app.task(name="ingest_documents")
def ingest_documents():
    return ingest_all()
