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

METHOD_NAMES = ["BM25", "Vector", "Hybrid", "Hybrid + rerank"]


def run_method(method, question):
    if method == "BM25":
        return bm25_search(question, TOP_K)
    if method == "Vector":
        return vector_search(question, TOP_K)
    if method == "Hybrid":
        return hybrid_search(question, TOP_K)
    return hybrid_rerank_search(question)[:TOP_K]


def is_hit(results, source, must_contain):
    for chunk in results[:TOP_K]:
        if chunk["source"] == source and must_contain in chunk["text"]:
            return True
    return False


def yes_no(hit):
    if hit:
        return "Y"
    return "N"


def compare():
    rows = []
    totals = {}
    for method in METHOD_NAMES:
        totals[method] = 0

    for kind, question, source, must_contain in QUESTIONS:
        hits = {}
        for method in METHOD_NAMES:
            hits[method] = is_hit(run_method(method, question), source, must_contain)
            if hits[method]:
                totals[method] = totals[method] + 1
        rows.append((kind, question, hits))
    return rows, totals


def summary_line(totals):
    parts = []
    for method in METHOD_NAMES:
        parts.append(f"{method} {totals[method]}/{len(QUESTIONS)}")
    return "Hit rate @3: " + " | ".join(parts)


def write_report(rows, totals):
    lines = ["# Search comparison", "", f"Hit: the chunk with the answer is in the top {TOP_K} results.", "",
             "```", summary_line(totals), "```", "",
             "| Type | Question | " + " | ".join(METHOD_NAMES) + " |",
             "|---|---|---|---|---|---|"]
    for kind, question, hits in rows:
        marks = []
        for method in METHOD_NAMES:
            marks.append(yes_no(hits[method]))
        lines.append(f"| {kind} | {question} | " + " | ".join(marks) + " |")
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rows, totals = compare()
    for kind, question, hits in rows:
        marks = []
        for method in METHOD_NAMES:
            marks.append(f"{method}: {yes_no(hits[method])}")
        print(question)
        print("    " + "   ".join(marks))
    print()
    print(summary_line(totals))
    write_report(rows, totals)
    print(f"Saved {RESULTS_FILE}")
    return totals


if __name__ == "__main__":
    main()
