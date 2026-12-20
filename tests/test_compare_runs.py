import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

EVALS = Path(__file__).resolve().parents[1] / "evaluations"
sys.path.insert(0, str(EVALS))

import compare_runs

QUESTION = "Where is the Product class defined, and which files reference it?"
CITATIONS = [{"path": "inventory/products.py", "line": 5}]
FACTS = ["The Product class is defined in inventory/products.py."]


def _case(
    *,
    evaluation: dict | None = None,
    answer_evaluation: dict | None = None,
    expected_facts: list[str] | None = FACTS,
    tool_calls: int = 4,
) -> dict:
    record = {
        "question": QUESTION,
        "expected_citations": CITATIONS,
        "metrics": {
            "requests": 3,
            "tool_calls": tool_calls,
            "input_tokens": 100,
            "output_tokens": 20,
            "latency_seconds": 1.5,
            "estimated_cost_usd": 0.001,
        },
    }
    if expected_facts is not None:
        record["expected_facts"] = expected_facts
    if evaluation is not None:
        record["evaluation"] = evaluation
    if answer_evaluation is not None:
        record["answer_evaluation"] = answer_evaluation
    return record


def _run(
    architecture: str,
    *,
    evaluation: dict | None = None,
    answer_evaluation: dict | None = None,
    expected_facts: list[str] | None = FACTS,
    tool_calls: int = 4,
    summary: dict | None = None,
) -> dict:
    case = _case(
        evaluation=evaluation,
        answer_evaluation=answer_evaluation,
        expected_facts=expected_facts,
        tool_calls=tool_calls,
    )
    payload = {
        "architecture": architecture,
        "agent": {
            "investigator": "Investigator",
            "single": "Code Investigator",
            "lead": "Lead",
        }[architecture],
        "cases": [case],
        "summary": summary
        or {
            "cases": 1,
            "passed": None if evaluation is None else evaluation["passed"],
            "failed": None if evaluation is None else 0 if evaluation["passed"] else 1,
            "pass_rate": None
            if evaluation is None
            else 1.0
            if evaluation["passed"]
            else 0.0,
            "citation_pass_rate": None
            if evaluation is None
            else 1.0
            if evaluation["passed"]
            else 0.0,
            "answer_pass_rate": None
            if answer_evaluation is None
            else 1.0
            if answer_evaluation["passed"]
            else 0.0,
            "answer_passed": None
            if answer_evaluation is None
            else 1
            if answer_evaluation["passed"]
            else 0,
        },
    }
    return payload


def test_architecture_of_reads_field_and_agent_name() -> None:
    assert compare_runs.architecture_of({"architecture": "lead"}) == "lead"
    assert compare_runs.architecture_of({"agent": "Investigator"}) == "investigator"
    assert compare_runs.architecture_of({"agent": "Code Investigator"}) == "single"
    assert compare_runs.architecture_of({"agent": "Lead"}) == "lead"


def test_comparability_allows_missing_expected_facts_on_one_side() -> None:
    first = _run(
        "investigator",
        evaluation={"passed": True, "failed": []},
        expected_facts=None,
    )
    second = _run(
        "single",
        answer_evaluation={"passed": True, "reason": "ok"},
    )
    assert compare_runs.comparability_problems(first, second) == []


def test_comparability_rejects_different_expected_facts() -> None:
    first = _run("investigator", expected_facts=["A"])
    second = _run("investigator", expected_facts=["B"])
    problems = compare_runs.comparability_problems(first, second)
    assert any("Expected facts differ" in item for item in problems)


def test_metric_specs_omit_tool_calls_when_architectures_differ() -> None:
    labels = [
        name for name, _kind in compare_runs.metric_specs(include_tool_calls=False)
    ]
    assert "tool_calls" not in labels
    labels = [
        name for name, _kind in compare_runs.metric_specs(include_tool_calls=True)
    ]
    assert "tool_calls" in labels


def test_compare_output_keeps_citation_and_answer_on_separate_rows() -> None:
    first = _run(
        "investigator",
        evaluation={"passed": True, "failed": []},
        answer_evaluation={"passed": True, "reason": "facts present"},
        tool_calls=4,
    )
    second = _run(
        "single",
        answer_evaluation={"passed": False, "reason": "missing fact"},
        tool_calls=1,
    )
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        compare_runs.print_aggregates(
            first, second, show_diff=True, include_tool_calls=False
        )
        compare_runs.print_cases(
            first, second, show_diff=True, include_tool_calls=False
        )
    text = buffer.getvalue()
    assert "citation_pass_rate" in text
    assert "answer_pass_rate" in text
    assert "\ncitation " in text or "citation              " in text
    assert "\nanswer " in text or "answer                " in text
    assert "tool_calls" not in text
    assert "pass_rate" in text
    # The generic citation-era pass_rate column is not reused as a mixed quality row.
    lines = text.splitlines()
    labeled = [line for line in lines if line.startswith("pass_rate")]
    assert labeled == []


def test_same_architecture_still_prints_tool_calls() -> None:
    first = _run(
        "single", answer_evaluation={"passed": True, "reason": "ok"}, tool_calls=7
    )
    second = _run(
        "single", answer_evaluation={"passed": True, "reason": "ok"}, tool_calls=5
    )
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        compare_runs.print_aggregates(
            first, second, show_diff=True, include_tool_calls=True
        )
    assert "tool_calls" in buffer.getvalue()
