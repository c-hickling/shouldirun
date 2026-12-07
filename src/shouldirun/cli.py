"""Command-line interface for shouldirun."""

import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from shouldirun import __version__
from shouldirun.checks import config_warnings
from shouldirun.ci import changed_files, resolve_base
from shouldirun.ci.http import urllib_get
from shouldirun.config import Config, load_config
from shouldirun.engine import detect, detect_all, detect_fallback
from shouldirun.errors import GitError, ShouldirunError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.outputs.azure import azure_warning, render_azure
from shouldirun.outputs.github import github_warning, render_github
from shouldirun.outputs.graph import render_graph_text
from shouldirun.outputs.json import render_json
from shouldirun.outputs.table import render_table

app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Tell CI which monorepo components changed.",
)

CONFIG_NAME = "shouldirun.yaml"

# Base class of Click's usage and parameter errors. Typer >=0.2x vendors Click and older
# Typer uses the click package, so find it through a public Typer class rather than importing.
_CLICK_EXCEPTION: type[Exception] = next(
    c for c in typer.BadParameter.__mro__ if c.__name__ == "ClickException"
)

ConfigOption = Annotated[
    Path | None,
    typer.Option(
        "--config",
        help=f"Path to the config file. [default: <repo root>/{CONFIG_NAME}]",
        show_default=False,
    ),
]


class OutputFormat(StrEnum):
    table = "table"
    json = "json"
    azure = "azure"
    github = "github"


class GraphFormat(StrEnum):
    text = "text"


def _load(explicit: Path | None, git: Git | None) -> tuple[Path, Config]:
    """Load the config: ``--config`` as given, else at the repo root, else in the cwd."""
    path = explicit or (git.root / CONFIG_NAME if git else Path(CONFIG_NAME))
    return path, load_config(path)


def _warn(message: str) -> None:
    typer.echo(f"warning: {message}", err=True)


def _warner(output_format: OutputFormat) -> Callable[[str], None]:
    """Warnings in the CI system's own syntax, so they show up as annotations."""
    if output_format is OutputFormat.azure:
        return lambda message: typer.echo(azure_warning(message))
    if output_format is OutputFormat.github:
        return lambda message: typer.echo(github_warning(message))
    return _warn


@contextmanager
def _errors() -> Iterator[None]:
    """Turn expected errors into a one-line message and their exit code."""
    try:
        yield
    except ShouldirunError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(exc.exit_code) from None
    except Exception as exc:
        typer.echo(f"internal error: {exc}", err=True)
        raise typer.Exit(3) from None


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"shouldirun {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_print_version,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Tell CI which monorepo components changed."""
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()


@app.command()
def changed(
    files: Annotated[
        list[str] | None,
        typer.Option("--files", help="A changed file (repeatable). Skips git."),
    ] = None,
    all_: Annotated[
        bool, typer.Option("--all", help="Mark every component affected. Skips git.")
    ] = False,
    base: Annotated[
        str | None,
        typer.Option("--base", help="Compare against this ref instead of the default branch."),
    ] = None,
    output_format: Annotated[
        OutputFormat, typer.Option("--format", help="Output format.")
    ] = OutputFormat.table,
    config: ConfigOption = None,
) -> None:
    """List the components affected by the changes on this branch, and why."""
    with _errors():
        # Silently preferring one source would drop the others; --files with --all would
        # under-build. Make the conflict an error instead.
        if sum((files is not None, all_, base is not None)) > 1:
            raise ShouldirunError("use only one of --files, --all and --base")
        github_output = os.environ.get("GITHUB_OUTPUT")
        if output_format is OutputFormat.github and not github_output:
            raise ShouldirunError(
                "GITHUB_OUTPUT is not set; --format github only works inside GitHub Actions"
            )
        warn = _warner(output_format)
        git = Git.discover(Path.cwd())
        _, cfg = _load(config, git)
        if files is not None:
            # A value may hold several paths, e.g. --files "$(git diff --name-only ...)".
            paths = [line for value in files for line in value.splitlines()]
            detection = detect(cfg, paths)
        elif all_:
            detection = detect_all(cfg)
        else:
            if git is None:
                raise GitError(
                    "not inside a git repository (or git is not installed); pass --files or --all"
                )
            try:
                base_ref = resolve_base(git, cfg.settings, base, os.environ, urllib_get)
                files_changed = changed_files(git, base_ref, warn)
            except UnknownBaseError as exc:
                if cfg.settings.on_unknown_base != "all":
                    raise GitError(f"could not determine the base commit: {exc.why}") from None
                warn(
                    f"could not determine the base commit ({exc.why}); marking every "
                    "component affected (settings.on_unknown_base: all)"
                )
                detection = detect_fallback(cfg, exc.why)
            else:
                detection = replace(detect(cfg, files_changed), base=base_ref, head=git.head())
        if output_format is OutputFormat.json:
            render_json(detection, sys.stdout)
        elif output_format is OutputFormat.table:
            render_table(detection, Console(highlight=False))
        else:
            # Machine output for the CI system; the human-readable table goes to stderr.
            render_table(detection, Console(stderr=True, highlight=False))
            if output_format is OutputFormat.azure:
                render_azure(detection, sys.stdout)
            else:
                summary = os.environ.get("GITHUB_STEP_SUMMARY")
                render_github(
                    detection, Path(str(github_output)), Path(summary) if summary else None
                )


@app.command()
def validate(
    strict: Annotated[bool, typer.Option("--strict", help="Treat warnings as errors.")] = False,
    config: ConfigOption = None,
) -> None:
    """Check the config file, and its patterns against the repo's tracked files."""
    with _errors():
        git = Git.discover(Path.cwd())
        path, cfg = _load(config, git)
        if git is None:
            typer.echo(
                "note: not inside a git repository; skipped checks against tracked files",
                err=True,
            )
            warnings = []
        else:
            warnings = config_warnings(cfg, git.ls_files())
        for warning in warnings:
            _warn(warning)
        if strict and warnings:
            raise ShouldirunError(f"{len(warnings)} warning(s) with --strict")
        typer.echo(f"{path} is valid ({len(cfg.components)} components)")


@app.command()
def graph(
    output_format: Annotated[
        GraphFormat, typer.Option("--format", help="Output format.")
    ] = GraphFormat.text,
    config: ConfigOption = None,
) -> None:
    """Print the component dependency graph."""
    with _errors():
        _, cfg = _load(config, Git.discover(Path.cwd()))
        typer.echo(render_graph_text(cfg), nl=False)


def main() -> None:
    """Console-script entry point. Usage errors exit 1; exit 2 is reserved for git errors."""
    try:
        code = app(standalone_mode=False)
    except _CLICK_EXCEPTION as exc:
        typer.echo(f"error: {exc}", err=True)
        sys.exit(1)
    except typer.Abort:
        typer.echo("error: aborted", err=True)
        sys.exit(1)
    sys.exit(code if isinstance(code, int) else 0)
