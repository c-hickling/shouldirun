"""Work out which components are affected by a set of changed files.

Pure: no git, environment or filesystem access.
"""

from collections import deque
from collections.abc import Iterable

from shouldirun.config import Config
from shouldirun.matching import Matcher, normalize_path
from shouldirun.model import (
    ComponentResult,
    DependencyReason,
    Detection,
    DirectReason,
    FallbackReason,
    ForcedReason,
    GlobalReason,
    Reason,
)


def dependents(config: Config) -> dict[str, list[str]]:
    """Reverse dependency graph: component -> components that depend on it, in config order."""
    reverse: dict[str, list[str]] = {name: [] for name in config.components}
    for name, component in config.components.items():
        for dep in component.depends_on:
            reverse[dep].append(name)
    return reverse


def detect(config: Config, changed_files: Iterable[str]) -> Detection:
    files = list(dict.fromkeys(p for p in map(normalize_path, changed_files) if p))
    matcher = Matcher(config)

    global_files: list[str] = []
    direct: dict[str, list[str]] = {name: [] for name in config.components}
    unowned: list[str] = []
    for path in files:
        is_global = matcher.is_global_trigger(path)
        owners = matcher.owners(path)
        if is_global:
            global_files.append(path)
        for owner in owners:
            direct[owner].append(path)
        if not owners and not is_global:
            unowned.append(path)

    via: dict[str, str] = {}
    reverse = dependents(config)
    queue = deque(name for name, owned in direct.items() if owned)
    reached = set(queue)
    while queue:
        current = queue.popleft()
        for dependent in reverse[current]:
            if dependent not in reached:
                reached.add(dependent)
                via[dependent] = current
                queue.append(dependent)

    results = []
    for name in config.components:
        reasons: list[Reason] = []
        if direct[name]:
            reasons.append(DirectReason(tuple(direct[name])))
        if name in via:
            reasons.append(DependencyReason(via[name]))
        if global_files:
            reasons.append(GlobalReason(tuple(global_files)))
        results.append(ComponentResult(name=name, affected=bool(reasons), reasons=tuple(reasons)))

    return Detection(
        components=tuple(results),
        changed_files=tuple(files),
        unowned_files=tuple(unowned),
    )


def _everything(config: Config, reason: Reason) -> Detection:
    return Detection(
        components=tuple(
            ComponentResult(name=name, affected=True, reasons=(reason,))
            for name in config.components
        ),
        changed_files=(),
        unowned_files=(),
    )


def detect_all(config: Config) -> Detection:
    """Mark every component affected (``--all``), without looking at any files."""
    return _everything(config, ForcedReason())


def detect_fallback(config: Config, why: str) -> Detection:
    """Mark every component affected because the base commit is unknown (§6.5)."""
    return _everything(config, FallbackReason(why))
