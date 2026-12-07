import json
import subprocess
import sys
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from shouldirun import __version__
from shouldirun.cli import app, main

runner = CliRunner()


def test_version_flag_prints_name_and_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout == f"shouldirun {__version__}\n"


def test_version_matches_package_metadata() -> None:
    assert __version__ == "0.1.0.dev0"


def test_no_arguments_shows_help_and_exits_zero() -> None:
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "Usage" in result.stdout


def test_python_dash_m_runs_cli() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "shouldirun", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"shouldirun {__version__}"


def test_main_entry_point_runs_app(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["shouldirun", "--version"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0
    assert capsys.readouterr().out == f"shouldirun {__version__}\n"


EXAMPLE = "examples/monorepo/shouldirun.yaml"

CYCLE_YAML = """\
version: 1
components:
  a: {paths: ["a/**"], depends_on: [b]}
  b: {paths: ["b/**"], depends_on: [a]}
"""


def test_changed_table_shows_dependency_expansion() -> None:
    result = runner.invoke(app, ["changed", "--config", EXAMPLE, "--files", "libs/shared/x.py"])
    assert result.exit_code == 0, result.stderr
    for expected in ("shared", "api", "worker", "depends on shared"):
        assert expected in result.stdout


def test_changed_json() -> None:
    result = runner.invoke(
        app,
        ["changed", "--config", EXAMPLE, "--files", "libs/shared/x.py", "--format", "json"],
    )
    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["affected"] == ["shared", "api", "worker"]


def test_changed_repeatable_files() -> None:
    result = runner.invoke(
        app,
        [
            "changed",
            "--config",
            EXAMPLE,
            "--files",
            "apps/web/a.ts",
            "--files",
            "services/api/b.py",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["affected"] == ["api", "web"]


def test_changed_without_files_is_usage_error() -> None:
    result = runner.invoke(app, ["changed", "--config", EXAMPLE])
    assert result.exit_code == 1
    assert "--files" in result.stderr


def test_missing_config_is_clean_error() -> None:
    result = runner.invoke(app, ["changed", "--config", "nope.yaml", "--files", "a"])
    assert result.exit_code == 1
    assert "config file not found" in result.stderr
    assert "Traceback" not in result.stdout + result.stderr


def test_invalid_config_exits_1(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text(CYCLE_YAML, encoding="utf-8")
    result = runner.invoke(app, ["changed", "--config", str(p), "--files", "a/x"])
    assert result.exit_code == 1
    assert "dependency cycle" in result.stderr


def test_validate_ok() -> None:
    result = runner.invoke(app, ["validate", "--config", EXAMPLE])
    assert result.exit_code == 0, result.stderr
    assert "is valid (4 components)" in result.stdout


def test_validate_bad(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text(
        "version: 1\ncomponents:\n  a: {paths: [a], depends_on: [nope]}\n", encoding="utf-8"
    )
    result = runner.invoke(app, ["validate", "--config", str(p)])
    assert result.exit_code == 1
    assert "unknown component 'nope'" in result.stderr


def test_graph_text() -> None:
    result = runner.invoke(app, ["graph", "--config", EXAMPLE])
    assert result.exit_code == 0, result.stderr
    assert "api -> shared" in result.stdout


def test_unexpected_error_exits_3(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("shouldirun.cli.detect", boom)
    result = runner.invoke(app, ["changed", "--config", EXAMPLE, "--files", "a"])
    assert result.exit_code == 3
    assert "internal error: boom" in result.stderr


def test_default_config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "shouldirun.yaml").write_text(
        "version: 1\ncomponents:\n  a: {paths: ['a/**']}\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["changed", "--files", "a/x", "--format", "json"])
    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["affected"] == ["a"]


@pytest.mark.parametrize(
    "args",
    [["changed", "--format", "xml", "--files", "a"], ["changed", "--bogus"], ["nonexistent"]],
)
def test_usage_errors_exit_1(
    args: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["shouldirun", *args])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_main_propagates_command_exit_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["shouldirun", "validate", "--config", "nope.yaml"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert "config file not found" in capsys.readouterr().err


def test_main_success_exits_0(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["shouldirun", "validate", "--config", EXAMPLE])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0


def test_files_value_with_newlines_is_split() -> None:
    result = runner.invoke(
        app,
        [
            "changed",
            "--config",
            EXAMPLE,
            "--files",
            "apps/web/a.ts\r\nservices/api/a.py\n",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["affected"] == ["api", "web"]
    assert out["changed_files"] == ["apps/web/a.ts", "services/api/a.py"]


def test_abort_exits_1(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def aborted(*args: object, **kwargs: object) -> None:
        raise typer.Abort()

    monkeypatch.setattr("shouldirun.cli.app", aborted)
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert capsys.readouterr().err == "error: aborted\n"
