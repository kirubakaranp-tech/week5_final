from pathlib import Path

from assistant.router import answer_question

ROLE = "hr"
RESULTS_FILE = Path("results") / "routing.md"

QUESTIONS = [
    ("How many days of earned leave can I carry forward to next year?", "rag"),
    ("What should I do if my company laptop is stolen?", "rag"),
    ("How many earned leave days does E017 have left?", "sql"),
    ("How many employees work in the Engineering department?", "sql"),
    ("E017 wants 10 days of earned leave. Does E017 have enough days left, and how many days in advance "
     "must earned leave be applied for?", "both"),
    ("How many employees work in Sales, and what is the notice period for grade G4?", "both"),
]


def clean(text):
    return text.replace("|", "/")


def main():
    results = []
    for question, expected in QUESTIONS:
        result = answer_question(question, ROLE)
        results.append((expected, result))
        print(f"[{result['route']:4}] (expected {expected}) {question}")
        print(f"       -> {result['answer']}")
        print(f"       sources: {', '.join(result['sources']) or 'none'}")

    correct = sum(1 for expected, result in results if result["route"] == expected)
    print(f"\nRoute as expected for {correct}/{len(results)} questions")

    lines = ["# Routing", "", f"Role: {ROLE}. Route as expected for {correct}/{len(results)} questions.", "",
             "| Question | Expected | Route chosen | Answer | Sources |", "|---|---|---|---|---|"]
    for expected, result in results:
        lines.append(f"| {clean(result['question'])} | {expected} | {result['route']} | {clean(result['answer'])} | "
                     f"{clean(', '.join(result['sources']) or 'none')} |")
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {RESULTS_FILE}")
    return results


if __name__ == "__main__":
    main()
