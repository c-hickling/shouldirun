import os
from pathlib import Path

import pytest

from shouldirun.errors import GitError
from shouldirun.git import Git
from tests.gitrepo import Repo


def test_discover_finds_root_from_subdirectory(repo: Repo) -> None:
    repo.commit({"a/b/c.txt": "x"})
    git = Git.discover(repo.path / "a" / "b")
    assert git is not None
    assert git.root == repo.path.resolve()


def test_discover_outside_repo_is_none(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert Git.discover(plain) is None


def test_discover_without_git_binary_is_none(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    assert Git.discover(repo.path) is None


def test_resolve_commit(repo: Repo) -> None:
    sha = repo.commit({"a.txt": "x"})
    git = Git(repo.path)
    assert git.resolve_commit("HEAD") == git.head() == sha
    assert git.resolve_commit("nope") is None


def test_merge_base_and_ancestor(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.branch("feat")
    repo.commit({"b.txt": "2"})
    repo.checkout("main")
    c3 = repo.commit({"c.txt": "3"})
    git = Git(repo.path)
    assert git.merge_base("main", "feat") == c1
    assert git.is_ancestor(c1, "feat")
    assert not git.is_ancestor(c3, "feat")


def test_diff_names_branch_changes_only(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.branch("feat")
    repo.commit({"b/x.py": "2"})
    repo.checkout("main")
    repo.commit({"c.txt": "3"})
    repo.checkout("feat")
    assert Git(repo.path).diff_names("main") == ["b/x.py"]


def test_diff_names_rename_reports_both_sides(repo: Repo) -> None:
    repo.commit({"services/api/m.py": "same content\n" * 20})
    repo.branch("feat")
    repo.commit({"services/api/m.py": None, "services/worker/m.py": "same content\n" * 20})
    assert sorted(Git(repo.path).diff_names("main")) == [
        "services/api/m.py",
        "services/worker/m.py",
    ]


def test_diff_names_awkward_file_names(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    repo.branch("feat")
    repo.commit({"dir with space/ü.txt": "x", "new\nline.txt": "y"})
    names = Git(repo.path).diff_names("main")
    assert "dir with space/ü.txt" in names
    assert "new\nline.txt" in names


def test_diff_names_ignores_diff_relative_config(repo: Repo) -> None:
    repo.git("config", "diff.relative", "true")
    repo.commit({"a.txt": "1"})
    repo.branch("feat")
    repo.commit({"sub/x.txt": "2"})
    assert Git(repo.path).diff_names("main") == ["sub/x.txt"]


def test_is_shallow(repo: Repo, tmp_path: Path) -> None:
    repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    clone = repo.shallow_clone(tmp_path / "clone")
    assert Git(clone.path).is_shallow()
    assert not Git(repo.path).is_shallow()


def test_ls_files(repo: Repo) -> None:
    repo.commit({"a.txt": "1", "d/b.txt": "2"})
    assert sorted(Git(repo.path).ls_files()) == ["a.txt", "d/b.txt"]


def test_failed_command_raises_git_error(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    with pytest.raises(GitError, match=r"git diff .* failed: .*nope") as exc:
        Git(repo.path).diff_names("nope")
    assert exc.value.exit_code == 2


def test_head_in_empty_repo_is_git_error(repo: Repo) -> None:
    with pytest.raises(GitError, match="no commits"):
        Git(repo.path).head()


def test_git_env_is_clean() -> None:
    allowed = {"GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL"}
    assert not any(k.startswith("GIT_") and k not in allowed for k in os.environ)


def test_discover_broken_repo_reports_git_error(tmp_path: Path) -> None:
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / ".git").write_text("gitdir: /nonexistent\n", encoding="utf-8")
    # git's wording for a broken .git varies by version ("not a git repository: (null)",
    # "gitfile does not point to a valid repository: ..."), so assert the shape, not the text.
    with pytest.raises(GitError, match=r"^git rev-parse --show-toplevel failed: fatal: \S"):
        Git.discover(broken)
