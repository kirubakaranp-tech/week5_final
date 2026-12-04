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
    message = chat([{"role": "user", "content": ROUTER_PROMPT.format(question=question)}])
    reply = (message.content or "").strip().lower()
    for route in ROUTES:
        if reply.startswith(route):
            return route
    return "both"


def describe_call(name, arguments_text):
    try:
        arguments = json.loads(arguments_text or "{}")
    except json.JSONDecodeError:
        arguments = {}
    values = []
    if isinstance(arguments, dict):
        for value in arguments.values():
            values.append(str(value))
    return f"{name}({', '.join(values)})"


def check_role(role):
    roles = load_config()["roles"]
    if role not in roles:
        raise ValueError(f"Unknown role {role!r}. Use one of {roles}.")


def find_chunks(question, role, search):
    chunks = []
    for chunk in search(question, role=role):
        if allowed(chunk, role):
            chunks.append(chunk)
    return chunks


def build_context(chunks):
    parts = []
    for chunk in chunks:
        parts.append(f"[{chunk['source']} ({chunk['page_or_section']})]\n{chunk['text']}")
    if not parts:
        return "(none)"
    return "\n\n".join(parts)


def assistant_entry(message):
    calls = []
    for call in message.tool_calls:
        calls.append({
            "id": call.id,
            "type": "function",
            "function": {"name": call.function.name, "arguments": call.function.arguments},
        })
    return {"role": "assistant", "content": message.content or "", "tool_calls": calls}


def answer_question(question, role, route=None, search=None, answer_prompt=ANSWER_PROMPT):
    check_role(role)
    if route is None:
        route = decide_route(question)
    if search is None:
        search = hybrid_rerank_search
    result = {"question": question, "role": role, "route": route, "answer": NO_ANSWER, "sources": [],
              "contexts": [], "tool_calls": []}

    chunks = []
    if route == "rag" or route == "both":
        chunks = find_chunks(question, role, search)
    for chunk in chunks:
        result["contexts"].append(chunk["text"])
        source = f"{chunk['source']} ({chunk['page_or_section']})"
        if source not in result["sources"]:
            result["sources"].append(source)

    tools = []
    if route == "sql" or route == "both":
        tools = tool_schemas(role)
    if not chunks and not tools:
        return result

    messages = [
        {"role": "system", "content": answer_prompt.format(context=build_context(chunks))},
        {"role": "user", "content": question},
    ]
    for round_number in range(MAX_TOOL_ROUNDS):
        message = chat(messages, tools)
        if not message.tool_calls:
            answer = " ".join((message.content or "").split())
            result["answer"] = answer or NO_ANSWER
            return result

        messages.append(assistant_entry(message))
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
    sources = ", ".join(result["sources"]) or "none"
    print(f"Sources: {sources}")
    return result


if __name__ == "__main__":
    main(sys.argv[1:])
