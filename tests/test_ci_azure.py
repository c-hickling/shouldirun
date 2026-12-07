import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from shouldirun.ci.azure import builds_url, resolve_azure_base
from shouldirun.ci.http import HttpError
from shouldirun.errors import GitError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.model import BaseRef
from tests.gitrepo import Repo

ENV = {
    "TF_BUILD": "True",
    "BUILD_REASON": "IndividualCI",
    "SYSTEM_COLLECTIONURI": "https://dev.azure.com/org/",
    "SYSTEM_TEAMPROJECT": "My Project",
    "SYSTEM_DEFINITIONID": "7",
    "BUILD_SOURCEBRANCH": "refs/heads/main",
    "SYSTEM_ACCESSTOKEN": "tok",
}


class FakeHttp:
    def __init__(self, body: object = None, error: HttpError | None = None) -> None:
        self.body = body
        self.error = error
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: Mapping[str, str]) -> bytes:
        self.calls.append((url, dict(headers)))
        if self.error:
            raise self.error
        return json.dumps(self.body).encode()


def build(sha: str, number: str = "20261207.3") -> dict[str, object]:
    return {"count": 1, "value": [{"sourceVersion": sha, "buildNumber": number}]}


def test_builds_url_exact() -> None:
    assert builds_url(ENV) == (
        "https://dev.azure.com/org/My%20Project/_apis/build/builds?definitions=7"
        "&branchName=refs%2Fheads%2Fmain&statusFilter=completed&resultFilter=succeeded"
        "&%24top=1&queryOrder=finishTimeDescending&api-version=7.1"
    )


def test_ci_build_uses_last_successful_build(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    http = FakeHttp(build(c1))
    assert resolve_azure_base(Git(repo.path), ENV, http) == BaseRef(
        c1, "azure: last successful build 20261207.3"
    )
    assert http.calls == [
        (builds_url(ENV), {"Authorization": "Bearer tok", "Accept": "application/json"})
    ]


def test_batched_ci_same_path(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    env = {**ENV, "BUILD_REASON": "BatchedCI"}
    assert resolve_azure_base(Git(repo.path), env, FakeHttp(build(c1))).sha == c1


def test_pull_request_uses_target_branch(repo: Repo) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.set_ref("refs/remotes/origin/main", c1)
    repo.branch("feat")
    repo.commit({"b.txt": "2"})
    env = {
        **ENV,
        "BUILD_REASON": "PullRequest",
        "SYSTEM_PULLREQUEST_TARGETBRANCH": "refs/heads/main",
    }
    http = FakeHttp()
    assert resolve_azure_base(Git(repo.path), env, http) == BaseRef(
        c1, "azure: PR target origin/main"
    )
    assert http.calls == []


def test_pull_request_target_missing_is_git_error(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    env = {**ENV, "BUILD_REASON": "PullRequest", "SYSTEM_PULLREQUEST_TARGETBRANCH": "refs/heads/x"}
    with pytest.raises(GitError, match=r"cannot find origin/x"):
        resolve_azure_base(Git(repo.path), env, FakeHttp())


def test_missing_token_is_unknown_base_with_yaml_hint(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    env = {k: v for k, v in ENV.items() if k != "SYSTEM_ACCESSTOKEN"}
    with pytest.raises(UnknownBaseError) as exc:
        resolve_azure_base(Git(repo.path), env, FakeHttp())
    assert "SYSTEM_ACCESSTOKEN: $(System.AccessToken)" in str(exc.value)


@pytest.mark.parametrize(
    "var",
    ["SYSTEM_COLLECTIONURI", "SYSTEM_TEAMPROJECT", "SYSTEM_DEFINITIONID", "BUILD_SOURCEBRANCH"],
)
def test_missing_variable_is_unknown_base(repo: Repo, var: str) -> None:
    repo.commit({"a.txt": "1"})
    env = {k: v for k, v in ENV.items() if k != var}
    with pytest.raises(UnknownBaseError, match=var):
        resolve_azure_base(Git(repo.path), env, FakeHttp())


def test_no_successful_build_is_unknown_base(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    with pytest.raises(UnknownBaseError, match=r"no successful build of this pipeline on main"):
        resolve_azure_base(Git(repo.path), ENV, FakeHttp({"count": 0, "value": []}))


def test_http_error_is_unknown_base(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    http = FakeHttp(error=HttpError("HTTP 401: Unauthorized", status=401))
    with pytest.raises(UnknownBaseError, match=r"\(401\).*job authorization scope"):
        resolve_azure_base(Git(repo.path), ENV, http)


def test_invalid_json_is_unknown_base(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})

    def http(url: str, headers: Mapping[str, str]) -> bytes:
        return b"<html>sign in</html>"

    with pytest.raises(UnknownBaseError, match=r"unexpected response"):
        resolve_azure_base(Git(repo.path), ENV, http)


def test_source_version_missing_in_shallow_clone_gets_hint(repo: Repo, tmp_path: Path) -> None:
    c1 = repo.commit({"a.txt": "1"})
    repo.commit({"a.txt": "2"})
    clone = repo.shallow_clone(tmp_path / "clone")
    with pytest.raises(GitError) as exc:
        resolve_azure_base(Git(clone.path), ENV, FakeHttp(build(c1)))
    assert not isinstance(exc.value, UnknownBaseError)
    assert "fetchDepth: 0" in str(exc.value)


def test_source_version_missing_not_shallow_is_unknown_base(repo: Repo) -> None:
    repo.commit({"a.txt": "1"})
    with pytest.raises(UnknownBaseError, match=r"not in this clone"):
        resolve_azure_base(Git(repo.path), ENV, FakeHttp(build("ab" * 20)))
