import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL = os.getenv("OPENAI_MODEL", "openai/gpt-oss-120b")


def chat(messages, tools=None):
    client = OpenAI(max_retries=5)
    if tools:
        response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools, temperature=0)
    else:
        response = client.chat.completions.create(model=MODEL, messages=messages, temperature=0)
    return response.choices[0].message
