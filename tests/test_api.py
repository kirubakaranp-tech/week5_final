import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError

from api import auth, main
from ingestion import tasks
from tests.helpers import needs_ocr

auth.SECRET_KEY = "test-secret"
client = TestClient(main.app)


def headers(username):
    response = client.post("/login", data={"username": username, "password": username + "@123"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def all_up(monkeypatch):
    monkeypatch.setattr(main.vector_store, "count_chunks", lambda: 152)
    monkeypatch.setattr(main, "connect_readonly", lambda: FakeConnection())
    monkeypatch.setattr(main.redis.Redis, "from_url", lambda url, socket_connect_timeout: FakeRedis())
    monkeypatch.setattr(main, "llm_status", lambda: "ok")


class FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False

    def execute(self, query):
        return None


class FakeRedis:
    def ping(self):
        return True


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


def test_login():
    assert client.post("/login", data={"username": "asha", "password": "asha@123"}).status_code == 200
    assert client.post("/login", data={"username": "asha", "password": "wrong"}).status_code == 401


def test_ask_needs_a_token():
    assert client.post("/ask", json={"question": "hi"}).status_code == 401
    bad = {"Authorization": "Bearer bad.token"}
    assert client.post("/ask", json={"question": "hi"}, headers=bad).status_code == 401


def test_ask_uses_the_role_from_the_token(monkeypatch):
    calls = []

    def fake_answer(question, role):
        calls.append((question, role))
        return {"route": "rag", "answer": "30 days.", "sources": ["leave_policy.pdf (page 2)"]}

    monkeypatch.setattr(main, "answer_question", fake_answer)
    response = client.post("/ask", json={"question": "Carry forward?"}, headers=headers("ravi"))
    assert response.status_code == 200
    assert response.json()["answer"] == "30 days."
    assert calls == [("Carry forward?", "manager")]


def test_json_log_and_request_id(caplog):
    caplog.set_level("INFO", logger="hr_api")
    response = client.get("/ingest/task-1", headers=headers("asha"))
    line = json.loads(caplog.records[-1].getMessage())
    assert response.status_code == 403
    assert line["request_id"] == response.headers["X-Request-ID"]
    assert line["user_id"] == "asha"
    assert line["role"] == "employee"
    assert line["status"] == 403


def test_health_ok(monkeypatch):
    all_up(monkeypatch)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "llm": "ok", "qdrant": "ok", "redis": "ok"}


def test_health_503_when_the_database_is_down(monkeypatch):
    all_up(monkeypatch)

    def database_down():
        raise OSError("connection refused")

    monkeypatch.setattr(main, "connect_readonly", database_down)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "down", "db": "down", "llm": "ok", "qdrant": "ok", "redis": "ok"}


def test_post_ingest_only_queues_the_job(monkeypatch):
    queued = []

    def queue():
        queued.append("ingest_documents")
        return SimpleNamespace(id="task-123")

    monkeypatch.setattr(tasks.ingest_documents, "delay", queue)
    response = client.post("/ingest", headers=headers("meena"))
    assert response.status_code == 202
    assert response.json() == {"task_id": "task-123", "status": "QUEUED", "check_status": "/ingest/task-123"}
    assert queued == ["ingest_documents"]


def test_post_ingest_when_the_queue_is_down(monkeypatch):
    def broker_down():
        raise OperationalError("Error 111 connecting to localhost:6379")

    monkeypatch.setattr(tasks.ingest_documents, "delay", broker_down)
    response = client.post("/ingest", headers=headers("meena"))
    assert response.status_code == 503
    assert "Start Redis" in response.json()["detail"]


def test_status_of_a_finished_task(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("SUCCESS", {"summary": "4 unchanged -> skipped"}))
    assert client.get("/ingest/task-123", headers=headers("meena")).json() == {
        "task_id": "task-123", "status": "SUCCESS", "result": {"summary": "4 unchanged -> skipped"}}


def test_status_of_a_waiting_task(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("PENDING"))
    assert client.get("/ingest/task-123", headers=headers("meena")).json() == {"task_id": "task-123", "status": "PENDING"}


def test_status_of_a_failed_task(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("FAILURE", RuntimeError("Tesseract was not found")))
    assert client.get("/ingest/task-123", headers=headers("meena")).json()["error"] == "Tesseract was not found"


def test_status_when_redis_is_down(monkeypatch):
    monkeypatch.setattr(main, "AsyncResult", fake_async_result("redis down"))
    assert client.get("/ingest/task-123", headers=headers("meena")).status_code == 503


@needs_ocr
def test_the_celery_task_runs_the_ingestion(project, monkeypatch):
    real_ingest_all = tasks.ingest_all
    monkeypatch.setattr(tasks, "ingest_all", lambda: real_ingest_all(project))
    result = tasks.ingest_documents.apply().get()
    assert result["summary"] == "indexed 5 files, 152 chunks"


def test_health_503_when_the_llm_is_down(monkeypatch):
    all_up(monkeypatch)
    monkeypatch.setattr(main, "llm_status", lambda: "down")
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["llm"] == "down"
