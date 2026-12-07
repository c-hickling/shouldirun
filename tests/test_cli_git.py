"""`shouldirun changed` against real temporary git repositories."""

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from shouldirun.cli import app
from tests.gitrepo import Repo

runner = CliRunner()
EXAMPLE_CONFIG = Path("examples/monorepo/shouldirun.yaml").read_text(encoding="utf-8")


def make_monorepo(repo: Repo) -> str:
    """Commit the example config plus one file per component on main; origin/main points at it."""
    sha = repo.commit(
        {
            "shouldirun.yaml": EXAMPLE_CONFIG,
            "libs/shared/u.py": "u",
            "services/api/m.py": "same content\n" * 20,
            "services/worker/w.py": "w",
            "apps/web/main.ts": "m",
        }
    )
    repo.set_ref("refs/remotes/origin/main", sha)
    return sha


def run_json(*args: str) -> dict[str, Any]:
    result = runner.invoke(app, ["changed", "--format", "json", *args])
    assert result.exit_code == 0, result.stderr
    data: dict[str, Any] = json.loads(result.stdout)
    return data


def test_changed_uses_git_by_default(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    head = repo.commit({"libs/shared/u.py": "changed"})
    monkeypatch.chdir(repo.path)
    out = run_json()
    assert out["affected"] == ["shared", "api", "worker"]
    assert out["base"]["source"] == "local: merge-base with origin/main"
    assert out["head"] == head


def test_changed_from_subdirectory_finds_root_config(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"libs/shared/u.py": "changed"})
    monkeypatch.chdir(repo.path / "services")
    assert run_json()["affected"] == ["shared", "api", "worker"]


def test_changed_rename_across_components(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"services/api/m.py": None, "services/worker/m.py": "same content\n" * 20})
    monkeypatch.chdir(repo.path)
    assert run_json()["affected"] == ["api", "worker"]


def test_changed_deleted_file_counts(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"apps/web/main.ts": None})
    monkeypatch.chdir(repo.path)
    assert run_json()["affected"] == ["web"]


def test_changed_on_default_branch_is_empty(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    monkeypatch.chdir(repo.path)
    assert run_json()["affected"] == []


def test_changed_explicit_base(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"apps/web/x.ts": "a"})
    repo.commit({"libs/shared/u.py": "b"})
    monkeypatch.chdir(repo.path)
    assert run_json("--base", "HEAD~1")["affected"] == ["shared", "api", "worker"]


def test_changed_all(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    monkeypatch.chdir(repo.path)
    out = run_json("--all")
    assert out["affected"] == ["shared", "api", "worker", "web"]
    assert out["components"]["web"]["reasons"] == [{"kind": "forced"}]


def test_changed_outside_repo_is_exit_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "shouldirun.yaml").write_text(EXAMPLE_CONFIG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["changed"])
    assert result.exit_code == 2
    assert "not inside a git repository" in result.stderr


def test_changed_shallow_clone_exit_2(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = make_monorepo(repo)
    repo.commit({"libs/shared/u.py": "2"})
    repo.commit({"libs/shared/u.py": "3"})
    clone = repo.shallow_clone(tmp_path / "clone")
    monkeypatch.chdir(clone.path)
    result = runner.invoke(app, ["changed", "--base", first])
    assert result.exit_code == 2
    assert "fetch-depth: 0" in result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_files_still_skip_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "shouldirun.yaml").write_text(EXAMPLE_CONFIG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run_json("--files", "apps/web/a.ts")["affected"] == ["web"]


def test_force_push_warning_on_stderr_json_clean(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_monorepo(repo)
    repo.branch("other")
    unrelated = repo.commit({"apps/web/main.ts": "other"})
    repo.checkout("main")
    repo.branch("feat")
    repo.commit({"libs/shared/u.py": "feat"})
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", "--format", "json", "--base", unrelated])
    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["affected"] == ["shared", "api", "worker"]
    assert "warning: " in result.stderr


def add_unmatched_component(repo: Repo) -> None:
    repo.commit(
        {"shouldirun.yaml": EXAMPLE_CONFIG + '\n  ghost:\n    paths: ["services/ghost/**"]\n'}
    )


def test_validate_warns_in_repo(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    add_unmatched_component(repo)
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 0, result.stderr
    assert "warning: components.ghost.paths" in result.stderr
    assert "is valid" in result.stdout


def test_validate_strict_fails_on_warnings(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    add_unmatched_component(repo)
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["validate", "--strict"])
    assert result.exit_code == 1
    assert "4 warning(s) with --strict" in result.stderr


def test_validate_outside_repo_notes_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "shouldirun.yaml").write_text(EXAMPLE_CONFIG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 0, result.stderr
    assert "skipped checks against tracked files" in result.stderr


@pytest.mark.parametrize(
    "args",
    [
        ["--files", "a/x", "--all"],
        ["--files", "a/x", "--base", "HEAD"],
        ["--all", "--base", "HEAD"],
    ],
)
def test_conflicting_change_sources_are_usage_errors(
    args: list[str], repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_monorepo(repo)
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", *args])
    assert result.exit_code == 1
    assert "only one of --files, --all and --base" in result.stderr


def github_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, event: str, payload: object
) -> None:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))


def test_cli_github_push(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    main_sha = make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"libs/shared/u.py": "changed"})
    github_env(monkeypatch, tmp_path, "push", {"before": main_sha})
    monkeypatch.chdir(repo.path)
    out = run_json()
    assert out["affected"] == ["shared", "api", "worker"]
    assert out["base"]["source"] == "github: push before"


