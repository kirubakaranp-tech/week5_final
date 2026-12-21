import os
import time

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL = os.getenv("OPENAI_MODEL", "openai/gpt-oss-120b")
CHECK_EVERY_SECONDS = 60
last_check = 0
last_status = "ok"


def chat(messages, tools=None):
    client = OpenAI(max_retries=5)
    if tools:
        response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools, temperature=0)
    else:
        response = client.chat.completions.create(model=MODEL, messages=messages, temperature=0)
    return response.choices[0].message


def llm_status():
    global last_check, last_status
    if time.time() - last_check > CHECK_EVERY_SECONDS:
        try:
            OpenAI(max_retries=0, timeout=5).models.list()
            last_status = "ok"
        except Exception:
            last_status = "down"
        last_check = time.time()
    return last_status
