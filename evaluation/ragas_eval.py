import asyncio
import json
import math
import os
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from assistant.router import ANSWER_PROMPT, answer_question
from search.hybrid import hybrid_search
from search.rerank import hybrid_rerank_search

load_dotenv()
os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")

ROLE = "hr"
GOLDEN_FILE = Path("evaluation") / "golden_dataset.jsonl"
RESULTS_FOLDER = Path("results") / "ragas"
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "openai/gpt-oss-20b")
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CACHE_FOLDER = ".ragas_cache"
METRICS = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]

CONFIGS = {
    "A": {
        "name": "Hybrid search, no reranker",
        "change": "Baseline: BM25 + vector search fused with RRF, the top 5 chunks go to the LLM",
        "search": lambda question, role: hybrid_search(question, 5, role=role),
    },
    "B": {
        "name": "Hybrid search + reranker",
        "change": "Added the cross-encoder reranker: the hybrid top 20 is reranked and the best 5 go to the LLM",
        "search": lambda question, role: hybrid_rerank_search(question, role=role),
    },
}


class DailyLimitReached(Exception):
    pass


def load_golden(path=GOLDEN_FILE):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def is_answerable(item):
    return item["source"] != "none"


def said_i_dont_know(text):
    return text.replace("’", "'").strip().rstrip(".").lower() == "i don't know"


def check_daily_limit(error):
    if "per day" in str(error):
        raise DailyLimitReached(str(error)) from error


def state_file(name):
    return RESULTS_FOLDER / f"config_{name}.json"


def load_state(name):
    path = state_file(name)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    config = CONFIGS[name]
    return {"config": name, "name": config["name"], "change": config["change"], "judge": JUDGE_MODEL,
            "date": date.today().isoformat(), "rows": []}


def save_state(state, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def answer_item(item, search, prompt=ANSWER_PROMPT):
    try:
        result = answer_question(item["question"], ROLE, route="rag", search=search, answer_prompt=prompt)
    except Exception as error:
        check_daily_limit(error)
        raise
    return {"id": item["id"], "question": item["question"], "ground_truth": item["ground_truth"],
            "source": item["source"], "answer": result["answer"], "contexts": result["contexts"],
            "sources": result["sources"], "scores": None}


def make_metrics():
    from openai import AsyncOpenAI
    from ragas.cache import DiskCacheBackend
    from ragas.embeddings import HuggingFaceEmbeddings
    from ragas.llms import llm_factory
    from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

    options = {"max_tokens": 4096}
    if "gpt-oss" in JUDGE_MODEL:
        options["reasoning_effort"] = "low"
    llm = llm_factory(JUDGE_MODEL, client=AsyncOpenAI(max_retries=10), cache=DiskCacheBackend(CACHE_FOLDER), **options)
    embeddings = HuggingFaceEmbeddings(model=EMBEDDING_MODEL)
    return {
        "faithfulness": Faithfulness(llm=llm),
        "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=embeddings, strictness=1),
        "context_precision": ContextPrecision(llm=llm),
        "context_recall": ContextRecall(llm=llm),
    }


def needs_scoring(row):
    if row["scores"] is None:
        return True
    return row["source"] != "none" and any(row["scores"].get(name) is None for name in METRICS)


async def score_row(metrics, row):
    if row["source"] == "none":
        return {"said_i_dont_know": said_i_dont_know(row["answer"])}
    inputs = {
        "faithfulness": {"user_input": row["question"], "response": row["answer"], "retrieved_contexts": row["contexts"]},
        "answer_relevancy": {"user_input": row["question"], "response": row["answer"]},
        "context_precision": {"user_input": row["question"], "reference": row["ground_truth"],
                              "retrieved_contexts": row["contexts"]},
        "context_recall": {"user_input": row["question"], "reference": row["ground_truth"],
                           "retrieved_contexts": row["contexts"]},
    }
    scores = {}
    for name in METRICS:
        if not row["contexts"] and name != "answer_relevancy":
            scores[name] = 0.0
            continue
        try:
            value = (await metrics[name].ascore(**inputs[name])).value
            scores[name] = None if value is None or math.isnan(value) else round(float(value), 4)
        except Exception as error:
            check_daily_limit(error)
            scores[name] = None
            print(f"        {name} failed: {type(error).__name__}: {str(error)[:150]}")
    return scores


async def score_rows(rows, save):
    metrics = None
    for number, row in enumerate(rows, start=1):
        if not needs_scoring(row):
            continue
        if metrics is None and row["source"] != "none":
            metrics = make_metrics()
        row["scores"] = await score_row(metrics, row)
        save()
        print(f"  [{number}/{len(rows)}] {row['id']} scored: {describe_scores(row['scores'])}")


def describe_scores(scores):
    if "said_i_dont_know" in scores:
        return "said I don't know" if scores["said_i_dont_know"] else "answered, but should say I don't know"
    return " | ".join(f"{name} {show(scores.get(name))}" for name in METRICS)


def show(value):
    return "n/a" if value is None else f"{value:.2f}"


def average(values):
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 4) if values else None


