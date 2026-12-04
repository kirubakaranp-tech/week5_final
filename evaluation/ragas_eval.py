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
os.environ["RAGAS_DO_NOT_TRACK"] = "true"

ROLE = "hr"
GOLDEN_FILE = Path("evaluation") / "golden_dataset.jsonl"
RESULTS_FOLDER = Path("results") / "ragas"
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "openai/gpt-oss-20b")
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CACHE_FOLDER = ".ragas_cache"
METRICS = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]


def search_without_reranker(question, role=None):
    return hybrid_search(question, 5, role=role)


def search_with_reranker(question, role=None):
    return hybrid_rerank_search(question, role=role)


CONFIGS = {
    "A": {
        "name": "Hybrid search, no reranker",
        "change": "Baseline: BM25 + vector search fused with RRF, the top 5 chunks go to the LLM",
        "search": search_without_reranker,
    },
    "B": {
        "name": "Hybrid search + reranker",
        "change": "Added the cross-encoder reranker: the hybrid top 20 is reranked and the best 5 go to the LLM",
        "search": search_with_reranker,
    },
}


def load_golden(path=GOLDEN_FILE):
    items = []
    with open(path, encoding="utf-8") as file:
        for line in file:
            if line.strip():
                items.append(json.loads(line))
    return items


def is_answerable(item):
    return item["source"] != "none"


def said_i_dont_know(text):
    text = text.replace("’", "'").strip().rstrip(".").lower()
    return text == "i don't know"


def is_daily_limit(error):
    return "per day" in str(error)


def state_file(name):
    return RESULTS_FOLDER / f"config_{name}.json"


def load_state(name):
    path = state_file(name)
    if path.exists():
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    return {"config": name, "name": CONFIGS[name]["name"], "change": CONFIGS[name]["change"],
            "judge": JUDGE_MODEL, "date": date.today().isoformat(), "rows": []}


