import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from assistant import router
from evaluation import client_summary, experiment_log, failure_analysis, ragas_eval
from ingestion.loaders import load_document
from tests.helpers import needs_ocr

chat_calls = []


def fake_chat(messages, tools=None):
    chat_calls.append(messages[-1]["content"])
    question = messages[-1]["content"]
    if any(word in question for word in ["bereavement", "bonus", "dog"]):
        return SimpleNamespace(content="I don't know.", tool_calls=None)
    return SimpleNamespace(content=f"Answer to: {question}", tool_calls=None)


class FakeMetric:
    def __init__(self, name):
        self.name = name

    async def ascore(self, **inputs):
        contexts = inputs.get("retrieved_contexts", [])
        if self.name == "context_precision":
            useful = [text for text in contexts if not text.startswith(("Leave Balances.", "Leave Requests."))]
            return SimpleNamespace(value=len(useful) / len(contexts))
        if self.name == "context_recall":
            words = set(inputs["reference"].lower().split())
            found = set(" ".join(contexts).lower().split())
            return SimpleNamespace(value=len(words & found) / len(words))
        if self.name == "faithfulness":
            return SimpleNamespace(value=0.9)
        return SimpleNamespace(value=float("nan") if "E017" in inputs["user_input"] else 0.8)


def fake_metrics():
    return {name: FakeMetric(name) for name in ragas_eval.METRICS}


@pytest.fixture
def evaluation(indexed, tmp_path, monkeypatch):
    chat_calls.clear()
    monkeypatch.setattr(router, "chat", fake_chat)
    monkeypatch.setattr(ragas_eval, "make_metrics", fake_metrics)
    monkeypatch.setattr(ragas_eval, "RESULTS_FOLDER", tmp_path / "ragas")
    monkeypatch.setattr(experiment_log, "LOG_FILE", tmp_path / "experiment_log.md")
    for module in [experiment_log, failure_analysis, client_summary]:
        monkeypatch.setattr(module, "FIX_FILE", tmp_path / "failure_analysis.json")
    monkeypatch.setattr(failure_analysis, "RESULTS_FILE", tmp_path / "failure_analysis.md")
    monkeypatch.setattr(client_summary, "SUMMARY_FILE", tmp_path / "client_summary.md")
    return tmp_path


def test_golden_dataset_has_15_questions_and_3_unanswerable():
    items = ragas_eval.load_golden()
    assert len(items) == 15
    assert len({item["id"] for item in items}) == 15
    unanswerable = [item for item in items if not ragas_eval.is_answerable(item)]
    assert len(unanswerable) == 3
    assert all(item["ground_truth"] == "I don't know" for item in unanswerable)
    assert len({item["source"] for item in items if ragas_eval.is_answerable(item)}) == 5


@needs_ocr
def test_every_answer_is_in_its_source_document():
    for item in ragas_eval.load_golden():
        if not ragas_eval.is_answerable(item):
            continue
        pages = {page["page_or_section"]: " ".join(page["text"].split())
                 for page in load_document(f"data/{item['source']}")}
        assert item["evidence"] in pages[item["page_or_section"]], item["id"]


@pytest.mark.parametrize("text, expected", [("I don't know.", True), ("I don’t know", True),
                                            ("I don't know the bonus, but it is 5%.", False)])
def test_said_i_dont_know(text, expected):
    assert ragas_eval.said_i_dont_know(text) is expected


def test_score_row_handles_unanswerable_no_contexts_and_nan():
    metrics = fake_metrics()
    unanswerable = {"question": "Dog?", "answer": "I don't know.", "source": "none", "contexts": []}
    assert asyncio.run(ragas_eval.score_row(metrics, unanswerable)) == {"said_i_dont_know": True}

    empty = {"question": "Q", "answer": "I don't know.", "ground_truth": "x", "source": "a.pdf", "contexts": []}
    scores = asyncio.run(ragas_eval.score_row(metrics, empty))
    assert scores["faithfulness"] == scores["context_precision"] == scores["context_recall"] == 0.0

    nan_row = {"question": "E017 balance?", "answer": "16", "ground_truth": "16", "source": "a", "contexts": ["16"]}
    assert asyncio.run(ragas_eval.score_row(metrics, nan_row))["answer_relevancy"] is None


