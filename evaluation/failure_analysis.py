import json
import sys
from datetime import date
from pathlib import Path

from evaluation.experiment_log import FIX_FILE, best_config, finished_configs, write_experiment_log
from evaluation.ragas_eval import (ANSWER_PROMPT, CONFIGS, METRICS, answer_item, is_daily_limit, load_golden,
                                   score_rows, show, summarize)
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


def search_with_more_chunks(question, role=None):
    return hybrid_rerank_search(question, keep=8, retrieve=30, role=role)


FIXES = {
    "retrieval": {
        "text": "Retrieval fix: rerank the hybrid top 30 and send the best 8 chunks to the LLM instead of 5",
        "search": search_with_more_chunks,
        "prompt": ANSWER_PROMPT,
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
        if scores["said_i_dont_know"]:
            return 1.0
        return 0.0
    total = 0
    count = 0
    for name in METRICS:
        if scores.get(name) is not None:
            total = total + scores[name]
            count = count + 1
    if count == 0:
        return 0.0
    return total / count


def source_was_retrieved(row):
    for source in row["sources"]:
        if source.startswith(row["source"]):
            return True
    return False


def classify(row):
    scores = row["scores"]
    if "said_i_dont_know" in scores:
        return "generation", ("The documents do not contain the answer, but the LLM answered anyway "
                              "instead of saying I don't know.")

    recall = scores.get("context_recall")
    if not source_was_retrieved(row):
        return "retrieval", f"{row['source']} was not in the chunks given to the LLM, so it could not answer."
    if recall is not None and recall < RECALL_LIMIT:
        return "retrieval", (f"Context recall is {show(recall)}: the retrieved chunks hold only part of the "
                             "facts the answer needs.")

    weakest = "faithfulness"
    for name in ["faithfulness", "answer_relevancy"]:
        value = scores.get(name)
        if value is not None and (scores.get(weakest) is None or value < scores[weakest]):
            weakest = name
    return "generation", (f"The right chunk was retrieved (context recall {show(recall)}), but the answer is weak "
                          f"on {weakest.replace('_', ' ')} ({show(scores.get(weakest))}).")


def score_of_row(row):
    return question_score(row["scores"])


def worst_rows(rows, count=WORST_COUNT):
    ordered = sorted(rows, key=score_of_row)
    return ordered[:count]


def apply_fix(worst, fix, config_search):
    items = {}
    for item in load_golden():
        items[item["id"]] = item

    search = fix["search"]
    if search is None:
        search = config_search

    fixed = []
    for row in worst:
        fixed.append(answer_item(items[row["id"]], search, fix["prompt"]))
    score_rows(fixed)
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

    first = result["questions"][0]
    lines += ["", f"## The fix: {result['fix']}", "",
              f"The worst question ({first['id']}) is a {first['failure']} failure. The {result['fix_type']} fix "
              "was applied and the 3 questions were run and scored again.", "",
              "| ID | Score before | Score after | Answer after |", "|---|---|---|---|"]
    for question in result["questions"]:
        answer = " ".join(question["answer_after"].split()).replace("|", "/")
        lines.append(f"| {question['id']} | {question['score_before']:.2f} | {question['score_after']:.2f} | "
                     f"{answer} |")

    fixed = ", ".join(result["fixed"]) or "none"
    if result["kept"]:
        lines += ["", f"Fixed: {fixed}. The fix is kept."]
    else:
        lines += ["", f"Fixed: {fixed}. The fix is not kept."]
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(arguments=None):
    finished = finished_configs()
    if len(finished) < len(CONFIGS):
        print("Run python -m evaluation.ragas_eval first, so both configs are scored.")
        return None

    name = best_config(finished)
    worst = worst_rows(finished[name]["rows"])
    if arguments:
        fix_type = arguments[0].lower()
    else:
        fix_type = classify(worst[0])[0]
    if fix_type not in FIXES:
        print(f"Unknown fix {fix_type}. Use retrieval or generation.")
        return None
    fix = FIXES[fix_type]

    print(f"The {WORST_COUNT} worst questions in Config {name}:")
    for row in worst:
        failure, why = classify(row)
        print(f"  {row['id']} [{failure}] score {question_score(row['scores']):.2f}  {row['question']}")
        print(f"        {why}")

    print(f"\nApplying the {fix_type} fix: {fix['text']}")
    try:
        fixed = apply_fix(worst, fix, CONFIGS[name]["search"])
    except Exception as error:
        if not is_daily_limit(error):
            raise
        print(f"\nStopped: the Groq daily limit is used up.\n{str(error)[:300]}\nRun it again later.")
        return None

    questions = []
    total_before = 0
    total_after = 0
    fixed_ids = []
    for number in range(len(worst)):
        before = worst[number]
        after = fixed[number]
        failure, why = classify(before)
        score_before = round(question_score(before["scores"]), 4)
        score_after = round(question_score(after["scores"]), 4)
        total_before = total_before + score_before
        total_after = total_after + score_after
        if score_after >= score_before + 0.1:
            fixed_ids.append(before["id"])
        questions.append({"id": before["id"], "question": before["question"], "failure": failure, "why": why,
                          "answer_before": before["answer"], "answer_after": after["answer"],
                          "score_before": score_before, "score_after": score_after,
                          "scores_before": before["scores"], "scores_after": after["scores"]})

    result = {"config": name, "date": date.today().isoformat(), "fix_type": fix_type, "fix": fix["text"],
              "questions": questions, "before": summarize(worst), "after": summarize(fixed),
              "fixed": fixed_ids, "kept": total_after > total_before}
    with open(FIX_FILE, "w", encoding="utf-8") as file:
        json.dump(result, file, indent=2, ensure_ascii=False)
    write_report(result)
    write_experiment_log()

    print()
    for question in questions:
        print(f"  {question['id']}: {question['score_before']:.2f} -> {question['score_after']:.2f}")
    if result["kept"]:
        print(f"Fixed: {', '.join(fixed_ids) or 'none'}. The fix is kept.")
    else:
        print(f"Fixed: {', '.join(fixed_ids) or 'none'}. The fix is not kept.")
    print(f"Saved {RESULTS_FILE}, {FIX_FILE} and the experiment log")
    return result


if __name__ == "__main__":
    main(sys.argv[1:])