def save_state(state):
    path = state_file(state["config"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(state, file, indent=2, ensure_ascii=False)


def answer_item(item, search, prompt=ANSWER_PROMPT):
    result = answer_question(item["question"], ROLE, route="rag", search=search, answer_prompt=prompt)
    return {"id": item["id"], "question": item["question"], "ground_truth": item["ground_truth"],
            "source": item["source"], "answer": result["answer"], "contexts": result["contexts"],
            "sources": result["sources"], "scores": None}


def make_metrics():
    from openai import OpenAI
    from ragas.cache import DiskCacheBackend
    from ragas.embeddings import HuggingFaceEmbeddings
    from ragas.llms import llm_factory
    from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

    client = OpenAI(max_retries=10)
    cache = DiskCacheBackend(CACHE_FOLDER)
    if "gpt-oss" in JUDGE_MODEL:
        judge = llm_factory(JUDGE_MODEL, client=client, cache=cache, max_tokens=4096, reasoning_effort="low")
    else:
        judge = llm_factory(JUDGE_MODEL, client=client, cache=cache, max_tokens=4096)
    embeddings = HuggingFaceEmbeddings(model=EMBEDDING_MODEL)
    return {
        "faithfulness": Faithfulness(llm=judge),
        "answer_relevancy": AnswerRelevancy(llm=judge, embeddings=embeddings, strictness=1),
        "context_precision": ContextPrecision(llm=judge),
        "context_recall": ContextRecall(llm=judge),
    }


def run_metric(metric, name, row):
    if name == "faithfulness":
        result = metric.score(user_input=row["question"], response=row["answer"], retrieved_contexts=row["contexts"])
    elif name == "answer_relevancy":
        result = metric.score(user_input=row["question"], response=row["answer"])
    else:
        result = metric.score(user_input=row["question"], reference=row["ground_truth"],
                              retrieved_contexts=row["contexts"])
    value = result.value
    if value is None or math.isnan(value):
        return None
    return round(float(value), 4)


def score_row(metrics, row):
    if row["source"] == "none":
        return {"said_i_dont_know": said_i_dont_know(row["answer"])}

    scores = {}
    for name in METRICS:
        if not row["contexts"] and name != "answer_relevancy":
            scores[name] = 0.0
            continue
        try:
            scores[name] = run_metric(metrics[name], name, row)
        except Exception as error:
            if is_daily_limit(error):
                raise
            scores[name] = None
            print(f"        {name} failed: {type(error).__name__}: {str(error)[:150]}")
    return scores


def needs_scoring(row):
    if row["scores"] is None:
        return True
    if row["source"] == "none":
        return False
    for name in METRICS:
        if row["scores"].get(name) is None:
            return True
    return False


def score_rows(rows, state=None):
    metrics = None
    for row in rows:
        if not needs_scoring(row):
            continue
        if metrics is None and row["source"] != "none":
            metrics = make_metrics()
        row["scores"] = score_row(metrics, row)
        if state is not None:
            save_state(state)
        print(f"  {row['id']} scored: {describe_scores(row['scores'])}")


def show(value):
    if value is None:
        return "n/a"
    return f"{value:.2f}"


def describe_scores(scores):
    if "said_i_dont_know" in scores:
        if scores["said_i_dont_know"]:
            return "said I don't know"
        return "answered, but should say I don't know"
    parts = []
    for name in METRICS:
        parts.append(f"{name} {show(scores.get(name))}")
    return " | ".join(parts)


def average(values):
    total = 0
    count = 0
    for value in values:
        if value is not None:
            total = total + value
            count = count + 1
    if count == 0:
        return None
    return round(total / count, 4)


def summarize(rows):
    answerable = []
    unanswerable = []
    for row in rows:
        if not row["scores"]:
            continue
        if row["source"] == "none":
            unanswerable.append(row)
        else:
            answerable.append(row)

    summary = {}
    for name in METRICS:
        values = []
        for row in answerable:
            values.append(row["scores"].get(name))
        summary[name] = average(values)

    said = 0
    for row in unanswerable:
        if row["scores"]["said_i_dont_know"]:
            said = said + 1
    summary["answerable"] = len(answerable)
    summary["unanswerable"] = len(unanswerable)
    summary["said_i_dont_know"] = said
    return summary


def is_complete(state, total):
    if len(state["rows"]) != total:
        return False
    for row in state["rows"]:
        if row["scores"] is None:
            return False
    return True


def run_config(name, items=None):
    if items is None:
        items = load_golden()
    config = CONFIGS[name]
    state = load_state(name)
    print(f"\nConfig {name}: {config['name']}")

    done = []
    for row in state["rows"]:
        done.append(row["id"])
    for item in items:
        if item["id"] in done:
            continue
        row = answer_item(item, config["search"])
        state["rows"].append(row)
        save_state(state)
        print(f"  {item['id']} {item['question']}\n        -> {row['answer']}")

    score_rows(state["rows"], state)
    state["summary"] = summarize(state["rows"])
    save_state(state)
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
            if row["scores"]["said_i_dont_know"]:
                mark = "correct: I don't know"
            else:
                mark = "wrong: should be I don't know"
            lines.append(f"| {row['id']} | {row['question']} | {answer} | {mark} | | | |")
        else:
            values = []
            for name in METRICS:
                values.append(show(row["scores"].get(name)))
            lines.append(f"| {row['id']} | {row['question']} | {answer} | {' | '.join(values)} |")

    path = RESULTS_FOLDER / f"config_{state['config']}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def headline(name, summary):
    return (f"Config {name}: faithfulness {show(summary['faithfulness'])}, "
            f"ctx precision {show(summary['context_precision'])}")


def main(arguments=None):
    from evaluation.experiment_log import write_experiment_log

    names = []
    for name in arguments or []:
        names.append(name.upper())
    if not names:
        names = ["A", "B"]
    for name in names:
        if name not in CONFIGS:
            print(f"Unknown config {name}. Use A or B.")
            return None

    items = load_golden()
    states = {}
    try:
        for name in names:
            states[name] = run_config(name, items)
    except Exception as error:
        if not is_daily_limit(error):
            raise
        print(f"\nStopped: the Groq daily limit is used up.\n{str(error)[:300]}")
        print("Everything finished so far is saved. Run the same command again later and it continues.")
        return None

    print()
    for name in states:
        summary = states[name]["summary"]
        print(headline(name, summary))
        print(f"          answer relevancy {show(summary['answer_relevancy'])}, "
              f"ctx recall {show(summary['context_recall'])}, "
              f"unanswerable -> I don't know {summary['said_i_dont_know']}/{summary['unanswerable']}")
    log = write_experiment_log()
    print(f"\nSaved {RESULTS_FOLDER}/config_*.json and .md, and {log}")
    return states


if __name__ == "__main__":
    main(sys.argv[1:])
