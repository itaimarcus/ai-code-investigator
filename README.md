# AI Code Investigator

AI Code Investigator is a Python command-line tool, built on the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/), that uses agents to inspect a software repository, explain failing tests, and try a fix. Edits from the agent go to a temporary working copy and are copied onto the original files only after you approve the diff.

You pass the folder to investigate on the command line. A small sample shop, `sample_repos/inventory-app/`, is included to try it. GitHub repositories are planned.

## Key features

- Investigates a repository with agents and tools this application controls: list files, read files, and search code.
- Runs the project's tests after you accept the command the agent found, and uses that output in the investigation.
- Can modify files in a temporary working copy and rerun tests to validate changes. Each turn allows 8 `replace_in_file` calls, including calls that fail to match.
- Shows a diff and copies those files onto the original only if you type `y`.
- Runs as a lead agent with an investigator and a repairer, or as one agent with `--single`.
- Prints token use, tool calls, latency, and an estimated cost after every turn.

## Quick start

**Requirements:** Python 3.12, an OpenAI API key, and network access. Running the agent spends API credit. The test suite does not.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

`pip install -e .` installs the command without pytest and Ruff. `".[dev]"` adds those two tools, which the checks below use.

`.env` is git-ignored. Replace the placeholders:

```dotenv
OPENAI_API_KEY=your_api_key_here
OPENAI_MODEL=gpt-6-luna
```

The program reads those two names from the process environment. A name that is still empty is filled from this project's `.env`, the file next to `main.py`. A name that is still empty after that is filled from `~/.config/investigate/.env`, or from `$XDG_CONFIG_HOME/investigate/.env` when `XDG_CONFIG_HOME` is set. A value already in the environment is kept. The repository you pass on the command line is not a place these settings are read from.

If either name is still missing, the process raises `RuntimeError` before any API call. The key stays in the environment. The model name is passed into the agent. Estimated cost is filled in only for `gpt-6-luna`, from the prices in `investigator/metrics.py`. Any other model still runs, and `estimated_cost_usd` is `null`.

```bash
investigate sample_repos/inventory-app
investigate sample_repos/inventory-app --single
```

`python main.py sample_repos/inventory-app` starts the same program. `investigate` is a file in `.venv/bin`, so the shell finds it in a terminal where this virtual environment is active.

The folder is required, and it must be inside a git repository. A relative path is resolved from the current directory. A path that is not a folder, or not inside git, stops the program before any API call. The program then waits at `>`. Nothing is sent to the model until you type a question.

- Type a question. Earlier turns from this process stay in an in-memory SQLite session.
- Press Enter on an empty line and the program asks you to type a question or `q`.
- Type `q` or `quit` to exit. The session is discarded.

## Example workflow

`sample_repos/inventory-app/` is a shop: products, stock, pricing, and orders. Bulk orders are meant to get 10% off from 20 units. The committed code uses `>`:

```python
if quantity > BULK_DISCOUNT_THRESHOLD:
```

An order of exactly 20 units is therefore full price. From that directory, `python -m pytest -q` reports:

```text
FAILED tests/test_pricing.py::test_bulk_discount_at_threshold - AssertionError: assert 100.0 == 90.0
FAILED tests/test_pricing.py::test_place_order_applies_bulk_discount_at_threshold - AssertionError: assert 100.0 == 90.0
2 failed, 2 passed
```

Quantity 5 and quantity 30 pass.

At `>`, a repair request you can type is:

```text
The shop tests are failing. Find the bug, fix it on the working copy, re-run until the tests pass or the replace limit is reached, and say what you changed.
```

The first `replace_in_file` in that turn copies the shop into `workspaces/<id>/`. Later tools in the turn see the copy. On a recorded repair of this bug, the copy changed the comparison from `>` to `>=`. The program then prints a diff and waits:

```diff
--- a/inventory/pricing.py
+++ b/inventory/pricing.py
@@ -6,6 +6,6 @@

 def calculate_total(product: Product, quantity: int) -> float:
     total = product.unit_price * quantity
-    if quantity > BULK_DISCOUNT_THRESHOLD:
+    if quantity >= BULK_DISCOUNT_THRESHOLD:
         total *= 1 - BULK_DISCOUNT_RATE
     return round(total, 2)
```

```text
Apply these changes to the original project? y/n
```

`y` copies the changed files onto the shop. `n` leaves the shop as it is. Either answer deletes that turn's copy. The two failing tests expect `90.0`, which is the total once 20 units qualify for the discount. Type `n` if you want the planted bug to remain for another run.

The model is not guaranteed to produce this diff on every run. A turn that never edits does not copy the shop and does not ask for approval.

## Architecture

By default you talk to a lead. It cannot read or edit the repository. It calls two specialist agents, exposed with `Agent.as_tool()`. Each specialist runs its own loop and returns a report. That report is handed back to the lead as JSON, and the lead writes the plain text you see. One message can call both specialists. The lead stays the speaker for the whole conversation.

```mermaid
flowchart TD
  user[You] --> lead[Lead]
  lead -->|investigate_repository| investigator[Investigator]
  lead -->|repair_repository| repairer[Repairer]
  investigator -->|list, read, search| files[Repository]
  repairer -->|read and test| files
  repairer -->|replace| copy[Working copy]
  investigator --> lead
  repairer --> lead
  lead --> answer[Plain-text answer]
  copy --> approval["Python asks y or n"]
  approval -->|y| original[Original repository]
```

