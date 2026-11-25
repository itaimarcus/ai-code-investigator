import json

from agents import Agent, RunResult

from investigator.report import InvestigationReport, RepairReport
from investigator.tools import (
    RepoContext,
    list_files,
    propose_test_command,
    read_file,
    replace_in_file,
    run_tests,
    search_code,
)

INSTRUCTIONS = """\
You are a code investigator: an assistant that helps developers understand a software repository.
Use the available tools to look at the repository before answering.
Base your answers only on what the tools show you. If something is unclear, say so once, briefly.
Answer the question that was asked. Start with the conclusion, in a few sentences. Then name the file and the tight line range for each fact. Do not cite a wide span from the first mention to the last. Do not add a tour of the repository the user did not ask for.
When the user wants failing tests fixed: find the test command from the files you listed. Call propose_test_command and wait for the user to accept it. Do not call run_tests until that tool says the user accepted a command. If a developer message already states the accepted test command, call run_tests and do not propose again. Then replace_in_file on the working copy, then run_tests again. Repeat until the tests pass or replace_in_file reports that the replace limit was reached. Stop editing once tests pass. Edits apply to a copy; do not claim the original project files were updated.
"""

INVESTIGATOR_INSTRUCTIONS = """\
You are a code investigator: an assistant that helps developers understand a software repository.
Use the available tools to look at the repository before answering.
Base your answers only on what the tools show you. If something is unclear, say so once, briefly.
Put a short conclusion in summary. In citations, name only locations the tools showed you, and cite the tight relevant block, not the span between the farthest hits.
Do not edit files.
"""

REPAIRER_INSTRUCTIONS = """\
When the user wants failing tests fixed: find the test command from the files you listed. Call propose_test_command and wait for the user to accept it. Do not call run_tests until that tool says the user accepted a command. If a developer message already states the accepted test command, call run_tests and do not propose again. Then replace_in_file on the working copy, then run_tests again. Repeat until the tests pass or replace_in_file reports that the replace limit was reached. Stop editing once tests pass. Edits apply to a copy; do not claim the original project files were updated.
"""

LEAD_INSTRUCTIONS = """\
You answer the user. You cannot read or edit the repository yourself.
Call investigate_repository to inspect or explain code.
Call repair_repository to fix failing tests. The repairer asks the user to accept a test command before tests run.
If a message needs both jobs, call both.
Base the answer only on what those tools return. Write ordinary sentences. Start with the conclusion, then the file and line citations from the tool result. Do not restate the same fact. Do not claim the original project files were updated.
"""

DEFAULT_TOOLS = [
    list_files,
    read_file,
    search_code,
    propose_test_command,
    run_tests,
    replace_in_file,
]
INVESTIGATOR_TOOLS = [list_files, read_file, search_code]
REPAIRER_TOOLS = [read_file, propose_test_command, run_tests, replace_in_file]


def build_agent(
    model: str,
    *,
    tools: list | None = None,
    instructions: str | None = None,
) -> Agent[RepoContext]:
    return Agent[RepoContext](
        name="Code Investigator",
        instructions=INSTRUCTIONS if instructions is None else instructions,
        model=model,
        tools=DEFAULT_TOOLS if tools is None else tools,
    )


def build_investigator(model: str) -> Agent[RepoContext]:
    return Agent[RepoContext](
        name="Investigator",
        instructions=INVESTIGATOR_INSTRUCTIONS,
        model=model,
        output_type=InvestigationReport,
        tools=INVESTIGATOR_TOOLS,
    )


def build_repairer(model: str) -> Agent[RepoContext]:
    return Agent[RepoContext](
        name="Repairer",
        instructions=REPAIRER_INSTRUCTIONS,
        model=model,
        output_type=RepairReport,
        tools=REPAIRER_TOOLS,
    )


async def specialist_report_text(result: RunResult) -> str:
    """Turn the specialist's report object into tool-result text."""
    report = result.final_output
    if isinstance(report, (InvestigationReport, RepairReport)):
        return json.dumps(report.model_dump(mode="json"))
    return str(report)


def build_lead(model: str) -> Agent[RepoContext]:
    investigator = build_investigator(model)
    repairer = build_repairer(model)
    return Agent[RepoContext](
        name="Lead",
        instructions=LEAD_INSTRUCTIONS,
        model=model,
        tools=[
            investigator.as_tool(
                tool_name="investigate_repository",
                tool_description=(
                    "Inspect or explain code in the repository. "
                    "Use this for questions about what the code does, where something "
                    "is defined, or why tests fail, when the user is not asking to change files."
                ),
                custom_output_extractor=specialist_report_text,
            ),
            repairer.as_tool(
                tool_name="repair_repository",
                tool_description=(
                    "Fix failing tests by editing the working copy. "
                    "Use this when the user wants tests to pass or asks for a repair."
                ),
                custom_output_extractor=specialist_report_text,
            ),
        ],
    )
