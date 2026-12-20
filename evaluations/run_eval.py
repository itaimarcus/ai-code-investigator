"""Run every inventory-app evaluation case without the interactive CLI."""

import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from agents import Runner

from investigator import repo
from investigator.agent import build_investigator
from investigator.cli import (
    load_runtime_env,
    project_env_path,
    require_env,
    user_env_path,
)
from investigator.metrics import RunMetrics, collect_metrics
from investigator.report import InvestigationReport
from investigator.score_report import (
    AnswerKey,
    ScoreResult,
    load_answer_keys,
    score_report,
)
from investigator.tools import RepoContext, start_run

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ANSWER_KEY_PATH = PROJECT_ROOT / "sample_answer_keys" / "inventory-app.json"
REPO_PATH = PROJECT_ROOT / "sample_repos" / "inventory-app"
RESULTS_DIR = PROJECT_ROOT / "evaluations" / "results"


def evaluate_case(
    agent,
    repo_path: Path,
    key: AnswerKey,
    model: str,
) -> tuple[InvestigationReport, ScoreResult, RunMetrics]:
    """Run one question on a fresh repository context and score the report."""
    context = RepoContext(
        source_root=repo_path,
        workspace_root=repo_path,
        allowed_files=set(repo.list_files(repo_path)),
    )
    start_run(context)
    start = time.perf_counter()
    result = Runner.run_sync(agent, key.question, context=context)
    latency_seconds = time.perf_counter() - start
    report = result.final_output
    if not isinstance(report, InvestigationReport):
        raise TypeError(
            f"Expected InvestigationReport, got {type(report).__name__}: {report!r}"
        )
    return (
        report,
        score_report(report, key),
        collect_metrics(result, model, latency_seconds),
    )


def print_case(
    key: AnswerKey,
    report: InvestigationReport,
    score: ScoreResult,
    metrics: RunMetrics,
) -> None:
    print("Question")
    print(key.question)
    print()
    print("Agent response")
    print(report.model_dump_json(indent=2))
    print()
    print("Evaluation")
    print(f"passed: {score.passed}")
    if score.failed:
        print("failed:")
        for item in score.failed:
            print(f"  {item}")
    print()
    print("--- Run metrics ---")
    print(json.dumps(asdict(metrics), indent=2))


def results_file(results_dir: Path, stamp: datetime) -> Path:
    """Return a new timestamped path. Does not overwrite an existing file."""
    results_dir.mkdir(parents=True, exist_ok=True)
    stem = stamp.strftime("%Y-%m-%d_%H-%M-%S")
    path = results_dir / f"{stem}.json"
    suffix = 1
    while path.exists():
        path = results_dir / f"{stem}-{suffix}.json"
        suffix += 1
    return path


def main() -> None:
    load_runtime_env(project_env_path(), user_env_path())
    require_env("OPENAI_API_KEY")
    model = require_env("OPENAI_MODEL")

    keys = load_answer_keys(ANSWER_KEY_PATH)
    agent = build_investigator(model)
    run_started = datetime.now(UTC)

    passed = 0
    case_records: list[dict] = []
    for index, key in enumerate(keys):
        if index:
            print()
        report, score, metrics = evaluate_case(agent, REPO_PATH, key, model)
        print_case(key, report, score, metrics)
        case_records.append(
            {
                "question": key.question,
                "expected_citations": [asdict(check) for check in key.must_cite],
                "report": report.model_dump(mode="json"),
                "evaluation": asdict(score),
                "metrics": asdict(metrics),
            }
        )
        if score.passed:
            passed += 1

    total = len(keys)
    failed = total - passed
    pass_rate = passed / total if total else None
    print()
    print("Summary")
    print(f"cases: {total}")
    print(f"passed: {passed}")
    print(f"failed: {failed}")
    if pass_rate is None:
        print("pass rate: n/a")
    else:
        print(f"pass rate: {pass_rate:.0%}")

    payload = {
        "timestamp": run_started.isoformat(timespec="seconds"),
        "model": model,
        "agent": agent.name,
        "dataset": str(ANSWER_KEY_PATH),
        "cases": case_records,
        "summary": {
            "cases": total,
            "passed": passed,
            "failed": failed,
            "pass_rate": pass_rate,
        },
    }
    output_path = results_file(RESULTS_DIR, run_started)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print()
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
