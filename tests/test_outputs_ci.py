import io
from pathlib import Path

from shouldirun.model import ComponentResult, Detection
from shouldirun.outputs.azure import azure_warning, render_azure
from shouldirun.outputs.github import github_warning, render_github
from tests.test_outputs import D

EMPTY = Detection(
    components=(ComponentResult("web", False, ()),), changed_files=(), unowned_files=()
)


def test_render_azure_exact() -> None:
    buf = io.StringIO()
    render_azure(D, buf)
    assert buf.getvalue() == (
        "##vso[task.setvariable variable=shared;isOutput=true]true\n"
        "##vso[task.setvariable variable=api;isOutput=true]true\n"
        "##vso[task.setvariable variable=web;isOutput=true]false\n"
        "##vso[task.setvariable variable=any;isOutput=true]true\n"
        '##vso[task.setvariable variable=affected;isOutput=true]["shared","api"]\n'
    )


def test_azure_warning_escapes() -> None:
    assert azure_warning("a\nb]c;d%e") == "##vso[task.logissue type=warning]a%0Ab%5Dc%3Bd%AZP25e"


def test_render_github_appends_outputs(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.write_text("x=1\n", encoding="utf-8")
    render_github(D, out, None)
    assert out.read_text(encoding="utf-8") == (
        'x=1\nshared=true\napi=true\nweb=false\nany=true\ncomponents=["shared","api"]\n'
    )


def test_render_github_writes_step_summary(tmp_path: Path) -> None:
    summary = tmp_path / "summary.md"
    render_github(D, tmp_path / "out", summary)
    assert "| shared | ✓ | changed: libs/shared/u.py |" in summary.read_text(encoding="utf-8")


def test_github_warning_escapes() -> None:
    assert github_warning("a\nb%") == "::warning::a%0Ab%25"


def test_empty_affected(tmp_path: Path) -> None:
    buf = io.StringIO()
    render_azure(EMPTY, buf)
    assert "variable=any;isOutput=true]false" in buf.getvalue()
    assert "variable=affected;isOutput=true][]" in buf.getvalue()
    out = tmp_path / "out"
    render_github(EMPTY, out, None)
    assert "any=false\ncomponents=[]\n" in out.read_text(encoding="utf-8")