def test_cli_unknown_base_falls_back_to_all(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_monorepo(repo)
    github_env(monkeypatch, tmp_path, "workflow_dispatch", {})
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", "--format", "json"])
    assert result.exit_code == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["affected"] == ["shared", "api", "worker", "web"]
    assert out["components"]["web"]["reasons"][0]["kind"] == "fallback"
    assert "warning: could not determine the base commit" in result.stderr


def test_cli_unknown_base_error_setting(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_monorepo(repo)
    repo.commit(
        {
            "shouldirun.yaml": EXAMPLE_CONFIG.replace(
                "on_unknown_base: all", "on_unknown_base: error"
            )
        }
    )
    github_env(monkeypatch, tmp_path, "workflow_dispatch", {})
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed"])
    assert result.exit_code == 2
    assert "could not determine the base commit: github event 'workflow_dispatch'" in result.stderr


def test_cli_azure_ci_uses_patched_http(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    main_sha = make_monorepo(repo)
    repo.commit({"apps/web/main.ts": "changed"})
    for key, value in {
        "TF_BUILD": "True",
        "BUILD_REASON": "IndividualCI",
        "SYSTEM_COLLECTIONURI": "https://dev.azure.com/org/",
        "SYSTEM_TEAMPROJECT": "p",
        "SYSTEM_DEFINITIONID": "1",
        "BUILD_SOURCEBRANCH": "refs/heads/main",
        "SYSTEM_ACCESSTOKEN": "tok",
    }.items():
        monkeypatch.setenv(key, value)
    body = json.dumps({"count": 1, "value": [{"sourceVersion": main_sha, "buildNumber": "42"}]})
    monkeypatch.setattr("shouldirun.cli.urllib_get", lambda url, headers: body.encode())
    monkeypatch.chdir(repo.path)
    out = run_json()
    assert out["affected"] == ["web"]
    assert out["base"]["source"] == "azure: last successful build 42"


def test_cli_format_azure(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"apps/web/main.ts": "changed"})
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", "--format", "azure"])
    assert result.exit_code == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines
    assert all(line.startswith("##vso[") for line in lines)
    assert "##vso[task.setvariable variable=web;isOutput=true]true" in lines
    assert "Component" in result.stderr


def test_cli_format_github(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    repo.branch("feat")
    repo.commit({"apps/web/main.ts": "changed"})
    out = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", "--format", "github"])
    assert result.exit_code == 0, result.stderr
    assert 'components=["web"]' in out.read_text(encoding="utf-8")
    assert "##vso" not in result.stdout


def test_cli_format_github_without_output_env(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    make_monorepo(repo)
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", "--format", "github"])
    assert result.exit_code == 1
    assert "GITHUB_OUTPUT is not set" in result.stderr


def test_cli_azure_warning_goes_to_stdout_as_logissue(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_monorepo(repo)
    repo.branch("other")
    unrelated = repo.commit({"apps/web/main.ts": "other"})
    repo.checkout("main")
    repo.branch("feat")
    repo.commit({"libs/shared/u.py": "feat"})
    monkeypatch.chdir(repo.path)
    result = runner.invoke(app, ["changed", "--format", "azure", "--base", unrelated])
    assert result.exit_code == 0, result.stderr
    assert result.stdout.startswith("##vso[task.logissue type=warning]base ")
