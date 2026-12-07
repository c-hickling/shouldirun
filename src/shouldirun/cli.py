"""Command-line interface for shouldirun."""

from typing import Annotated

import typer

from shouldirun import __version__

app = typer.Typer(
    add_completion=False,
    help="Tell CI which monorepo components changed.",
)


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


def main() -> None:
    app()
