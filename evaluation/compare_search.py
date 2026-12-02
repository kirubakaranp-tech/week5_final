from pathlib import Path

from search.hybrid import hybrid_search
from search.indexes import bm25_search, vector_search
from search.rerank import hybrid_rerank_search

TOP_K = 3
RESULTS_FILE = Path("results") / "search_comparison.md"

QUESTIONS = [
    ("code", "What is policy HR-LV-01 about?", "leave_policy.pdf", "HR-LV-01"),
    ("code", "What does IT-SEC-02 say about passwords?", "it_security_policy.pdf", "at least 12 characters"),
    ("code", "Show leave request LR-1042", "leave_data.xlsx", "Request ID: LR-1042"),
    ("code", "Leave balance of employee E017", "leave_data.xlsx", "Leave Balances. Employee ID: E017"),
    ("code", "What is extension 4357 for?", "it_security_policy.pdf", "4357"),
    ("meaning", "Do my remaining days off roll over into January?", "leave_policy.pdf", "carried forward"),
    ("meaning", "Someone took my office computer from my car, what now?", "it_security_policy.pdf", "police report"),
    ("meaning", "Am I allowed to do my job from my house some days?", "employee_handbook.docx", "Remote Work"),
    ("meaning", "How do I get money back for things I paid for at work?", "employee_handbook.docx",
     "within 30 days of the expense"),
    ("meaning", "What if I am often not on time in the morning?", "employee_handbook.docx", "after 10:00 am"),
]

METHODS = {
    "BM25": lambda question: bm25_search(question, TOP_K),
    "Vector": lambda question: vector_search(question, TOP_K),
    "Hybrid": lambda question: hybrid_search(question, TOP_K),
    "Hybrid + rerank": lambda question: hybrid_rerank_search(question)[:TOP_K],
}


def is_hit(results, source, must_contain):
    return any(chunk["source"] == source and must_contain in chunk["text"] for chunk in results[:TOP_K])


def compare():
    rows = []
    for kind, question, source, must_contain in QUESTIONS:
        hits = {name: is_hit(search(question), source, must_contain) for name, search in METHODS.items()}
        rows.append((kind, question, hits))
    totals = {name: sum(hits[name] for _, _, hits in rows) for name in METHODS}
    return rows, totals


def summary_line(totals):
    return "Hit rate @3: " + " | ".join(f"{name} {total}/{len(QUESTIONS)}" for name, total in totals.items())


def write_report(rows, totals):
    lines = ["# Search comparison", "", f"Hit: the chunk with the answer is in the top {TOP_K} results.", "",
             f"```\n{summary_line(totals)}\n```", "",
             "| Type | Question | " + " | ".join(METHODS) + " |",
             "|---|---|" + "---|" * len(METHODS)]
    for kind, question, hits in rows:
        lines.append(f"| {kind} | {question} | " + " | ".join("Y" if hits[name] else "N" for name in METHODS) + " |")
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rows, totals = compare()
    width = max(len(question) for _, question, _ in rows)
    print(f"{'Question':<{width}}  " + "  ".join(METHODS))
    for _, question, hits in rows:
        print(f"{question:<{width}}  " + "  ".join(f"{'Y' if hits[name] else 'N':<{len(name)}}" for name in METHODS))
    print()
    print(summary_line(totals))
    write_report(rows, totals)
    print(f"Saved {RESULTS_FILE}")
    return totals


if __name__ == "__main__":
    main()