def test_a_daily_limit_error_stops_the_run():
    class LimitedMetric:
        async def ascore(self, **inputs):
            raise RuntimeError("Rate limit reached for model on tokens per day (TPD): Limit 200000")

    row = {"question": "Q", "answer": "A", "ground_truth": "G", "source": "a.pdf", "contexts": ["c"]}
    with pytest.raises(ragas_eval.DailyLimitReached):
        asyncio.run(ragas_eval.score_row({name: LimitedMetric() for name in ragas_eval.METRICS}, row))


def test_both_configs_are_scored_logged_and_resumed(evaluation, capsys):
    states = ragas_eval.main([])
    assert set(states) == {"A", "B"}
    assert len(chat_calls) == 30
    output = capsys.readouterr().out
    assert re.search(r"Config A: faithfulness \d\.\d\d, ctx precision \d\.\d\d", output)
    assert re.search(r"Config B: faithfulness \d\.\d\d, ctx precision \d\.\d\d", output)

    for state in states.values():
        assert state["summary"]["said_i_dont_know"] == 3
        assert state["summary"]["answerable"] == 12
        assert all(len(row["contexts"]) == 5 for row in state["rows"])
        assert not any("salary" in row["question"] and not row["contexts"] for row in state["rows"])

    log = (evaluation / "experiment_log.md").read_text(encoding="utf-8")
    assert "| Config A: Hybrid search, no reranker |" in log
    assert "| Config B: Hybrid search + reranker |" in log
    assert "## Decision" in log

    ragas_eval.main(["b"])
    assert len(chat_calls) == 30


def test_a_daily_limit_keeps_the_finished_answers(evaluation, monkeypatch):
    def limited_chat(messages, tools=None):
        if len(chat_calls) == 4:
            raise RuntimeError("Rate limit reached: tokens per day (TPD)")
        return fake_chat(messages, tools)

    monkeypatch.setattr(router, "chat", limited_chat)
    assert ragas_eval.main(["A"]) is None
    saved = json.loads((evaluation / "ragas" / "config_A.json").read_text(encoding="utf-8"))
    assert len(saved["rows"]) == 4

    monkeypatch.setattr(router, "chat", fake_chat)
    state = ragas_eval.main(["A"])["A"]
    assert len(state["rows"]) == 15
    assert [row["id"] for row in state["rows"]][:5] == ["Q01", "Q02", "Q03", "Q04", "Q05"]


def make_row(source="leave_policy.pdf", sources=("leave_policy.pdf (page 2)",), **scores):
    return {"id": "Q", "question": "q", "source": source, "sources": list(sources), "scores": scores}


@pytest.mark.parametrize("row, failure", [
    (make_row(said_i_dont_know=False), "generation"),
    (make_row(sources=("employee_handbook.docx (Benefits)",), faithfulness=0.9, context_recall=0.0), "retrieval"),
    (make_row(faithfulness=0.9, context_recall=0.3), "retrieval"),
    (make_row(faithfulness=0.2, answer_relevancy=0.9, context_precision=1.0, context_recall=1.0), "generation"),
])
def test_classify_retrieval_or_generation(row, failure):
    assert failure_analysis.classify(row)[0] == failure


def test_failure_analysis_fixes_the_worst_questions(evaluation):
    assert failure_analysis.main() is None
    ragas_eval.main([])
    result = failure_analysis.main()

    assert len(result["questions"]) == 3
    assert result["fix_type"] in ("retrieval", "generation")
    assert all(question["failure"] in ("retrieval", "generation") for question in result["questions"])
    scores = [question["score_before"] for question in result["questions"]]
    assert scores == sorted(scores)
    assert "## The fix:" in (evaluation / "failure_analysis.md").read_text(encoding="utf-8")
    assert "| Fix on the 3 worst questions" in (evaluation / "experiment_log.md").read_text(encoding="utf-8")

    assert failure_analysis.main(["typo"]) is None
    forced = failure_analysis.main(["generation"])
    assert forced["fix_type"] == "generation"
    assert "stricter answer prompt" in (evaluation / "experiment_log.md").read_text(encoding="utf-8")


def test_client_summary_is_one_page(evaluation):
    assert client_summary.main() is None
    ragas_eval.main([])
    failure_analysis.main()
    client_summary.main()
    text = (evaluation / "client_summary.md").read_text(encoding="utf-8")
    assert "Faithfulness: can HR trust the answer?" in text
    assert "Context precision: does it read the right pages?" in text
    assert "3 weakest answers" in text
    assert len(text.split()) < 650
