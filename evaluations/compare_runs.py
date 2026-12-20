"""Compare two evaluation result JSON files. Does not call the model."""

import argparse
import json
from pathlib import Path


def load_result(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"Not a file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def citation_requirements(case: dict) -> tuple:
    checks = []
    for row in case.get("expected_citations", []):
        checks.append((row.get("path"), row.get("line")))
    return tuple(sorted(checks))


def questions_by_text(run: dict) -> dict[str, dict]:
    by_question: dict[str, dict] = {}
    duplicates: list[str] = []
    for case in run.get("cases", []):
        question = case["question"]
        if question in by_question:
            duplicates.append(question)
        by_question[question] = case
    if duplicates:
        raise SystemExit(
            "Duplicate questions in a result file; cannot match cases by question: "
            + "; ".join(duplicates)
        )
    return by_question


def comparability_problems(first: dict, second: dict) -> list[str]:
    first_cases = questions_by_text(first)
    second_cases = questions_by_text(second)
    problems: list[str] = []
    only_first = sorted(set(first_cases) - set(second_cases))
    only_second = sorted(set(second_cases) - set(first_cases))
    if only_first:
        problems.append("Only in first run: " + "; ".join(only_first))
    if only_second:
        problems.append("Only in second run: " + "; ".join(only_second))
    for question in sorted(set(first_cases) & set(second_cases)):
        left = citation_requirements(first_cases[question])
        right = citation_requirements(second_cases[question])
        if left != right:
            problems.append(f"Expected citations differ for: {question}")
    return problems


def case_metrics(case: dict) -> dict:
    return case.get("metrics") or {}


def sum_metric(run: dict, name: str) -> int | float:
    total = 0
    for case in run.get("cases", []):
        total += case_metrics(case).get(name, 0)
    return total


def sum_cost(run: dict) -> float | None:
    total = 0.0
    for case in run.get("cases", []):
        cost = case_metrics(case).get("estimated_cost_usd")
        if cost is None:
            return None
        total += cost
    return total


def pass_rate(run: dict) -> float | None:
    summary = run.get("summary") or {}
    if "pass_rate" in summary:
        return summary["pass_rate"]
    cases = summary.get("cases")
    passed = summary.get("passed")
    if cases:
        return passed / cases
    return None


def format_value(value: object, kind: str) -> str:
    if value is None:
        return "n/a"
    if kind == "rate":
        return f"{value:.1%}"
    if kind == "cost":
        return f"{value:.6g}"
    if kind == "latency":
        return f"{value:.3f}"
    if kind == "bool":
        return "pass" if value else "fail"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def format_abs(delta: float | None, kind: str) -> str:
    if delta is None:
        return "n/a"
    sign = "+" if delta > 0 else ""
    if kind == "rate":
        return f"{sign}{delta:.1%}"
    if kind == "cost":
        return f"{sign}{delta:.6g}"
    if kind == "latency":
        return f"{sign}{delta:.3f}"
    if isinstance(delta, float) and not delta.is_integer():
        return f"{sign}{delta:.3f}"
    return f"{sign}{delta:g}"


def format_pct(old: float | None, new: float | None) -> str:
    if old is None or new is None:
        return "n/a"
    if old == 0:
        return "n/a" if new != 0 else "0%"
    change = (new - old) / old
    sign = "+" if change > 0 else ""
    return f"{sign}{change:.1%}"


def subtract(old: float | None, new: float | None) -> float | None:
    if old is None or new is None:
        return None
    return new - old


def print_row(
    label: str,
    first: object,
    second: object,
    kind: str,
    *,
    show_diff: bool,
) -> None:
    cells = [
        f"{label:<22}",
        f"{format_value(first, kind):>14}",
        f"{format_value(second, kind):>14}",
    ]
    if show_diff:
        old = first if isinstance(first, (int, float)) else None
        new = second if isinstance(second, (int, float)) else None
        if first is None or second is None:
            old, new = None, None
        cells.append(f"{format_abs(subtract(old, new), kind):>14}")
        cells.append(f"{format_pct(old, new):>10}")
    print(" ".join(cells))


def print_header(show_diff: bool) -> None:
    cells = [f"{'':<22}", f"{'first':>14}", f"{'second':>14}"]
    if show_diff:
        cells.append(f"{'Δ':>14}")
        cells.append(f"{'Δ%':>10}")
    print(" ".join(cells))


def print_config_block(title: str, path: Path, run: dict) -> None:
    print(title)
    print(f"  file: {path}")
    print(f"  timestamp: {run.get('timestamp', 'n/a')}")
    print(f"  model: {run.get('model', 'n/a')}")
    print(f"  agent: {run.get('agent', 'n/a')}")
    print(f"  dataset: {run.get('dataset', 'n/a')}")


def print_config(
    first_path: Path, first: dict, second_path: Path, second: dict
) -> None:
    print("Configuration")
    print_config_block("First", first_path, first)
    print()
    print_config_block("Second", second_path, second)
    print()


def aggregate_values(run: dict) -> dict[str, float | None]:
    summary = run.get("summary") or {}
    return {
        "cases": summary.get("cases", len(run.get("cases", []))),
        "passed": summary.get("passed"),
        "failed": summary.get("failed"),
        "pass_rate": pass_rate(run),
        "requests": sum_metric(run, "requests"),
        "tool_calls": sum_metric(run, "tool_calls"),
        "input_tokens": sum_metric(run, "input_tokens"),
        "output_tokens": sum_metric(run, "output_tokens"),
        "latency": sum_metric(run, "latency_seconds"),
        "cost": sum_cost(run),
    }


def print_aggregates(first: dict, second: dict, *, show_diff: bool) -> None:
    print("Aggregate")
    print_header(show_diff)
    left = aggregate_values(first)
    right = aggregate_values(second)
    specs = [
        ("cases", "count"),
        ("passed", "count"),
        ("failed", "count"),
        ("pass_rate", "rate"),
        ("requests", "count"),
        ("tool_calls", "count"),
        ("input_tokens", "count"),
        ("output_tokens", "count"),
        ("latency", "latency"),
        ("cost", "cost"),
    ]
    for key, kind in specs:
        print_row(key, left[key], right[key], kind, show_diff=show_diff)
    print()


def print_cases(first: dict, second: dict, *, show_diff: bool) -> None:
    first_cases = questions_by_text(first)
    second_cases = questions_by_text(second)
    questions = list(first_cases)
    for question in questions:
        if question not in second_cases:
            continue
        left = first_cases[question]
        right = second_cases[question]
        print(f"Case: {question}")
        print_header(show_diff)
        print_row(
            "result",
            left.get("evaluation", {}).get("passed"),
            right.get("evaluation", {}).get("passed"),
            "bool",
            show_diff=False,
        )
        left_metrics = case_metrics(left)
        right_metrics = case_metrics(right)
        specs = [
            ("requests", "count"),
            ("tool_calls", "count"),
            ("input_tokens", "count"),
            ("output_tokens", "count"),
            ("latency", "latency"),
            ("cost", "cost"),
        ]
        metric_names = {
            "latency": "latency_seconds",
            "cost": "estimated_cost_usd",
        }
        for label, kind in specs:
            name = metric_names.get(label, label)
            print_row(
                label,
                left_metrics.get(name),
                right_metrics.get(name),
                kind,
                show_diff=show_diff,
            )
        left_failed = left.get("evaluation", {}).get("failed") or []
        right_failed = right.get("evaluation", {}).get("failed") or []
        if left_failed:
            print(f"  first failed: {'; '.join(left_failed)}")
        if right_failed:
            print(f"  second failed: {'; '.join(right_failed)}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare two evaluation result JSON files without calling the model."
    )
    parser.add_argument("first", type=Path, help="First result JSON (baseline).")
    parser.add_argument("second", type=Path, help="Second result JSON.")
    args = parser.parse_args()

    first = load_result(args.first)
    second = load_result(args.second)

    print_config(args.first, first, args.second, second)

    problems = comparability_problems(first, second)
    comparable = not problems
    if not comparable:
        print("Warning: these runs are not comparable. Direct performance")
        print("comparisons are omitted.")
        for problem in problems:
            print(f"- {problem}")
        print()

    print_aggregates(first, second, show_diff=comparable)
    if comparable:
        print_cases(first, second, show_diff=True)


if __name__ == "__main__":
    main()
