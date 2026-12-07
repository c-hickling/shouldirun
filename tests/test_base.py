from collections.abc import Mapping
from pathlib import Path

import pytest

from shouldirun.ci import changed_files, detect_environment, resolve_base
from shouldirun.config import Settings
from shouldirun.errors import GitError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.model import BaseRef
from tests.gitrepo import Repo


def no_http(url: str, headers: Mapping[str, str]) -> bytes:
    raise AssertionError("no HTTP call expected")


def resolve_local(git: Git, settings: Settings, explicit: str | None) -> BaseRef:
    """resolve_base outside any CI system."""
    return resolve_base(git, settings, explicit, {}, no_http)


def test_local_prefers_origin_default_branch(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.set_ref("refs/remotes/origin/main", c1)
    repo.commit({"a.txt": "2"})
    repo.branch("feat", c1)
    repo.commit({"b.txt": "3"})
    assert resolve_local(Git(repo.path), Settings(), None) == BaseRef(
        c1, "local: merge-base with origin/main"
    )


def test_local_falls_back_to_local_branch(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.branch("feat")
    repo.commit({"b.txt": "2"})
    base = resolve_local(Git(repo.path), Settings(), None)
    assert base.sha == c1
    assert base.source == "local: merge-base with main"


def test_local_uses_configured_default_branch(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.branch("develop")
    c2 = repo.commit({"a.txt": "2"})
    repo.branch("feat")
    repo.commit({"b.txt": "3"})
    base = resolve_local(Git(repo.path), Settings(default_branch="develop"), None)
    assert base.sha == c2
    assert base.source.endswith("develop")


def test_local_no_default_branch_is_git_error(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.git("branch", "-m", "trunk")
    with pytest.raises(GitError, match=r"cannot find origin/main or main.*--base") as exc:
        resolve_local(Git(repo.path), Settings(), None)
    assert exc.value.exit_code == 2


def test_explicit_base(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    assert resolve_local(Git(repo.path), Settings(), "HEAD~1") == BaseRef(c1, "--base HEAD~1")


def test_explicit_base_unknown_ref(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    with pytest.raises(GitError, match=r"unknown ref 'nope'"):
        resolve_local(Git(repo.path), Settings(), "nope")


def test_explicit_base_missing_in_shallow_clone(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    clone = repo.shallow_clone(tmp_path / "clone")
    with pytest.raises(GitError) as exc:
        resolve_local(Git(clone.path), Settings(), c1)
    assert "shallow" in str(exc.value)
    assert "fetch-depth: 0" in str(exc.value)


def test_changed_files_force_push_warns(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.branch("other")
    c3 = repo.commit({"other.txt": "x"})
    repo.checkout("main")
    repo.branch("feat")
    repo.commit({"feat.txt": "y"})
    warnings: list[str] = []
    files = changed_files(Git(repo.path), BaseRef(c3, "--base x"), warnings.append)
    assert files == ["feat.txt"]
    assert len(warnings) == 1
    assert "not an ancestor of HEAD" in warnings[0]


def test_changed_files_no_common_history(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.git("checkout", "-q", "--orphan", "island")
    orphan = repo.commit({"z.txt": "z"})
    repo.checkout("main")
    with pytest.raises(GitError, match=r"no common history"):
        changed_files(Git(repo.path), BaseRef(orphan, "--base island"), lambda _m: None)


def test_local_branch_without_common_history(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.git("checkout", "-q", "--orphan", "island")
    repo.commit({"z.txt": "z"})
    with pytest.raises(GitError, match=r"no common history between main and HEAD"):
        resolve_local(Git(repo.path), Settings(), None)


def test_local_shallow_single_branch_clone_gets_hint(repo: Repo, tmp_path: Path) -> None:
    repo.commit({"a.txt": "1"})
    repo.branch("feat")
    repo.commit({"b.txt": "2"})
    clone = repo.shallow_clone(tmp_path / "clone", branch="feat")
    with pytest.raises(GitError, match=r"cannot find origin/main or main") as exc:
        resolve_local(Git(clone.path), Settings(), None)
    assert "fetch-depth: 0" in str(exc.value)


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"GITHUB_ACTIONS": "true"}, "github"),
        ({"TF_BUILD": "True"}, "azure"),
        ({}, "local"),
        ({"GITHUB_ACTIONS": "false"}, "local"),
    ],
)
def test_detect_environment(env: dict[str, str], expected: str) -> None:
    assert detect_environment(env) == expected


def test_explicit_base_wins_over_ci(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    env = {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "push"}  # no payload: would fail
    assert resolve_base(Git(repo.path), Settings(), "HEAD~1", env, no_http).sha == c1


def test_base_ahead_of_head_is_unknown_base(repo: Repo) -> None:
    """Rebuilding an older commit after a newer one succeeded: an empty diff would skip it."""
    old = repo.commit({"a.txt": "1"})
    newer = repo.commit({"a.txt": "2"})
    repo.checkout(old)
    with pytest.raises(UnknownBaseError, match=r"HEAD is behind the base"):
        changed_files(Git(repo.path), BaseRef(newer, "azure: last successful build 9"), print)


def test_base_equal_to_head_is_empty_not_unknown(repo: Repo) -> None:
    head = repo.commit({"a.txt": "1"})
    assert changed_files(Git(repo.path), BaseRef(head, "--base HEAD"), print) == []
