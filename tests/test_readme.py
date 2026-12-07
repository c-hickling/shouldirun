"""The README is user-facing documentation and the PyPI page: keep its examples honest."""

import re
from pathlib import Path

import yaml
from typer.testing import CliRunner

from shouldirun import __version__
from shouldirun.cli import app
from shouldirun.config import parse_config

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
FENCE = re.compile(r"^```(\w*)\n(.*?)^```", re.MULTILINE | re.DOTALL)


def _blocks(lang: str) -> list[str]:
    return [body for tag, body in FENCE.findall(README) if tag == lang]


def _first_content_line(block: str) -> str:
    for line in block.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if stripped:
            return stripped
    return ""


def test_yaml_config_examples_validate() -> None:
    configs = [b for b in _blocks("yaml") if _first_content_line(b) == "version: 1"]
    assert configs, "the README should show at least one shouldirun.yaml"
    for block in configs:
        parse_config(yaml.safe_load(block), source="README")


def _flags_by_command() -> dict[str, set[str]]:
    """Flags written after `shouldirun <command>` on the same line (up to a closing backtick)."""
    found: dict[str, set[str]] = {}
    for match in re.finditer(r"\bshouldirun (changed|validate|graph)\b([^`\n]*)", README):
        found.setdefault(match.group(1), set()).update(re.findall(r"--[\w-]+", match.group(2)))
    for match in re.finditer(r"\bshouldirun((?: --[\w-]+)+)", README):
        found.setdefault("", set()).update(re.findall(r"--[\w-]+", match.group(1)))
    return found


def test_cli_flags_in_readme_exist() -> None:
    found = _flags_by_command()
    assert found.get("changed"), "the README should show `shouldirun changed` with flags"
    runner = CliRunner()
    for command, flags in found.items():
        args = [command, "--help"] if command else ["--help"]
        result = runner.invoke(app, args, env={"COLUMNS": "200", "NO_COLOR": "1"})
        assert result.exit_code == 0, result.output
        for flag in flags:
            assert re.search(rf"{flag}\b", result.output), (
                f"`shouldirun {command} {flag}` is not a real flag"
            )


def test_readme_links_are_absolute() -> None:
    prose = FENCE.sub("", README)
    targets = re.findall(r"\]\(([^)\s]+)", prose)
    assert targets
    relative = [t for t in targets if not t.startswith(("https://", "http://", "#", "mailto:"))]
    assert relative == [], "relative links break on pypi.org"


def test_changelog_has_current_version() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = rf"^## \[{re.escape(__version__)}\] - \d{{4}}-\d{{2}}-\d{{2}}$"
    assert re.search(heading, changelog, re.MULTILINE), (
        f"CHANGELOG.md has no dated {__version__} entry"
    )
