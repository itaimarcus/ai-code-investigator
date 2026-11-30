import asyncio
import os
from pathlib import Path

import pytest
from agents import SQLiteSession

from investigator.cli import (
    APPLIED_NOTE,
    DISCARDED_NOTE,
    approval_note,
    load_runtime_env,
    parse_args,
    project_env_path,
    remember_approval,
    user_env_path,
)


def test_approval_note_names_apply_and_discard() -> None:
    assert approval_note(True) == APPLIED_NOTE
    assert approval_note(False) == DISCARDED_NOTE


def test_remember_approval_appends_a_developer_message() -> None:
    session = SQLiteSession("test-approval")
    remember_approval(session, applied=False)
    items = asyncio.run(session.get_items())
    assert items == [{"role": "developer", "content": DISCARDED_NOTE}]


def test_parse_args_default_is_the_lead(git_tmp_path: Path) -> None:
    args = parse_args([str(git_tmp_path)])
    assert args.single is False


def test_parse_args_single(git_tmp_path: Path) -> None:
    args = parse_args([str(git_tmp_path), "--single"])
    assert args.single is True


def test_parse_args_unknown_exits(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        parse_args([str(tmp_path), "--nope"])


def test_parse_args_accepts_a_folder(git_tmp_path: Path) -> None:
    args = parse_args([str(git_tmp_path)])
    assert args.repo == git_tmp_path.resolve()


def test_parse_args_plain_folder_is_not_a_git_repository(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        parse_args([str(tmp_path)])


def test_parse_args_without_folder_exits() -> None:
    with pytest.raises(SystemExit):
        parse_args([])


def test_parse_args_missing_folder_exits(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        parse_args([str(tmp_path / "nope")])


def test_project_env_path_is_the_checkout_root() -> None:
    env_path = project_env_path()
    assert env_path.name == ".env"
    assert (env_path.parent / "investigator" / "cli.py").is_file()


def test_user_env_path_uses_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert user_env_path() == tmp_path / "investigate" / ".env"


def test_user_env_path_defaults_to_the_home_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    assert user_env_path() == tmp_path / ".config" / "investigate" / ".env"


def test_project_env_wins_over_the_user_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("INVESTIGATE_TEST_KEY", raising=False)
    project = tmp_path / "project.env"
    user = tmp_path / "user.env"
    project.write_text("INVESTIGATE_TEST_KEY=from-project\n")
    user.write_text("INVESTIGATE_TEST_KEY=from-user\n")
    try:
        load_runtime_env(project, user)
        assert os.environ["INVESTIGATE_TEST_KEY"] == "from-project"
    finally:
        os.environ.pop("INVESTIGATE_TEST_KEY", None)


def test_user_env_fills_a_name_the_project_file_omits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("INVESTIGATE_TEST_KEY", raising=False)
    monkeypatch.delenv("INVESTIGATE_TEST_MODEL", raising=False)
    project = tmp_path / "project.env"
    user = tmp_path / "user.env"
    project.write_text("INVESTIGATE_TEST_KEY=from-project\n")
    user.write_text("INVESTIGATE_TEST_MODEL=from-user\n")
    try:
        load_runtime_env(project, user)
        assert os.environ["INVESTIGATE_TEST_KEY"] == "from-project"
        assert os.environ["INVESTIGATE_TEST_MODEL"] == "from-user"
    finally:
        os.environ.pop("INVESTIGATE_TEST_KEY", None)
        os.environ.pop("INVESTIGATE_TEST_MODEL", None)


def test_user_env_fills_a_name_when_the_project_file_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("INVESTIGATE_TEST_KEY", raising=False)
    user = tmp_path / "user.env"
    user.write_text("INVESTIGATE_TEST_KEY=from-user\n")
    try:
        load_runtime_env(tmp_path / "missing.env", user)
        assert os.environ["INVESTIGATE_TEST_KEY"] == "from-user"
    finally:
        os.environ.pop("INVESTIGATE_TEST_KEY", None)


def test_existing_environment_value_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INVESTIGATE_TEST_KEY", "from-shell")
    project = tmp_path / "project.env"
    project.write_text("INVESTIGATE_TEST_KEY=from-project\n")
    load_runtime_env(project, tmp_path / "missing.env")
    assert os.environ["INVESTIGATE_TEST_KEY"] == "from-shell"


def test_load_runtime_env_ignores_missing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("INVESTIGATE_TEST_KEY", raising=False)
    load_runtime_env(tmp_path / "missing.env", tmp_path / "also-missing.env")
    assert os.getenv("INVESTIGATE_TEST_KEY") is None


def test_parse_args_file_is_not_a_folder(tmp_path: Path) -> None:
    file = tmp_path / "notes.txt"
    file.write_text("not a folder\n")
    with pytest.raises(SystemExit):
        parse_args([str(file)])
