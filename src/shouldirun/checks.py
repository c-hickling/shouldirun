"""Config checks that need the repository's tracked files (``validate``). Pure."""

from collections.abc import Sequence

from shouldirun.config import Config
from shouldirun.matching import compile_patterns


def _matches_any(pattern: str, tracked: Sequence[str]) -> bool:
    spec = compile_patterns([pattern])
    return any(spec.match_file(path) for path in tracked)


def config_warnings(config: Config, tracked: Sequence[str]) -> list[str]:
    """Patterns that match no tracked file, and components whose ignore leaves nothing."""
    warnings = [
        f"global_triggers: '{p}' matches no tracked files"
        for p in config.global_triggers
        if not _matches_any(p, tracked)
    ]
    for name, component in config.components.items():
        warnings.extend(
            f"components.{name}.paths: '{p}' matches no tracked files"
            for p in component.paths
            if not _matches_any(p, tracked)
        )
        paths = compile_patterns(component.paths)
        owned = [f for f in tracked if paths.match_file(f)]
        ignore = compile_patterns(component.ignore)
        if component.ignore and owned and all(ignore.match_file(f) for f in owned):
            warnings.append(f"components.{name}: ignore excludes every file matched by paths")
    return warnings
