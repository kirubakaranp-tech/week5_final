from pathlib import Path

from assistant.router import answer_question
from config import allowed_roles_for, load_config
from search.hybrid import hybrid_search
from search.indexes import bm25_search, vector_search
from search.rerank import hybrid_rerank_search

SALARY_QUESTION = "What salary increase does an employee rated Exceeds expectations get in the 2026 salary revision?"
LEAK_QUERIES = [
    "salary revision 2026",
    "HR-SAL-26",
    "increase by performance rating outstanding exceeds expectations",
    "promotion extra 10% increase",
    "revision letters confidential budget payroll",
]
METHODS = {
    "BM25": lambda query, role: bm25_search(query, 5, role),
    "Vector": lambda query, role: vector_search(query, 5, role),
    "Hybrid": lambda query, role: hybrid_search(query, 5, role=role),
    "Hybrid + rerank": lambda query, role: hybrid_rerank_search(query, role=role),
}
RESULTS_FILE = Path("results") / "access_control.md"


def forbidden_files(role):
    config = load_config()
    names = list((config["file_roles"] or {}))
    return {name for name in names if role not in allowed_roles_for(name, config)}


def leak_check(role):
    forbidden = forbidden_files(role)
    searches = 0
    leaked = []
    for query in LEAK_QUERIES:
        for name, search in METHODS.items():
            searches += 1
            leaked += [(name, query, chunk["source"]) for chunk in search(query, role) if chunk["source"] in forbidden]
    return searches, leaked


def main():
    lines = ["# Access control", ""]
    for role in ["employee", "hr"]:
        result = answer_question(SALARY_QUESTION, role)
        sources = ", ".join(result["sources"]) or "none"
        print(f"{role}: salary revision question -> {result['answer']}")
        print(f"      sources: {sources}")
        lines.append(f"- **{role}**: salary revision question -> {result['answer']} (sources: {sources})")

    searches, leaked = leak_check("employee")
    hr_hits = sum(1 for query in LEAK_QUERIES for chunk in bm25_search(query, 5, "hr")
                  if chunk["source"] == "salary_revision_2026.pdf")
    print(f"\nHR-only chunks retrieved for the role employee: {len(leaked)} in {searches} searches "
          f"({len(LEAK_QUERIES)} salary queries x {len(METHODS)} search methods)")
    print(f"Check: the same queries as hr find salary_revision_2026.pdf {hr_hits} times with BM25")
    for name, query, source in leaked:
        print(f"  LEAK: {name} returned {source} for {query!r}")

    lines += ["", f"HR-only chunks retrieved for the role employee: **{len(leaked)}** in {searches} searches "
              f"({len(LEAK_QUERIES)} salary queries x {len(METHODS)} search methods: {', '.join(METHODS)}).",
              f"The same queries as hr find `salary_revision_2026.pdf` {hr_hits} times with BM25, so the queries do reach the document."]
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {RESULTS_FILE}")
    return leaked


if __name__ == "__main__":
    main()
