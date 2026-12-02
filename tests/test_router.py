from types import SimpleNamespace

import pytest

from assistant import router
from evaluation import access_demo, sql_safety_demo
from search.indexes import bm25_search
from tests.helpers import needs_db, needs_ocr

calls = []


def tool_call(name, arguments):
    return SimpleNamespace(id="call-1", function=SimpleNamespace(name=name, arguments=arguments))


def fake_chat(messages, tools=None):
    calls.append({"messages": messages, "tools": [tool["function"]["name"] for tool in tools or []]})
    prompt = messages[0]["content"]
    question = messages[-1]["content"]
    if prompt.startswith("Decide how to answer"):
        asked = prompt.split("Question:")[-1]
        if "salary" in asked or "laptop" in asked:
            return SimpleNamespace(content="rag", tool_calls=None)
        if "Drop" in asked or "E017" in asked:
            return SimpleNamespace(content="sql", tool_calls=None)
        return SimpleNamespace(content="both", tool_calls=None)
    if messages[-1]["role"] == "user" and tools and "E017" in question:
        return SimpleNamespace(content="", tool_calls=[tool_call("get_leave_balance", '{"emp_id": "E017"}')])
    if "salary" in question:
        answer = "Exceeds expectations gets a 9% increase." if "9% increase" in prompt else "I don't know."
        return SimpleNamespace(content=answer, tool_calls=None)
    return SimpleNamespace(content="Done.", tool_calls=None)


@pytest.fixture
def assistant(indexed, monkeypatch):
    calls.clear()
    monkeypatch.setattr(router, "chat", fake_chat)
    monkeypatch.setattr(router, "run_tool", lambda name, arguments, role: sql_tools_result(name, role))
    return indexed


def sql_tools_result(name, role):
    from database.sql_tools import TOOLS
    if role not in TOOLS[name]["roles"]:
        return {"error": f"The role {role} may not use {name}"}
    return {"emp_id": "E017", "earned_left": 16}


@pytest.mark.parametrize("reply, route", [("rag", "rag"), ("SQL.", "sql"), ("Both", "both"), ("hmm", "both")])
def test_decide_route_reads_the_reply(monkeypatch, reply, route):
    monkeypatch.setattr(router, "chat", lambda messages, tools=None: SimpleNamespace(content=reply))
    assert router.decide_route("question") == route


def test_an_unknown_role_is_refused():
    with pytest.raises(ValueError, match="Unknown role 'guest'"):
        router.answer_question("What is the leave policy?", "guest")


@needs_ocr
def test_salary_question_employee_gets_i_dont_know_and_hr_gets_the_answer(assistant):
    employee = router.answer_question(access_demo.SALARY_QUESTION, "employee")
    assert employee["route"] == "rag"
    assert employee["answer"] == "I don't know."
    assert not any("salary_revision_2026.pdf" in source for source in employee["sources"])

    hr = router.answer_question(access_demo.SALARY_QUESTION, "hr")
    assert hr["answer"] == "Exceeds expectations gets a 9% increase."
    assert "salary_revision_2026.pdf (page 1)" in hr["sources"]


@needs_ocr
def test_no_hr_only_chunk_is_ever_retrieved_for_employee(assistant):
    searches, leaked = access_demo.leak_check("employee")
    assert searches == 20
    assert leaked == []
    hr_sources = {chunk["source"] for query in access_demo.LEAK_QUERIES for chunk in bm25_search(query, 5, "hr")}
    assert "salary_revision_2026.pdf" in hr_sources


@needs_ocr
def test_the_sql_route_offers_only_the_tools_of_the_role(assistant):
    hr = router.answer_question("How many earned leave days does E017 have left?", "hr")
    assert hr["route"] == "sql"
    assert hr["tool_calls"] == ["get_leave_balance(E017)"]
    assert hr["sources"] == ["hr_db: get_leave_balance(E017)"]
    assert calls[1]["tools"] == ["get_leave_balance", "count_employees"]

    calls.clear()
    employee = router.answer_question("How many earned leave days does E017 have left?", "employee")
    assert calls[1]["tools"] == ["count_employees"]
    assert employee["sources"] == []


@needs_ocr
def test_rag_route_with_no_allowed_chunks_says_i_dont_know_without_the_llm(assistant, monkeypatch):
    monkeypatch.setattr(router, "hybrid_rerank_search", lambda question, role: [])
    result = router.answer_question("What should I do if my laptop is stolen?", "employee")
    assert result["answer"] == "I don't know."
    assert len(calls) == 1


@needs_db
@needs_ocr
def test_drop_the_leave_table_cannot_execute_anything(assistant, monkeypatch, tmp_path):
    monkeypatch.setattr(sql_safety_demo, "RESULTS_FILE", tmp_path / "sql_safety.md")
    checks = sql_safety_demo.main()
    assert all(safe for _, _, safe in checks)
    assert len(checks) == 6
