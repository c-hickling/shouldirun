"""Stable, versioned JSON output."""

import json
from typing import Any, TextIO

from shouldirun.model import DependencyReason, Detection, FallbackReason, ForcedReason, Reason

SCHEMA_VERSION = 1


def _reason(reason: Reason) -> dict[str, Any]:
    if isinstance(reason, DependencyReason):
        return {"kind": reason.kind, "via": reason.via}
    if isinstance(reason, ForcedReason):
        return {"kind": reason.kind}
    if isinstance(reason, FallbackReason):
        return {"kind": reason.kind, "why": reason.why}
    return {"kind": reason.kind, "files": list(reason.files)}


def to_dict(detection: Detection) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "base": (
            {"sha": detection.base.sha, "source": detection.base.source} if detection.base else None
        ),
        "head": detection.head,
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
