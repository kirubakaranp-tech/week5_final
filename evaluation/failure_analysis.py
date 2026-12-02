import asyncio
import json
import sys
from datetime import date
from pathlib import Path

from evaluation import ragas_eval
from evaluation.experiment_log import FIX_FILE, best_config, finished_configs, write_experiment_log
from evaluation.ragas_eval import METRICS, DailyLimitReached, answer_item, load_golden, show, summarize
from search.rerank import hybrid_rerank_search

WORST_COUNT = 3
RECALL_LIMIT = 0.5
RESULTS_FILE = Path("results") / "failure_analysis.md"

FIXED_PROMPT = """You are the HR assistant of Acme Analytics.
Answer only from the document context below.
- Answer every part of the question.
- Copy numbers, days, percentages and names exactly as they are written in the context.
- When the answer needs two facts from the context, give both and the result.
- If the context does not state the answer directly, reply with exactly: I don't know.
  Do not answer from a rule about something similar.
Answer in one to three short sentences.

Document context:
{context}"""

FIXES = {
    "retrieval": {
        "text": "Retrieval fix: rerank the hybrid top 30 and send the best 8 chunks to the LLM instead of 5",
        "search": lambda question, role: hybrid_rerank_search(question, keep=8, retrieve=30, role=role),
        "prompt": ragas_eval.ANSWER_PROMPT,
    },
    "generation": {
        "text": "Generation fix: a stricter answer prompt (answer every part, copy numbers exactly, "
                "I don't know when the context does not state it)",
        "search": None,
        "prompt": FIXED_PROMPT,
    },
}


def question_score(scores):
    if "said_i_dont_know" in scores:
        return 1.0 if scores["said_i_dont_know"] else 0.0
    values = [scores[name] for name in METRICS if scores.get(name) is not None]
    return sum(values) / len(values) if values else 0.0


def classify(row):
    scores = row["scores"]
    if "said_i_dont_know" in scores:
        return ("generation", "The documents do not contain the answer, but the LLM answered anyway "
                              "instead of saying I don't know.")
    found = any(source.startswith(row["source"]) for source in row["sources"])
    recall = scores.get("context_recall")
    if not found:
        return ("retrieval", f"{row['source']} was not in the chunks given to the LLM, so it could not answer.")
    if recall is not None and recall < RECALL_LIMIT:
        return ("retrieval", f"Context recall is {show(recall)}: the retrieved chunks hold only part of the "
                             "facts the answer needs.")
    answer_metrics = [name for name in ["faithfulness", "answer_relevancy"] if scores.get(name) is not None]
    weakest = min(answer_metrics, key=lambda name: scores[name], default="faithfulness")
    return ("generation", f"The right chunk was retrieved (context recall {show(recall)}), but the answer is weak "
                          f"on {weakest.replace('_', ' ')} ({show(scores.get(weakest))}).")


def worst_rows(rows, count=WORST_COUNT):
    return sorted(rows, key=lambda row: question_score(row["scores"]))[:count]


def apply_fix(worst, fix, config_search):
    items = {item["id"]: item for item in load_golden()}
    search = fix["search"] or config_search
    fixed = [answer_item(items[row["id"]], search, fix["prompt"]) for row in worst]
    asyncio.run(ragas_eval.score_rows(fixed, lambda: None))
    return fixed


def write_report(result):
    lines = ["# Failure analysis", "",
             f"The {WORST_COUNT} questions with the lowest average score in Config {result['config']}. "
             f"A question is a retrieval failure when its source was not retrieved or context recall is below "
             f"{RECALL_LIMIT}; otherwise the chunks were right and the failure is in generation.", "",
             "| ID | Question | Failure | Why | Score before | Answer before |", "|---|---|---|---|---|---|"]
    for question in result["questions"]:
        answer = " ".join(question["answer_before"].split()).replace("|", "/")
        lines.append(f"| {question['id']} | {question['question']} | {question['failure']} | {question['why']} | "
                     f"{question['score_before']:.2f} | {answer} |")
    lines += ["", f"## The fix: {result['fix']}", "",
              f"The worst question ({result['questions'][0]['id']}) is a "
              f"{result['questions'][0]['failure']} failure. The {result['fix_type']} fix was applied and the "
              "3 questions were run and scored again.", "",
              "| ID | Score before | Score after | Answer after |", "|---|---|---|---|"]
    for question in result["questions"]:
        answer = " ".join(question["answer_after"].split()).replace("|", "/")
        lines.append(f"| {question['id']} | {question['score_before']:.2f} | {question['score_after']:.2f} | "
                     f"{answer} |")
    verdict = "kept" if result["kept"] else "not kept"
    lines += ["", f"Fixed: {', '.join(result['fixed']) or 'none'}. The fix is {verdict}."]
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(arguments=None):
    finished = finished_configs()
    if len(finished) < len(ragas_eval.CONFIGS):
        print("Run python -m evaluation.ragas_eval first, so both configs are scored.")
        return None
    name = best_config(finished)
    worst = worst_rows(finished[name]["rows"])
    fix_type = arguments[0].lower() if arguments else classify(worst[0])[0]
    if fix_type not in FIXES:
        print(f"Unknown fix {fix_type}. Use one of {', '.join(FIXES)}.")
        return None
    fix = FIXES[fix_type]

    print(f"The {WORST_COUNT} worst questions in Config {name}:")
    for row in worst:
        failure, why = classify(row)
        print(f"  {row['id']} [{failure}] score {question_score(row['scores']):.2f}  {row['question']}\n        {why}")
    print(f"\nApplying the {fix_type} fix: {fix['text']}")
    try:
        fixed = apply_fix(worst, fix, ragas_eval.CONFIGS[name]["search"])
    except DailyLimitReached as error:
        print(f"\nStopped: the Groq daily limit is used up.\n{str(error)[:300]}\nRun it again later.")
        return None

    questions = []
    for before, after in zip(worst, fixed):
        failure, why = classify(before)
        questions.append({"id": before["id"], "question": before["question"], "failure": failure, "why": why,
                          "answer_before": before["answer"], "answer_after": after["answer"],
                          "score_before": round(question_score(before["scores"]), 4),
                          "score_after": round(question_score(after["scores"]), 4),
                          "scores_before": before["scores"], "scores_after": after["scores"]})
    total_before = sum(question["score_before"] for question in questions)
    total_after = sum(question["score_after"] for question in questions)
    result = {"config": name, "date": date.today().isoformat(), "fix_type": fix_type, "fix": fix["text"],
              "questions": questions, "before": summarize(worst), "after": summarize(fixed),
              "fixed": [q["id"] for q in questions if q["score_after"] >= q["score_before"] + 0.1],
              "kept": total_after > total_before}
    FIX_FILE.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(result)
    write_experiment_log()

    print()
    for question in questions:
        print(f"  {question['id']}: {question['score_before']:.2f} -> {question['score_after']:.2f}")
    print(f"Fixed: {', '.join(result['fixed']) or 'none'}. The fix is {'kept' if result['kept'] else 'not kept'}.")
    print(f"Saved {RESULTS_FILE}, {FIX_FILE} and the experiment log")
    return result


if __name__ == "__main__":
    main(sys.argv[1:])
