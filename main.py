import argparse
import asyncio
import json
import os
import time
from dataclasses import asdict
from pathlib import Path

from agents import Runner, SQLiteSession
from dotenv import load_dotenv

from investigator import repo
from investigator.agent import build_agent, build_lead
from investigator.metrics import collect_metrics
from investigator.tools import (
    RepoContext,
    finish_workspace,
    proposed_changes_text,
    start_run,
)

APPLIED_NOTE = "Applied these changes to the original project."
DISCARDED_NOTE = "Discarded the working copy. The original project is unchanged."


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Investigate a software repository.")
    parser.add_argument(
        "repo", type=Path, help="Folder of the repository to investigate."
    )
    parser.add_argument(
        "--single",
        action="store_true",
        help=(
            "Use one agent with the repository tools instead of a lead "
            "that delegates to specialists."
        ),
    )
    args = parser.parse_args(argv)
    args.repo = args.repo.expanduser().resolve()
    if not args.repo.is_dir():
        parser.error(f"Not a folder: {args.repo}")
    if not repo.is_git_repository(args.repo):
        parser.error(f"Not a git repository: {args.repo}")
    return args


def choose_agent(model: str, *, single: bool):
    if single:
        return build_agent(model)
    return build_lead(model)


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is missing; set it in .env")
    return value


def ask_apply() -> bool:
    while True:
        answer = (
            input("Apply these changes to the original project? y/n\n").strip().lower()
        )
        if answer == "y":
            return True
        if answer == "n":
            return False
        print("Type y or n.")


def approval_note(applied: bool) -> str:
    if applied:
        return APPLIED_NOTE
    return DISCARDED_NOTE


def remember_test_command(context: RepoContext, session: SQLiteSession) -> None:
    """Write the accepted test command into the session for later turns.

    The tool already stored the command on RepoContext, so this turn can call
    run_tests. Later turns see the sentence because it is in the session.
    """
    note = context.accepted_test_note
    if not note:
        return
    asyncio.run(session.add_items([{"role": "developer", "content": note}]))
    context.accepted_test_note = None


def remember_approval(session: SQLiteSession, applied: bool) -> None:
    """Append the y/n decision to the transcript, after this turn's report.

    input() only returns a string to Python. The model sees it on the next
    turn because this writes that string into the session.
    """
    asyncio.run(
        session.add_items([{"role": "developer", "content": approval_note(applied)}])
    )


def review_workspace(context: RepoContext, session: SQLiteSession) -> None:
    if not context.has_copy():
        return
    print()
    print(proposed_changes_text(context))
    asked = bool(context.replaced_paths)
    apply = ask_apply() if asked else False
    if not asked:
        print(DISCARDED_NOTE)
    finish_workspace(context, apply)
    if asked:
        print(approval_note(apply))
        remember_approval(session, apply)


def read_next_message() -> str | None:
    while True:
        message = input("> ").strip()
        if message.lower() in {"q", "quit"}:
            return None
        if message:
            return message
        print("Type a question, or q to quit.")


def run_turn(
    agent,
    context: RepoContext,
    session: SQLiteSession,
    message: str,
    model: str,
) -> None:
    start_run(context)
    start = time.perf_counter()
    result = Runner.run_sync(agent, message, context=context, session=session)
    latency_seconds = time.perf_counter() - start

    print(result.final_output)

    metrics = collect_metrics(result, model, latency_seconds)
    print("\n--- Run metrics ---")
    print(json.dumps(asdict(metrics), indent=2))

    review_workspace(context, session)
    remember_test_command(context, session)


def main() -> None:
    args = parse_args()
    load_dotenv()

    require_env("OPENAI_API_KEY")
    model = require_env("OPENAI_MODEL")

    agent = choose_agent(model, single=args.single)
    context = RepoContext(
        source_root=args.repo,
        workspace_root=args.repo,
        allowed_files=set(repo.list_files(args.repo)),
    )
    session = SQLiteSession(args.repo.name)

    message = read_next_message()
    while message is not None:
        run_turn(agent, context, session, message, model)
        message = read_next_message()


if __name__ == "__main__":
    main()
