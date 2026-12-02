import json
from datetime import date
from pathlib import Path

from evaluation.experiment_log import FIX_FILE, best_config, finished_configs

SUMMARY_FILE = Path("results") / "client_summary.md"


def percent(value):
    return "n/a" if value is None else f"{round(value * 100)}%"


def out_of_10(value):
    return "n/a" if value is None else f"{round(value * 10)} out of 10"


def failure_lines():
    if not FIX_FILE.exists():
        return ["The analysis of the weakest questions has not been run yet."]
    fix = json.loads(FIX_FILE.read_text(encoding="utf-8"))
    kinds = [question["failure"] for question in fix["questions"]]
    retrieval = kinds.count("retrieval")
    lines = [f"We looked closely at the 3 weakest answers. {retrieval} came from finding the wrong pages "
             f"(retrieval) and {len(kinds) - retrieval} from how the answer was written (generation)."]
    fixed = ", ".join(fix["fixed"]) or "none of them"
    lines.append(f"We tried one fix ({fix['fix'].split(':')[0].lower()}) and re-tested those 3 questions: "
                 f"fixed {fixed}. The fix is {'now part of the assistant' if fix['kept'] else 'not used, because it did not help enough'}.")
    return lines


def build_summary(finished):
    best = best_config(finished)
    new, without, with_reranker = finished[best]["summary"], finished["A"]["summary"], finished["B"]["summary"]
    faithfulness = new["faithfulness"]
    precision = new["context_precision"]
    lines = [
        "# HR Assistant: answer quality summary", "",
        f"For: Acme Analytics HR leadership | Date: {date.today().strftime('%d %B %Y')}", "",
        "## In one paragraph", "",
        f"We tested the HR assistant with 15 typical employee questions whose correct answers we checked by hand "
        f"in your policies, handbook and leave data. With the setup we recommend, "
        f"**{out_of_10(faithfulness)} facts in its answers come straight from your documents** "
        f"(faithfulness {percent(faithfulness)}), and **{percent(precision)} of what it reads before answering "
        f"is the right material** (context precision). For the 3 questions your documents do not cover, it said "
        f"\"I don't know\" {new['said_i_dont_know']} out of {new['unanswerable']} times instead of guessing.", "",
        "## What the two numbers mean for you", "",
        "**Faithfulness: can HR trust the answer?** It measures how much of an answer is backed by your own "
        "documents. A faithful answer can be checked against the source shown under it. An unfaithful answer is "
        "a made-up rule, for example a wrong number of leave days, which leads to a wrong decision, an "
        f"employee complaint or a payroll correction. At {percent(faithfulness)}, roughly "
        f"{out_of_10(1 - faithfulness if faithfulness is not None else None)} facts still need care, so "
        "answers about pay and leave should be confirmed from the linked source before acting on them.", "",
        "**Context precision: does it read the right pages?** Before answering, the assistant pulls 5 passages "
        "from about 150 pieces of your documents and leave data. Context precision measures whether the useful "
        "passages are the ones at the top. High precision means less noise: fewer answers that mix up two "
        "policies, shorter and cheaper requests to the AI model, and faster replies.", "",
        "## What we compared", "",
        "| | Without reranker (A) | With reranker (B) |", "|---|---|---|",
        f"| Faithfulness | {percent(without['faithfulness'])} | {percent(with_reranker['faithfulness'])} |",
        f"| Context precision | {percent(without['context_precision'])} | "
        f"{percent(with_reranker['context_precision'])} |",
        f"| Context recall (finds everything needed) | {percent(without['context_recall'])} | "
        f"{percent(with_reranker['context_recall'])} |",
        f"| Says \"I don't know\" when it should | {without['said_i_dont_know']}/{without['unanswerable']} | "
        f"{with_reranker['said_i_dont_know']}/{with_reranker['unanswerable']} |", "",
        "The reranker reads each question together with each candidate passage and puts the best ones first, "
        "much like a colleague who skims 20 pages and hands over the 5 that matter.",
    ]
    if best == "B":
        lines.append("It adds a little time per question but gives the AI model better pages, so we recommend keeping it.")
    else:
        lines.append("On your documents it did not improve the results, so we recommend the simpler setup without it.")
    lines += ["", "## Where it is still weak", ""]
    lines += failure_lines()
    lines += [
        "", "## Recommendation", "",
        f"- Use the \"{finished[best]['name']}\" setup for an HR-team pilot, with the source shown under every answer.",
        "- Keep salary and other HR-only documents restricted by role; employees cannot retrieve them.",
        "- Re-run this 15-question test after every policy update, and grow it to 50 questions from real "
        "employee queries collected in the pilot.",
    ]
    return "\n".join(lines) + "\n"


def main():
    finished = finished_configs()
    if len(finished) < 2:
        print("Run python -m evaluation.ragas_eval first, so both configs are scored.")
        return None
    SUMMARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_FILE.write_text(build_summary(finished), encoding="utf-8")
    print(f"Saved {SUMMARY_FILE}")
    return SUMMARY_FILE


if __name__ == "__main__":
    main()
