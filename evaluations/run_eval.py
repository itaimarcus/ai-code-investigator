"""Run every inventory-app evaluation case without the interactive CLI."""

import argparse
import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from agents import Runner
from answer_judge import JudgeVerdict, judge_answer

from investigator import repo
from investigator.agent import build_agent, build_investigator, build_lead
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
ARCHITECTURES = ("investigator", "single", "lead")


def parse_eval_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate code investigation without the interactive CLI."
    )
    parser.add_argument(
        "--architecture",
        choices=ARCHITECTURES,
        default="investigator",
        help="Agent to evaluate. investigator is the structured specialist.",
    )
    return parser.parse_args(argv)


def choose_eval_agent(model: str, architecture: str):
    if architecture == "single":
        return build_agent(model)
    if architecture == "lead":
        return build_lead(model)
    return build_investigator(model)


def candidate_text(output: object) -> str:
    if isinstance(output, InvestigationReport):
        return output.summary
    return str(output)


def report_record(output: object) -> dict:
    if isinstance(output, InvestigationReport):
        return output.model_dump(mode="json")
    return {"text": str(output)}


def citation_score(output: object, key: AnswerKey) -> ScoreResult | None:
    if not isinstance(output, InvestigationReport):
        return None
    return score_report(output, key)


def run_investigation(
    agent,
    repo_path: Path,
    question: str,
    model: str,
) -> tuple[object, RunMetrics]:
    context = RepoContext(
        source_root=repo_path,
        workspace_root=repo_path,
        allowed_files=set(repo.list_files(repo_path)),
    )
    start_run(context)
    start = time.perf_counter()
    result = Runner.run_sync(agent, question, context=context)
    latency_seconds = time.perf_counter() - start
    return result.final_output, collect_metrics(result, model, latency_seconds)


def print_agent_response(output: object) -> None:
    print("Agent response")
    if isinstance(output, InvestigationReport):
        print(output.model_dump_json(indent=2))
    else:
        print(output)


def print_case_results(
    score: ScoreResult | None,
    verdict: JudgeVerdict,
    metrics: RunMetrics,
) -> None:
    if score is not None:
        print("Citation evaluation")
        print(f"passed: {score.passed}")
        if score.failed:
            print("failed:")
            for item in score.failed:
                print(f"  {item}")
        print()
    print("Answer evaluation")
    print(f"passed: {verdict.passed}")
    print(f"reason: {verdict.reason}")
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


def rate(passed: int, total: int) -> float | None:
    if not total:
        return None
    return passed / total


def print_rate(label: str, value: float | None) -> None:
    if value is None:
        print(f"{label}: n/a")
    else:
        print(f"{label}: {value:.0%}")


def main() -> None:
    args = parse_eval_args()
    load_runtime_env(project_env_path(), user_env_path())
    require_env("OPENAI_API_KEY")
    model = require_env("OPENAI_MODEL")
    judge_model = model
    architecture = args.architecture

    keys = load_answer_keys(ANSWER_KEY_PATH)
    agent = choose_eval_agent(model, architecture)
    run_started = datetime.now(UTC)

    citation_passed = 0
    answer_passed = 0
    combined_passed = 0
    case_records: list[dict] = []
    total = len(keys)
    for index, key in enumerate(keys):
        if index:
            print()
        print(f"Case {index + 1}/{total}")
        print("Question")
        print(key.question)
        print()
        print(f"Running agent ({architecture})...")
        output, metrics = run_investigation(agent, REPO_PATH, key.question, model)
        print_agent_response(output)
        print()
        score = citation_score(output, key)
        print("Running judge...")
        verdict = judge_answer(
            judge_model, key.question, key.expected_facts, candidate_text(output)
        )
        print_case_results(score, verdict, metrics)
        record = {
            "question": key.question,
            "expected_citations": [asdict(check) for check in key.must_cite],
            "expected_facts": list(key.expected_facts),
            "answer_text": candidate_text(output),
            "report": report_record(output),
            "answer_evaluation": verdict.model_dump(mode="json"),
            "metrics": asdict(metrics),
        }
        if score is not None:
            record["evaluation"] = asdict(score)
        case_records.append(record)
        if score is not None and score.passed:
            citation_passed += 1
        if verdict.passed:
            answer_passed += 1
        if score is not None and score.passed and verdict.passed:
            combined_passed += 1

    scored_citations = architecture == "investigator"
    citation_failed = total - citation_passed if scored_citations else None
    citation_pass_rate = rate(citation_passed, total) if scored_citations else None
    answer_pass_rate = rate(answer_passed, total)
    combined_pass_rate = rate(combined_passed, total) if scored_citations else None
    print()
    print("Summary")
    print(f"architecture: {architecture}")
    print(f"cases: {total}")
    if scored_citations:
        print(f"citation passed: {citation_passed}")
        print(f"citation failed: {citation_failed}")
        print_rate("citation pass rate", citation_pass_rate)
    else:
        print("citation pass rate: n/a")
    print(f"answer passed: {answer_passed}")
    print(f"answer failed: {total - answer_passed}")
    print_rate("answer-correctness pass rate", answer_pass_rate)
    if scored_citations:
        print(f"combined passed: {combined_passed}")
        print(f"combined failed: {total - combined_passed}")
        print_rate("combined pass rate", combined_pass_rate)
    else:
        print("combined pass rate: n/a")

    payload = {
        "timestamp": run_started.isoformat(timespec="seconds"),
        "architecture": architecture,
        "model": model,
        "judge_model": judge_model,
        "agent": agent.name,
        "dataset": str(ANSWER_KEY_PATH),
        "cases": case_records,
        "summary": {
            "cases": total,
            "passed": citation_passed if scored_citations else None,
            "failed": citation_failed,
            "pass_rate": citation_pass_rate,
            "citation_pass_rate": citation_pass_rate,
            "answer_pass_rate": answer_pass_rate,
            "combined_pass_rate": combined_pass_rate,
            "answer_passed": answer_passed,
            "combined_passed": combined_passed if scored_citations else None,
        },
    }
    output_path = results_file(RESULTS_DIR, run_started)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print()
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
