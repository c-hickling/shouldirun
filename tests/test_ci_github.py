import json
from pathlib import Path

import pytest

from shouldirun.ci.github import resolve_github_base
from shouldirun.errors import GitError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.model import BaseRef
from tests.gitrepo import Repo


def event_env(tmp_path: Path, name: str, payload: object) -> dict[str, str]:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return {"GITHUB_EVENT_NAME": name, "GITHUB_EVENT_PATH": str(path)}


@pytest.mark.parametrize("event", ["pull_request", "pull_request_target"])
def test_pull_request_uses_base_sha(repo: Repo, tmp_path: Path, event: str) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.branch("feat")
    head = repo.commit({"b.txt": "2"})
    env = event_env(tmp_path, event, {"pull_request": {"base": {"sha": c1}, "head": {"sha": head}}})
    assert resolve_github_base(Git(repo.path), env, "main") == BaseRef(
        c1, "github: pull_request base"
    )


def test_merge_group_uses_base_sha(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"b.txt": "2"})
    env = event_env(tmp_path, "merge_group", {"merge_group": {"base_sha": c1}})
    assert resolve_github_base(Git(repo.path), env, "main") == BaseRef(
        c1, "github: merge_group base"
    )


def test_push_uses_before(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"b.txt": "2"})
    repo.commit({"c.txt": "3"})
    env = event_env(tmp_path, "push", {"before": c1})
    assert resolve_github_base(Git(repo.path), env, "main") == BaseRef(c1, "github: push before")


def test_push_new_branch_uses_default_branch_merge_base(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.set_ref("refs/remotes/origin/main", c1)
    repo.branch("feat")
    repo.commit({"b.txt": "2"})
    env = event_env(tmp_path, "push", {"before": "0" * 40})
    base = resolve_github_base(Git(repo.path), env, "main")
    assert base.sha == c1
    assert base.source == "github: new branch, merge-base with origin/main"


def test_push_before_missing_after_force_push_is_unknown_base(repo: Repo, tmp_path: Path) -> None:
    repo.commit({"a.txt": "1"})
    env = event_env(tmp_path, "push", {"before": "1234567" + "0" * 33})
    with pytest.raises(UnknownBaseError, match=r"not in this clone"):
        resolve_github_base(Git(repo.path), env, "main")


def test_push_before_missing_in_shallow_clone_gets_hint(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    clone = repo.shallow_clone(tmp_path / "clone")
    env = event_env(tmp_path, "push", {"before": c1})
    with pytest.raises(GitError) as exc:
        resolve_github_base(Git(clone.path), env, "main")
    assert not isinstance(exc.value, UnknownBaseError)
    assert "fetch-depth: 0" in str(exc.value)


def test_unsupported_event_is_unknown_base(repo: Repo, tmp_path: Path) -> None:
    repo.commit({"a.txt": "1"})
    env = event_env(tmp_path, "workflow_dispatch", {})
    with pytest.raises(UnknownBaseError, match=r"github event 'workflow_dispatch' has no base"):
        resolve_github_base(Git(repo.path), env, "main")


@pytest.mark.parametrize("case", ["no_path", "missing_file", "not_json", "missing_key"])
def test_missing_or_bad_payload_is_unknown_base(repo: Repo, tmp_path: Path, case: str) -> None:
    repo.commit({"a.txt": "1"})
    path = tmp_path / "event.json"
    env = {"GITHUB_EVENT_NAME": "push", "GITHUB_EVENT_PATH": str(path)}
    if case == "no_path":
        del env["GITHUB_EVENT_PATH"]
    elif case == "not_json":
        path.write_text("not json", encoding="utf-8")
    elif case == "missing_key":
        path.write_text("{}", encoding="utf-8")
    with pytest.raises(UnknownBaseError, match=r"cannot read the github event payload"):
        resolve_github_base(Git(repo.path), env, "main")


def test_pull_request_target_with_base_checkout_is_unknown_base(repo: Repo, tmp_path: Path) -> None:
    """pull_request_target checks out the base branch by default, not the PR."""
    c1 = repo.commit({"a.txt": "1"})
    repo.branch("feat")
    pr_head = repo.commit({"c/x": "pr change"})
    repo.checkout("main")
    payload = {"pull_request": {"base": {"sha": c1}, "head": {"sha": pr_head}}}
    env = event_env(tmp_path, "pull_request_target", payload)
    with pytest.raises(UnknownBaseError, match=r"HEAD is not the pull request head"):
        resolve_github_base(Git(repo.path), env, "main")


def test_pull_request_head_not_in_clone_is_unknown_base(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    payload = {"pull_request": {"base": {"sha": c1}, "head": {"sha": "ab" * 20}}}
    env = event_env(tmp_path, "pull_request", payload)
    with pytest.raises(UnknownBaseError, match=r"HEAD is not the pull request head"):
        resolve_github_base(Git(repo.path), env, "main")


@pytest.mark.parametrize("ref", ["refs/tags/v1", "refs/heads/main"])
def test_push_creating_tag_or_default_branch_is_unknown_base(
    repo: Repo, tmp_path: Path, ref: str
) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.set_ref("refs/remotes/origin/main", c1)
    env = event_env(tmp_path, "push", {"before": "0" * 40, "ref": ref})
    with pytest.raises(UnknownBaseError, match=r"has no previous commit to compare against"):
        resolve_github_base(Git(repo.path), env, "main")
