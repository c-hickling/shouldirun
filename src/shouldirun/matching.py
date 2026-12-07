"""Map changed files to components using root-anchored gitignore-style patterns."""

# Postponed annotations: PathSpec is only generic from pathspec 1.1, and we support 1.0.
from __future__ import annotations

from collections.abc import Iterable

import pathspec

from shouldirun.config import Config


def anchor(pattern: str) -> str:
    """Anchor a pattern to the repo root unless it already is, or starts with ``**/``."""
    if pattern.startswith(("/", "**/")):
        return pattern
    return "/" + pattern


def normalize_path(path: str) -> str:
    """Turn a user- or git-supplied path into a POSIX, repo-relative path."""
    path = path.rstrip("\r").replace("\\", "/")
    while path.startswith(("./", "/")):
        path = path[2:] if path.startswith("./") else path[1:]
    return path


def compile_patterns(patterns: Iterable[str]) -> pathspec.PathSpec[pathspec.Pattern]:
    """Compile root-anchored gitignore-style patterns."""
    return pathspec.PathSpec.from_lines("gitignore", [anchor(p) for p in patterns])


class Matcher:
    """Precompiled patterns for one config."""

    def __init__(self, config: Config) -> None:
        self._global = compile_patterns(config.global_triggers)
        self._components = [
            (name, compile_patterns(c.paths), compile_patterns(c.ignore))
            for name, c in config.components.items()
        ]

    def is_global_trigger(self, path: str) -> bool:
        return self._global.match_file(path)

    def owners(self, path: str) -> list[str]:
        """Components owning ``path`` after their ignore rules, in config order."""
        return [
            name
            for name, paths, ignore in self._components
            if paths.match_file(path) and not ignore.match_file(path)
        ]