| Agent | Tools | Result |
| --- | --- | --- |
| Investigator | `list_files`, `read_file`, `search_code` | `InvestigationReport`: a summary and citations (`path`, `start_line`, `end_line`) |
| Repairer | `read_file`, `propose_test_command`, `run_tests`, `replace_in_file` | `RepairReport`: a summary, files it named, test counts, failed test names, and whether the last run passed |
| Lead | the two specialists only | Plain text. No required schema. |
| `--single` | the repository tools, including `propose_test_command` | Plain text. One agent, no lead. |

`--single` is the same conversation with that one agent. Both modes exist to compare one agent that calls the repository tools directly with a lead that delegates to specialists. The printed metrics are what you compare.

| Tool | What it does |
| --- | --- |
| `list_files` | Relative paths of files git does not ignore. |
| `read_file` | Numbered lines, optional 1-based range, at most 400 lines per call. |
| `search_code` | Literal, case-sensitive search. At most 5 matches per file and 50 total. |
| `propose_test_command` | The agent proposes the command text. There is no `--test-cmd` flag and no default command. Python shows the text and waits for `y` or `n` before any program starts. |
| `run_tests` | Runs the accepted command in the working copy. Timeout 30 seconds. A failing suite comes back as text. With no accepted command, it runs nothing. |
| `replace_in_file` | Replaces one exact snippet in an existing file on the working copy. Zero matches, or more than one, returns an error and does not write. |

A bad path is returned to the model as a string, and the turn continues. Python chooses the repository folder. The model does not receive it as an argument.

After each turn the program prints JSON metrics:

- `requests` — the number of model requests the SDK reports for that turn. One request can ask for several tools.
- `tool_calls` and `tool_calls_by_name` — Python functions the model asked to run. On the lead, those names are `investigate_repository` and `repair_repository`. The specialists' own calls appear in the [OpenAI trace](https://platform.openai.com/logs?api=traces).
- Token counts, `latency_seconds`, and `estimated_cost_usd`. The cost is an estimate from the token counts and the `gpt-6-luna` prices, not an invoice.

```text
main.py                         # launches investigator.cli
investigator/cli.py             # conversation, metrics, approval
investigator/agent.py           # lead, investigator, repairer, single agent
investigator/tools.py           # tools and workspace state
investigator/repo.py            # disk and pytest
investigator/report.py          # InvestigationReport, RepairReport
investigator/metrics.py         # tokens, latency, estimated cost
pyproject.toml                  # package, dependencies, pytest settings
tests/                          # tests for this project
sample_repos/inventory-app/     # repository under investigation
```

## Safety and limitations

The edit tool writes only to the working copy. Python copies files onto the original only after you type `y`, and only for paths that `replace_in_file` actually changed. It then deletes the working copy. The repairer's own list of files is not what gets copied. If every replacement fails, the copy is still created and then deleted, with no approval prompt.

`run_tests` executes the accepted test command with your local permissions, so a test can have side effects that this approval step does not cover. Use it on a repository you trust. The working copy is not a sandbox.

Other limits of the current program:

- Files the project does not ignore in `.gitignore` are visible to the model. A project that does not ignore its own `.env` would send that file if it is read. The list is taken once, when the program starts. A file created while it is running appears after a restart.
- Tests do not run until you accept a command. The agent looks for that command in the project. Python shows the exact command and waits for `y` or `n`, because running it executes the project's code on your machine. Reading a file and editing the working copy do not. There is no `--test-cmd` flag. Python does not install the project's dependencies.
- Only the investigator is unable to edit. The lead can still call the repairer, and `--single` has the edit tool.
- The printed answer is plain text. Citations are requested, not checked.
- The conversation ends when the process exits.
- `replace_in_file` cannot create a new file.
- Nothing stops the lead from calling the same specialist more than once in one turn.
- A folder left in `workspaces/` by an interrupted run stays until you remove it.

## Testing and CI

From the project root, with the virtual environment active:

```bash
ruff check .
ruff format --check .
pytest
```

[Ruff](https://docs.astral.sh/ruff/) is the linter (`ruff check`) and the formatter (`ruff format`; run `ruff format .` to apply it). `pyproject.toml` collects `tests/` only, and these tests do not call the model. The shop's own tests run from `sample_repos/inventory-app/` and keep that folder's `pytest.ini`. The agent runs them only after you accept a command.

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs those three commands on every push to `main` and every pull request into `main` (Python 3.12, no API key).

Pushing a tag such as `v0.2.0` runs [`.github/workflows/release.yml`](.github/workflows/release.yml). The job runs the same three checks. If they pass, it builds a wheel and creates one GitHub Release for the tag. The wheel is attached to that page. GitHub itself also attaches zip and tar.gz archives of the source at that commit. No API key.

This is continuous delivery to the repository's Release page, not to PyPI. PyPI would publish the package by name on the public index. Here the wheel stays on this repository's Release. After the tag is pushed and the page exists, install it into your own Python:

```bash
pip install https://github.com/itaimarcus/ai-code-investigator/releases/download/v0.2.0/investigate-0.2.0-py3-none-any.whl
```

`pip` writes the `investigate` command into the `bin` directory of the Python that ran it. The workflow does not change your `PATH`.

## Roadmap

The tool can already inspect a folder you choose, investigate its failing tests, propose a fix on a working copy, and apply that fix after approval, either with the lead or with `--single`.

Next: work on GitHub repositories. Pushing a `v*` tag already builds a wheel and attaches it to a GitHub Release.
