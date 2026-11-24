import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def git_tmp_path(tmp_path: Path) -> Path:
    """A fresh folder that is its own git repository."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    return repo
