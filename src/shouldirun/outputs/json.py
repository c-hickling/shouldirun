"""Stable, versioned JSON output."""

import json
from typing import Any, TextIO

from shouldirun.model import DependencyReason, Detection, Reason

SCHEMA_VERSION = 1


def _reason(reason: Reason) -> dict[str, Any]:
    if isinstance(reason, DependencyReason):
        return {"kind": reason.kind, "via": reason.via}
    return {"kind": reason.kind, "files": list(reason.files)}


def to_dict(detection: Detection) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "base": None,  # filled in once git-based detection lands (Phase 2)
        "head": None,
        "changed_files": list(detection.changed_files),
        "unowned_files": list(detection.unowned_files),
        "affected": list(detection.affected),
        "components": {
            c.name: {"affected": c.affected, "reasons": [_reason(r) for r in c.reasons]}
            for c in detection.components
        },
    }


def render_json(detection: Detection, out: TextIO) -> None:
    out.write(json.dumps(to_dict(detection), indent=2) + "\n")
