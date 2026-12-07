import os
from pathlib import Path

import pytest

from tests.gitrepo import Repo, init_repo


@pytest.fixture(autouse=True)
def clean_git_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Keep tests away from the developer's git setup.

    Git hooks (pre-commit) export GIT_DIR, GIT_INDEX_FILE and friends; a test that shells
    out to git with those set would act on this repository instead of its temp repo.
    """
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    gitconfig = tmp_path_factory.mktemp("gitconfig") / "gitconfig"
    gitconfig.touch()
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))


CI_PREFIXES = ("GITHUB_", "RUNNER_", "BUILD_", "SYSTEM_", "AGENT_")


@pytest.fixture(autouse=True)
def clean_ci_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide the real CI environment (our own CI runs in GitHub Actions) from every test."""
    for key in list(os.environ):
        if key == "TF_BUILD" or key.startswith(CI_PREFIXES):
            monkeypatch.delenv(key)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return init_repo(tmp_path / "repo")
