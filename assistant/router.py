import json
import sys

from assistant.llm import chat
from config import load_config
from database.sql_tools import run_tool, tool_schemas
from search.indexes import allowed
from search.rerank import hybrid_rerank_search

ROUTES = ["rag", "sql", "both"]
MAX_TOOL_ROUNDS = 4
NO_ANSWER = "I don't know."

ROUTER_PROMPT = """Decide how to answer a question from an employee of Acme Analytics.

- rag: the question is about company rules, policies or the handbook, for example leave rules,
  salary revision rules, password rules or working hours.
- sql: the question is about data in the HR database: one employee's leave balance, or how many
  employees work in a department.
- both: the question needs a company rule AND data from the HR database.

Reply with exactly one word: rag, sql or both.

Question: {question}"""

ANSWER_PROMPT = """You are the HR assistant of Acme Analytics.
Answer only from the document context below and from the results of the database tools.
If they do not contain the answer, reply with exactly: I don't know.
Answer in one to three short sentences.

Document context:
{context}"""


def decide_route(question):
    reply = (chat([{"role": "user", "content": ROUTER_PROMPT.format(question=question)}]).content or "").strip().lower()
    for route in ROUTES:
        if reply.startswith(route):
            return route
    return "both"


def describe_call(name, arguments_text):
    try:
        values = json.loads(arguments_text or "{}").values()
    except (json.JSONDecodeError, AttributeError):
        values = []
    return f"{name}({', '.join(str(value) for value in values)})"


def check_role(role):
    roles = load_config()["roles"]
    if role not in roles:
        raise ValueError(f"Unknown role {role!r}. Use one of {roles}.")


def answer_question(question, role, route=None, search=None, answer_prompt=ANSWER_PROMPT):
    check_role(role)
    route = route or decide_route(question)
    search = search or hybrid_rerank_search
    result = {"question": question, "role": role, "route": route, "answer": NO_ANSWER, "sources": [],
              "contexts": [], "tool_calls": []}

    chunks = []
    if route in ("rag", "both"):
        chunks = [chunk for chunk in search(question, role=role) if allowed(chunk, role)]
    result["contexts"] = [chunk["text"] for chunk in chunks]
    for chunk in chunks:
        source = f"{chunk['source']} ({chunk['page_or_section']})"
        if source not in result["sources"]:
            result["sources"].append(source)

    tools = tool_schemas(role) if route in ("sql", "both") else []
    if not chunks and not tools:
        return result

    context = "\n\n".join(f"[{chunk['source']} ({chunk['page_or_section']})]\n{chunk['text']}" for chunk in chunks)
    messages = [
        {"role": "system", "content": answer_prompt.format(context=context or "(none)")},
        {"role": "user", "content": question},
    ]
    for _ in range(MAX_TOOL_ROUNDS):
        message = chat(messages, tools or None)
        if not message.tool_calls:
            result["answer"] = " ".join((message.content or "").split()) or NO_ANSWER
            return result

        messages.append({
            "role": "assistant",
            "content": message.content or "",
            "tool_calls": [
                {"id": call.id, "type": "function",
                 "function": {"name": call.function.name, "arguments": call.function.arguments}}
                for call in message.tool_calls
            ],
        })
        for call in message.tool_calls:
            output = run_tool(call.function.name, call.function.arguments, role)
            call_text = describe_call(call.function.name, call.function.arguments)
            result["tool_calls"].append(call_text)
            if "error" not in output:
                result["sources"].append(f"hr_db: {call_text}")
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(output, default=str)})

    result["answer"] = "Sorry, I could not finish the answer."
    return result


def main(arguments):
    if len(arguments) < 2:
        print('Usage: python -m assistant.router <role> "question"')
        return None
    result = answer_question(" ".join(arguments[1:]), arguments[0])
    print(f"Role: {result['role']} | Route: {result['route']}")
    print(f"Answer: {result['answer']}")
    print(f"Sources: {', '.join(result['sources']) or 'none'}")
    return result


if __name__ == "__main__":
    main(sys.argv[1:])
