"""Human-readable table output."""

from rich.console import Console
from rich.table import Table

from shouldirun.model import (
    DependencyReason,
    Detection,
    DirectReason,
    FallbackReason,
    ForcedReason,
    Reason,
)


def _files(files: tuple[str, ...]) -> str:
    more = f" (+{len(files) - 1} more)" if len(files) > 1 else ""
    return files[0] + more


def describe_reason(reason: Reason) -> str:
    if isinstance(reason, DirectReason):
        return f"changed: {_files(reason.files)}"
    if isinstance(reason, DependencyReason):
        return f"depends on {reason.via}"
    if isinstance(reason, ForcedReason):
        return "forced (--all)"
    if isinstance(reason, FallbackReason):
        return f"fallback: {reason.why}"
    return f"global trigger: {_files(reason.files)}"


def render_table(detection: Detection, console: Console) -> None:
    table = Table("Component", "Affected")
    # CI logs are not terminals; Rich assumes 80 columns there. Wrap, never truncate, paths.
    table.add_column("Reason", overflow="fold")
    for c in detection.components:
        table.add_row(
            c.name,
            "✓" if c.affected else "-",
            "; ".join(describe_reason(r) for r in c.reasons),
        )
    console.print(table)
    n_files = len(detection.changed_files)
    console.print(
        f"{n_files} changed file{'' if n_files == 1 else 's'}, "
        f"{len(detection.affected)} of {len(detection.components)} components affected",
        overflow="fold",
    )
    if detection.base:
        head = f", head {detection.head[:7]}" if detection.head else ""
        console.print(
            f"base {detection.base.sha[:7]} ({detection.base.source}){head}", overflow="fold"
        )
    if detection.unowned_files:
        console.print(
            f"Unowned files (affect nothing): {', '.join(detection.unowned_files)}",
            overflow="fold",
        )
