import json
import logging
import time
import uuid

import redis
from celery.result import AsyncResult
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from kombu.exceptions import OperationalError
from pydantic import BaseModel
from redis.exceptions import ConnectionError as RedisConnectionError

from api import auth
from assistant.llm import llm_status
from assistant.router import answer_question
from database.sql_tools import connect_readonly
from ingestion import vector_store
from ingestion.celery_app import REDIS_URL, celery_app
from ingestion.tasks import ingest_documents

QUEUE_DOWN = "The task queue is not reachable. Start Redis and the Celery worker, then try again."

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("hr_api")
app = FastAPI(title="Acme Analytics HR assistant")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


class Question(BaseModel):
    question: str


@app.middleware("http")
async def log_request(request: Request, call_next):
    start = time.perf_counter()
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:8])
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    log.info(json.dumps({
        "request_id": request_id,
        "user_id": getattr(request.state, "user_id", None),
        "role": getattr(request.state, "role", None),
        "method": request.method,
        "path": request.url.path,
        "status": response.status_code,
        "duration_ms": round((time.perf_counter() - start) * 1000),
    }))
    return response


def get_current_user(request: Request, token: str = Depends(oauth2_scheme)):
    try:
        payload = auth.decode_token(token)
    except ValueError as error:
        raise HTTPException(status_code=401, detail=str(error), headers={"WWW-Authenticate": "Bearer"})
    username = payload.get("sub")
    if username not in auth.USERS:
        raise HTTPException(status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"})
    request.state.user_id = username
    request.state.role = auth.USERS[username]["role"]
    return {"username": username, "role": auth.USERS[username]["role"]}


def get_hr_user(user: dict = Depends(get_current_user)):
    if user["role"] != "hr":
        raise HTTPException(status_code=403, detail="Only the hr role can start the ingestion")
    return user


@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends()):
    user = auth.check_login(form.username, form.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Wrong username or password")
    return {"access_token": auth.create_access_token(form.username, user["role"]), "token_type": "bearer"}


@app.post("/ask")
def ask(body: Question, user: dict = Depends(get_current_user)):
    try:
        result = answer_question(body.question, user["role"])
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error))
    return {"question": body.question, "role": user["role"], "route": result["route"],
            "answer": result["answer"], "sources": result["sources"]}


@app.get("/health")
def health():
    result = {"status": "ok", "db": "ok", "llm": llm_status(), "qdrant": "ok", "redis": "ok"}
    try:
        vector_store.count_chunks()
    except Exception:
        result["qdrant"] = "down"
    try:
        with connect_readonly() as conn:
            conn.execute("SELECT 1")
    except Exception:
        result["db"] = "down"
    try:
        redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2).ping()
    except Exception:
        result["redis"] = "down"
    if "down" in result.values():
        result["status"] = "down"
        return JSONResponse(result, status_code=503)
    return result


@app.post("/ingest", status_code=202)
def queue_ingestion(user: dict = Depends(get_hr_user)):
    try:
        task = ingest_documents.delay()
    except OperationalError:
        raise HTTPException(status_code=503, detail=QUEUE_DOWN)
    return {"task_id": task.id, "status": "QUEUED", "check_status": f"/ingest/{task.id}"}


@app.get("/ingest/{task_id}")
def ingestion_status(task_id: str, user: dict = Depends(get_hr_user)):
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
