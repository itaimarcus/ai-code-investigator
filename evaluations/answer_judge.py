"""Reference-guided judge for a candidate answer. No repository tools."""

from pathlib import Path

from agents import Agent, Runner
from pydantic import BaseModel, Field

from investigator.cli import (
    load_runtime_env,
    project_env_path,
    require_env,
    user_env_path,
)
from investigator.score_report import load_answer_keys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ANSWER_KEY_PATH = PROJECT_ROOT / "sample_answer_keys" / "inventory-app.json"

JUDGE_INSTRUCTIONS = """\
You grade a candidate answer against a list of expected facts.
Accept equivalent wording. The candidate does not need to copy the facts verbatim.
Every expected fact must be present in substance.
If any expected fact is missing, or the candidate contradicts an expected fact, set passed to false.
Do not evaluate citations, file paths as evidence, or line numbers unless an expected fact names them.
You have no tools. Do not inspect a repository. Grade only the candidate text against the expected facts.
"""

CORRECT_BULK_ANSWER = """\
Bulk orders get ten percent off. The code applies that cut only when the
quantity is above 20. calculate_total in inventory/pricing.py does the math,
and place_order in inventory/orders.py uses that function for the order total.
"""

INCORRECT_BULK_ANSWER = """\
Bulk orders always get a 25% discount, including orders of one item.
The discount is applied in inventory/stock.py when items are removed.
"""


class JudgeVerdict(BaseModel):
    passed: bool = Field(
        description="True only when every expected fact is present and none are contradicted."
    )
    reason: str = Field(description="Short explanation of the verdict.")


def build_judge(model: str) -> Agent:
    return Agent(
        name="Answer Judge",
        instructions=JUDGE_INSTRUCTIONS,
        model=model,
        output_type=JudgeVerdict,
        tools=[],
    )


def judge_prompt(question: str, expected_facts: list[str], candidate: str) -> str:
    facts = "\n".join(f"- {fact}" for fact in expected_facts)
    return (
        f"Question:\n{question}\n\n"
        f"Expected facts:\n{facts}\n\n"
        f"Candidate answer:\n{candidate}"
    )


def judge_answer(
    model: str,
    question: str,
    expected_facts: list[str],
    candidate: str,
) -> JudgeVerdict:
    """Grade one candidate. Callers must load OPENAI_API_KEY and OPENAI_MODEL first."""
    result = Runner.run_sync(
        build_judge(model),
        judge_prompt(question, expected_facts, candidate),
    )
    verdict = result.final_output
    if not isinstance(verdict, JudgeVerdict):
        raise TypeError(
            f"Expected JudgeVerdict, got {type(verdict).__name__}: {verdict!r}"
        )
    return verdict


def _print_demo(label: str, candidate: str, verdict: JudgeVerdict) -> None:
    print(label)
    print(candidate.strip())
    print()
    print(verdict.model_dump_json(indent=2))
    print()


def main() -> None:
    """Grade one correct and one incorrect canned answer for the bulk-discount case."""
    load_runtime_env(project_env_path(), user_env_path())
    require_env("OPENAI_API_KEY")
    model = require_env("OPENAI_MODEL")

    key = load_answer_keys(ANSWER_KEY_PATH)[1]
    print("Question")
    print(key.question)
    print()
    print("Expected facts")
    for fact in key.expected_facts:
        print(f"- {fact}")
    print()

    correct = judge_answer(model, key.question, key.expected_facts, CORRECT_BULK_ANSWER)
    _print_demo("Correct candidate", CORRECT_BULK_ANSWER, correct)

    incorrect = judge_answer(
        model, key.question, key.expected_facts, INCORRECT_BULK_ANSWER
    )
    _print_demo("Incorrect candidate", INCORRECT_BULK_ANSWER, incorrect)


if __name__ == "__main__":
    main()
