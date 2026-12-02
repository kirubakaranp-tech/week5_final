from types import SimpleNamespace

from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError

from api import main
from ingestion import tasks
from tests.helpers import needs_ocr

client = TestClient(main.app)


class FakeResult:
    def __init__(self, status, result=None):
        self._status = status
        self.result = result

    @property
    def status(self):
        if self._status == "redis down":
            raise RedisConnectionError("Connection refused")
        return self._status


def fake_async_result(status, result=None):
    return lambda task_id, app: FakeResult(status, result)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_post_ingest_only_queues_the_job(monkeypatch):
    queued = []

    def queue():
        queued.append("ingest_documents")
        return SimpleNamespace(id="task-123")

    monkeypatch.setattr(tasks.ingest_documents, "delay", queue)
    response = client.post("/ingest")
    assert response.status_code == 202
    assert response.json() == {"task_id": "task-123", "status": "QUEUED", "check_status": "/ingest/task-123"}
    assert queued == ["ingest_documents"]


def test_post_ingest_when_the_queue_is_down(monkeypatch):
    def broker_down():
        raise OperationalError("Error 111 connecting to localhost:6379")

    monkeypatch.setattr(tasks.ingest_documents, "delay", broker_down)
    response = client.post("/ingest")
    assert response.status_code == 503
    assert "Start Redis" in response.json()["detail"]


def test_status_of_a_finished_task(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("SUCCESS", {"summary": "4 unchanged -> skipped"}))
    assert client.get("/ingest/task-123").json() == {
        "task_id": "task-123", "status": "SUCCESS", "result": {"summary": "4 unchanged -> skipped"}}


def test_status_of_a_waiting_task(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("PENDING"))
    assert client.get("/ingest/task-123").json() == {"task_id": "task-123", "status": "PENDING"}


def test_status_of_a_failed_task(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("FAILURE", RuntimeError("Tesseract was not found")))
    assert client.get("/ingest/task-123").json()["error"] == "Tesseract was not found"


def test_status_when_redis_is_down(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("redis down"))
    assert client.get("/ingest/task-123").status_code == 503


@needs_ocr
def test_the_celery_task_runs_the_ingestion(project, monkeypatch):
    real_ingest_all = tasks.ingest_all
    monkeypatch.setattr(tasks, "ingest_all", lambda: real_ingest_all(project))
    result = tasks.ingest_documents.apply().get()
    assert result["summary"] == "indexed 4 files, 150 chunks"
