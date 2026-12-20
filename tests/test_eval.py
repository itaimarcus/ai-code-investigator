import sys
from pathlib import Path

import pytest

from investigator.agent import build_agent, build_investigator, build_lead
from investigator.report import FileReference, InvestigationReport

EVALS = Path(__file__).resolve().parents[1] / "evaluations"
sys.path.insert(0, str(EVALS))

import run_eval


def test_parse_eval_args_defaults_to_investigator() -> None:
    args = run_eval.parse_eval_args([])
    assert args.architecture == "investigator"


def test_parse_eval_args_accepts_each_architecture() -> None:
    for name in ("investigator", "single", "lead"):
        args = run_eval.parse_eval_args(["--architecture", name])
        assert args.architecture == name


def test_parse_eval_args_rejects_unknown_architecture() -> None:
    with pytest.raises(SystemExit):
        run_eval.parse_eval_args(["--architecture", "repair"])


def test_choose_eval_agent_uses_production_builders() -> None:
    model = "test-model"
    assert choose_name("investigator") == build_investigator(model).name
    assert choose_name("single") == build_agent(model).name
    assert choose_name("lead") == build_lead(model).name


def choose_name(architecture: str) -> str:
    return run_eval.choose_eval_agent("test-model", architecture).name


def test_candidate_text_uses_summary_for_investigation_report() -> None:
    report = InvestigationReport(
        summary="Product is in products.py.",
        citations=[
            FileReference(path="inventory/products.py", start_line=5, end_line=8)
        ],
    )
    assert run_eval.candidate_text(report) == "Product is in products.py."


def test_candidate_text_uses_plain_string() -> None:
    assert run_eval.candidate_text("plain answer") == "plain answer"


def test_report_record_does_not_invent_citations_for_text() -> None:
    assert run_eval.report_record("plain answer") == {"text": "plain answer"}


def test_citation_score_skipped_for_plain_text() -> None:
    key = run_eval.load_answer_keys(run_eval.ANSWER_KEY_PATH)[0]
    assert run_eval.citation_score("plain answer", key) is None


def test_citation_score_runs_for_investigation_report() -> None:
    key = run_eval.load_answer_keys(run_eval.ANSWER_KEY_PATH)[0]
    report = InvestigationReport(
        summary="Product is in products.py.",
        citations=[
            FileReference(path="inventory/products.py", start_line=5, end_line=8),
            FileReference(path="inventory/pricing.py", start_line=1, end_line=1),
            FileReference(path="inventory/orders.py", start_line=1, end_line=1),
            FileReference(path="tests/test_pricing.py", start_line=1, end_line=1),
        ],
    )
    score = run_eval.citation_score(report, key)
    assert score is not None
    assert score.passed
