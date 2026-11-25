from pathlib import Path

import pytest

from investigator import repo
from investigator.tools import (
    MAX_REPLACE_ATTEMPTS,
    NO_TEST_COMMAND,
    RepoContext,
    apply_replace,
    decide_test_command,
    ensure_workspace,
    finish_workspace,
    proposed_changes_text,
    resolve_test_command,
    run_accepted_tests,
    start_run,
)


def _mini_repo(tmp_path: Path) -> Path:
    source = tmp_path / "shop"
    (source / "inventory").mkdir(parents=True)
    (source / "inventory" / "app.py").write_text("x = 1\n")
    (source / "README.md").write_text("shop\n")
    return source


def _context(source: Path, tmp_path: Path) -> RepoContext:
    return RepoContext(
        source_root=source,
        workspace_root=source,
        workspaces_parent=tmp_path / "workspaces",
        allowed_files={"README.md", "inventory/app.py"},
    )


def test_workspace_root_starts_as_source(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    assert context.workspace_root == source
    assert context.source_root == source
    assert not context.has_copy()


def test_ensure_workspace_points_workspace_root_at_the_copy(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    parent = tmp_path / "workspaces"
    context = RepoContext(
        source_root=source, workspace_root=source, workspaces_parent=parent
    )
    dest = ensure_workspace(context)
    assert context.workspace_root == dest
    assert context.source_root == source
    assert context.has_copy()
    assert dest.parent == parent
    assert (dest / "inventory" / "app.py").read_text() == (
        source / "inventory" / "app.py"
    ).read_text()
    assert (dest / "README.md").read_text() == (source / "README.md").read_text()


def test_ensure_workspace_does_not_modify_source(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    ensure_workspace(context)
    (context.workspace_root / "new.txt").write_text("edit\n")
    assert not (source / "new.txt").exists()


def test_ensure_workspace_second_call_reuses_the_copy(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    parent = tmp_path / "workspaces"
    context = RepoContext(
        source_root=source, workspace_root=source, workspaces_parent=parent
    )
    first = ensure_workspace(context)
    second = ensure_workspace(context)
    assert first == second
    assert list(parent.iterdir()) == [first]


def test_apply_replace_copies_then_edits_only_the_workspace(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    message = apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    assert message == "Replaced one match in inventory/app.py."
    assert context.has_copy()
    assert context.replaced_paths == {"inventory/app.py"}
    assert (context.workspace_root / "inventory" / "app.py").read_text() == "x = 2\n"
    assert (source / "inventory" / "app.py").read_text() == "x = 1\n"


def test_apply_replace_second_edit_reuses_the_copy(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    parent = tmp_path / "workspaces"
    context = _context(source, tmp_path)
    apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    first_copy = context.workspace_root
    apply_replace(context, "inventory/app.py", "x = 2", "x = 3")
    assert context.workspace_root == first_copy
    assert list(parent.iterdir()) == [first_copy]
    assert (first_copy / "inventory" / "app.py").read_text() == "x = 3\n"
    assert (source / "inventory" / "app.py").read_text() == "x = 1\n"
    assert context.replaced_paths == {"inventory/app.py"}


def test_apply_replace_returns_error_string_without_changing_files(
    tmp_path: Path,
) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    message = apply_replace(context, "inventory/app.py", "x = 99", "x = 2")
    assert "No match for old_text" in message
    assert context.replaced_paths == set()
    assert (source / "inventory" / "app.py").read_text() == "x = 1\n"
    assert (context.workspace_root / "inventory" / "app.py").read_text() == "x = 1\n"


def test_ninth_replace_is_refused_and_does_not_write(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    for _ in range(MAX_REPLACE_ATTEMPTS):
        message = apply_replace(context, "inventory/app.py", "missing", "x")
        assert "No match for old_text" in message
    ninth = apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    assert "Replace limit reached (8)" in ninth
    assert context.replace_attempts == MAX_REPLACE_ATTEMPTS
    assert context.replaced_paths == set()
    assert (source / "inventory" / "app.py").read_text() == "x = 1\n"
    assert (context.workspace_root / "inventory" / "app.py").read_text() == "x = 1\n"


def test_start_run_clears_replace_attempts_and_paths(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    copy = context.workspace_root
    assert context.replace_attempts == 1
    assert context.replaced_paths == {"inventory/app.py"}
    start_run(context)
    assert context.replace_attempts == 0
    assert context.replaced_paths == set()
    assert context.has_copy()
    assert context.workspace_root == copy
    assert (copy / "inventory" / "app.py").read_text() == "x = 2\n"


def test_finish_workspace_apply_copies_then_deletes_the_copy(
    tmp_path: Path,
) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    copy = context.workspace_root
    finish_workspace(context, apply=True)
    assert (source / "inventory" / "app.py").read_text() == "x = 2\n"
    assert not copy.exists()
    assert not context.has_copy()


def test_finish_workspace_discard_deletes_copy_and_leaves_source(
    tmp_path: Path,
) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    copy = context.workspace_root
    finish_workspace(context, apply=False)
    assert (source / "inventory" / "app.py").read_text() == "x = 1\n"
    assert not copy.exists()
    assert not context.has_copy()


def test_failed_replace_copy_is_discarded_without_touching_source(
    tmp_path: Path,
) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    apply_replace(context, "inventory/app.py", "missing", "x")
    assert context.has_copy()
    assert context.replaced_paths == set()
    copy = context.workspace_root
    finish_workspace(context, apply=True)
    assert (source / "inventory" / "app.py").read_text() == "x = 1\n"
    assert not copy.exists()


def test_proposed_changes_text_includes_diff(tmp_path: Path) -> None:
    source = _mini_repo(tmp_path)
    context = _context(source, tmp_path)
    apply_replace(context, "inventory/app.py", "x = 1", "x = 2")
    text = proposed_changes_text(context)
    assert "inventory/app.py" in text
    assert "-x = 1" in text
    assert "+x = 2" in text


def test_run_tests_without_a_command_does_not_start_a_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _context(_mini_repo(tmp_path), tmp_path)

    def explode(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("started a process")

    monkeypatch.setattr(repo, "run_tests", explode)
    assert run_accepted_tests(context) == NO_TEST_COMMAND


def test_accepting_npm_stores_the_name(tmp_path: Path) -> None:
    context = _context(_mini_repo(tmp_path), tmp_path)
    text = decide_test_command(context, "npm test", "y")
    assert text == "The user accepted this command. You may call run_tests."
    assert context.test_command == ["npm", "test"]
    assert context.accepted_test_note == "The accepted test command is: npm test"


def test_rejecting_a_command_leaves_it_unset(tmp_path: Path) -> None:
    context = _context(_mini_repo(tmp_path), tmp_path)
    text = decide_test_command(context, "npm test", "n")
    assert "rejected" in text
    assert context.test_command is None
    assert context.accepted_test_note is None


def test_relative_program_path_is_resolved_under_the_original_folder(
    tmp_path: Path,
) -> None:
    source = _mini_repo(tmp_path)
    program = source / ".venv" / "bin" / "python"
    program.parent.mkdir(parents=True)
    program.write_text("#!/bin/sh\n")
    context = _context(source, tmp_path)
    decide_test_command(context, ".venv/bin/python -m pytest -q", "y")
    assert context.test_command == [
        str(program.resolve()),
        "-m",
        "pytest",
        "-q",
    ]


def test_missing_program_is_not_stored(tmp_path: Path) -> None:
    context = _context(_mini_repo(tmp_path), tmp_path)
    text = decide_test_command(context, ".venv/bin/python -m pytest", "y")
    assert text == "Test program not found: .venv/bin/python"
    assert context.test_command is None


def test_resolve_test_command_rejects_an_empty_command(tmp_path: Path) -> None:
    assert resolve_test_command(tmp_path, "   ") == "The test command is empty."