def summarize(rows):
    answerable = [row for row in rows if row["source"] != "none" and row["scores"]]
    unanswerable = [row for row in rows if row["source"] == "none" and row["scores"]]
    summary = {name: average(row["scores"].get(name) for row in answerable) for name in METRICS}
    summary["answerable"] = len(answerable)
    summary["unanswerable"] = len(unanswerable)
    summary["said_i_dont_know"] = sum(1 for row in unanswerable if row["scores"]["said_i_dont_know"])
    return summary


def is_complete(state, total):
    rows = state["rows"]
    return len(rows) == total and not any(row["scores"] is None for row in rows)


def run_config(name, items=None):
    items = items or load_golden()
    config = CONFIGS[name]
    state = load_state(name)
    path = state_file(name)
    done = {row["id"] for row in state["rows"]}

    print(f"\nConfig {name}: {config['name']}")
    for number, item in enumerate(items, start=1):
        if item["id"] in done:
            continue
        state["rows"].append(answer_item(item, config["search"]))
        save_state(state, path)
        print(f"  [{number}/{len(items)}] {item['id']} {item['question']}\n        -> {state['rows'][-1]['answer']}")

    asyncio.run(score_rows(state["rows"], lambda: save_state(state, path)))
    state["summary"] = summarize(state["rows"])
    save_state(state, path)
    write_report(state)
    return state


def write_report(state):
    summary = state["summary"]
    lines = [f"# RAGAS: Config {state['config']} - {state['name']}", "",
             f"What changed: {state['change']}. Judge: {state['judge']}. Role: {ROLE}. Date: {state['date']}.", "",
             "| Faithfulness | Answer relevancy | Context precision | Context recall | Unanswerable -> I don't know |",
             "|---|---|---|---|---|",
             f"| {show(summary['faithfulness'])} | {show(summary['answer_relevancy'])} | "
             f"{show(summary['context_precision'])} | {show(summary['context_recall'])} | "
             f"{summary['said_i_dont_know']}/{summary['unanswerable']} |", "",
             f"Averages are over the {summary['answerable']} answerable questions.", "",
             "| ID | Question | Answer | Faithfulness | Answer relevancy | Context precision | Context recall |",
             "|---|---|---|---|---|---|---|"]
    for row in state["rows"]:
        answer = " ".join(row["answer"].split()).replace("|", "/")
        if "said_i_dont_know" in row["scores"]:
            mark = "correct: I don't know" if row["scores"]["said_i_dont_know"] else "wrong: should be I don't know"
            lines.append(f"| {row['id']} | {row['question']} | {answer} | {mark} | | | |")
        else:
            values = " | ".join(show(row["scores"].get(name)) for name in METRICS)
            lines.append(f"| {row['id']} | {row['question']} | {answer} | {values} |")
    path = RESULTS_FOLDER / f"config_{state['config']}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def headline(name, summary):
    return (f"Config {name}: faithfulness {show(summary['faithfulness'])}, "
            f"ctx precision {show(summary['context_precision'])}")


def main(arguments=None):
    from evaluation.experiment_log import write_experiment_log

    names = [name.upper() for name in (arguments or [])] or list(CONFIGS)
    for name in names:
        if name not in CONFIGS:
            print(f"Unknown config {name}. Use one of {', '.join(CONFIGS)}.")
            return None
    items = load_golden()
    states = {}
    try:
        for name in names:
            states[name] = run_config(name, items)
    except DailyLimitReached as error:
        print(f"\nStopped: the Groq daily limit is used up.\n{str(error)[:300]}")
        print("Everything finished so far is saved. Run the same command again later and it continues.")
        return None

    print()
    for name, state in states.items():
        summary = state["summary"]
        print(headline(name, summary))
        print(f"          answer relevancy {show(summary['answer_relevancy'])}, "
              f"ctx recall {show(summary['context_recall'])}, "
              f"unanswerable -> I don't know {summary['said_i_dont_know']}/{summary['unanswerable']}")
    log = write_experiment_log()
    print(f"\nSaved {RESULTS_FOLDER}/config_*.json and .md, and {log}")
    return states


if __name__ == "__main__":
    main(sys.argv[1:])
