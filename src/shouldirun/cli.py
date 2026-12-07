"""Command-line interface for shouldirun."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from shouldirun import __version__
from shouldirun.config import load_config
from shouldirun.engine import detect
from shouldirun.errors import ShouldirunError
from shouldirun.outputs.graph import render_graph_text
from shouldirun.outputs.json import render_json
from shouldirun.outputs.table import render_table

app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Tell CI which monorepo components changed.",
)

DEFAULT_CONFIG = Path("shouldirun.yaml")

# Base class of Click's usage and parameter errors. Typer >=0.2x vendors Click and older
# Typer uses the click package, so find it through a public Typer class rather than importing.
_CLICK_EXCEPTION: type[Exception] = next(
    c for c in typer.BadParameter.__mro__ if c.__name__ == "ClickException"
)

ConfigOption = Annotated[
    Path, typer.Option("--config", help="Path to the config file.", show_default=True)
]


class OutputFormat(StrEnum):
    table = "table"
    json = "json"


class GraphFormat(StrEnum):
    text = "text"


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
    output_format: Annotated[
        OutputFormat, typer.Option("--format", help="Output format.")
    ] = OutputFormat.table,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """List the components affected by the changed files, and why."""
    with _errors():
        if files is None:
            raise ShouldirunError("git-based detection is not available yet; pass --files")
        # A value may hold several paths, e.g. --files "$(git diff --name-only ...)".
        paths = [line for value in files for line in value.splitlines()]
        detection = detect(load_config(config), paths)
        if output_format is OutputFormat.json:
            render_json(detection, sys.stdout)
        else:
            render_table(detection, Console(highlight=False))


@app.command()
def validate(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """Check the config file for errors."""
    with _errors():
        loaded = load_config(config)
        typer.echo(f"{config} is valid ({len(loaded.components)} components)")


@app.command()
def graph(
    output_format: Annotated[
        GraphFormat, typer.Option("--format", help="Output format.")
    ] = GraphFormat.text,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """Print the component dependency graph."""
    with _errors():
        typer.echo(render_graph_text(load_config(config)), nl=False)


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
