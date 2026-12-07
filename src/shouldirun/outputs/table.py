"""Human-readable table output."""

from rich.console import Console
from rich.table import Table

from shouldirun.model import DependencyReason, Detection, DirectReason, Reason


def _files(files: tuple[str, ...]) -> str:
    more = f" (+{len(files) - 1} more)" if len(files) > 1 else ""
    return files[0] + more


def describe_reason(reason: Reason) -> str:
    if isinstance(reason, DirectReason):
        return f"changed: {_files(reason.files)}"
    if isinstance(reason, DependencyReason):
        return f"depends on {reason.via}"
    return f"global trigger: {_files(reason.files)}"


def render_table(detection: Detection, console: Console) -> None:
    table = Table("Component", "Affected", "Reason")
    for c in detection.components:
        table.add_row(
            c.name,
            "✓" if c.affected else "-",
            "; ".join(describe_reason(r) for r in c.reasons),
        )
    console.print(table)
    console.print(
        f"{len(detection.changed_files)} changed files, "
        f"{len(detection.affected)} of {len(detection.components)} components affected"
    )
    if detection.unowned_files:
        console.print(f"Unowned files (affect nothing): {', '.join(detection.unowned_files)}")
