import json
from pathlib import Path

from evaluation.ragas_eval import CONFIGS, METRICS, is_complete, load_golden, load_state, show, state_file

LOG_FILE = Path("results") / "experiment_log.md"
FIX_FILE = Path("results") / "failure_analysis.json"


def finished_configs():
    total = len(load_golden())
    finished = {}
    for name in CONFIGS:
        if state_file(name).exists():
            state = load_state(name)
            if "summary" in state and is_complete(state, total):
                finished[name] = state
    return finished


def key_score(summary):
    values = [summary["faithfulness"] or 0, summary["context_precision"] or 0]
    return sum(values) / len(values)


def best_config(finished):
    return max(finished, key=lambda name: key_score(finished[name]["summary"]))


def change(before, after, name):
    if before[name] is None or after[name] is None:
        return "n/a"
    return f"{after[name] - before[name]:+.2f}"


def config_decision(name, finished):
    if name == "A":
        return "Baseline"
    if "A" not in finished:
        return "Waiting for Config A"
    a, b = finished["A"]["summary"], finished[name]["summary"]
    gains = (f"faithfulness {change(a, b, 'faithfulness')}, "
             f"ctx precision {change(a, b, 'context_precision')} vs A")
    if best_config(finished) == name:
        return f"Keep {name} ({gains})"
    return f"Keep A, the reranker did not help ({gains})"


def metric_cells(summary):
    return [show(summary[name]) for name in METRICS] + [f"{summary['said_i_dont_know']}/{summary['unanswerable']}"]


def write_experiment_log():
    finished = finished_configs()
    lines = ["# Experiment log", "",
             "Golden dataset: 15 questions (12 answerable, 3 not answerable), role hr. "
             "Metric averages are over the answerable questions.", "",
             "| Run | Date | What changed | Faithfulness | Answer relevancy | Context precision | Context recall | "
             "Unanswerable -> I don't know | Decision |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, state in finished.items():
        cells = metric_cells(state["summary"])
        lines.append(f"| Config {name}: {state['name']} | {state['date']} | {state['change']} | "
                     f"{' | '.join(cells)} | {config_decision(name, finished)} |")

    if FIX_FILE.exists():
        fix = json.loads(FIX_FILE.read_text(encoding="utf-8"))
        before, after = metric_cells(fix["before"]), metric_cells(fix["after"])
        cells = [f"{old} -> {new}" for old, new in zip(before, after)]
        verdict = "Keep the fix" if fix["kept"] else "Do not keep the fix"
        lines.append(f"| Fix on the 3 worst questions (Config {fix['config']}) | {fix['date']} | {fix['fix']} | "
                     f"{' | '.join(cells)} | {verdict} |")

    if len(finished) == len(CONFIGS):
        best = best_config(finished)
        lines += ["", "## Decision", "",
                  f"Config {best} ({finished[best]['name']}) is used from now on, because it has the higher "
                  "average of faithfulness and context precision. Those two matter most here: faithfulness says "
                  "whether HR can trust the answer, and context precision says whether the LLM reads the right "
                  "pages or noise."]
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return LOG_FILE


if __name__ == "__main__":
    print(f"Saved {write_experiment_log()}")
