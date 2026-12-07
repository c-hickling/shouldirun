"""Azure Pipelines output: one output variable per component, via ##vso logging commands."""

import json
from typing import TextIO

from shouldirun.model import Detection


def _escape(text: str) -> str:
    """Escape logging-command data so it can't end the command or start a new one."""
    return (
        text.replace("%", "%AZP25")
        .replace("\r", "%0D")
        .replace("\n", "%0A")
        .replace("]", "%5D")
        .replace(";", "%3B")
    )


def _set(name: str, value: str) -> str:
    return f"##vso[task.setvariable variable={name};isOutput=true]{value}\n"


def render_azure(detection: Detection, out: TextIO) -> None:
    for c in detection.components:
        out.write(_set(c.name, "true" if c.affected else "false"))
    out.write(_set("any", "true" if detection.affected else "false"))
    out.write(_set("affected", json.dumps(list(detection.affected), separators=(",", ":"))))


def azure_warning(message: str) -> str:
    return f"##vso[task.logissue type=warning]{_escape(message)}"
