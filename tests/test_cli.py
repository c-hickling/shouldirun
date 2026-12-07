import subprocess
import sys

import pytest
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
