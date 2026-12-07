"""GitHub Actions output: step outputs in $GITHUB_OUTPUT and a job summary."""

import json
from pathlib import Path

from shouldirun.model import Detection
from shouldirun.outputs.table import describe_reason


def _escape(text: str) -> str:
    """Escape workflow-command data so it can't end the command or start a new one."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def summary_markdown(detection: Detection) -> str:
    rows = [
        "| Component | Affected | Reason |",
        "| --- | --- | --- |",
        *(
            "| {} | {} | {} |".format(
                c.name,
                "✓" if c.affected else "-",
                "; ".join(describe_reason(r) for r in c.reasons).replace("|", "\\|"),
            )
            for c in detection.components
        ),
    ]
    return "### shouldirun\n\n" + "\n".join(rows) + "\n"


def render_github(detection: Detection, output_path: Path, summary_path: Path | None) -> None:
    lines = [f"{c.name}={'true' if c.affected else 'false'}" for c in detection.components]
    lines.append(f"any={'true' if detection.affected else 'false'}")
    lines.append(f"components={json.dumps(list(detection.affected), separators=(',', ':'))}")
    with output_path.open("a", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    if summary_path is not None:
        with summary_path.open("a", encoding="utf-8") as summary:
            summary.write(summary_markdown(detection))


def github_warning(message: str) -> str:
    return f"::warning::{_escape(message)}"
