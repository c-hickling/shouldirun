from collections.abc import Iterable
from typing import Any

import pytest

from shouldirun.checks import config_warnings
from shouldirun.config import Config, parse_config
from shouldirun.matching import compile_patterns

TRACKED = ["libs/shared/u.py", "apps/web/README.md", "uv.lock"]


def make(data: dict[str, object]) -> Config:
    return parse_config({"version": 1, **data}, source="t.yaml")


def test_no_warnings_when_everything_matches() -> None:
    cfg = make(
        {"global_triggers": ["uv.lock"], "components": {"shared": {"paths": ["libs/shared/**"]}}}
    )
    assert config_warnings(cfg, TRACKED) == []


def test_global_trigger_matching_nothing() -> None:
    cfg = make(
        {
            "global_triggers": ["azure-pipelines.yml"],
            "components": {"shared": {"paths": ["libs/shared/**"]}},
        }
    )
    assert config_warnings(cfg, TRACKED) == [
        "global_triggers: 'azure-pipelines.yml' matches no tracked files"
    ]


def test_component_pattern_matching_nothing() -> None:
    cfg = make({"components": {"api": {"paths": ["services/api/**"]}}})
    assert config_warnings(cfg, TRACKED) == [
        "components.api.paths: 'services/api/**' matches no tracked files"
    ]


def test_ignore_excludes_everything() -> None:
    cfg = make({"components": {"web": {"paths": ["apps/web/**"], "ignore": ["**/*.md"]}}})
    assert config_warnings(cfg, TRACKED) == [
        "components.web: ignore excludes every file matched by paths"
    ]


def test_pattern_compilation_does_not_scale_with_tracked_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def counting(patterns: Iterable[str]) -> Any:
        nonlocal calls
        calls += 1
        return compile_patterns(patterns)

    monkeypatch.setattr("shouldirun.checks.compile_patterns", counting)
    cfg = make({"components": {"web": {"paths": ["apps/web/**"], "ignore": ["**/*.md"]}}})

    def count(tracked: list[str]) -> int:
        nonlocal calls
        calls = 0
        config_warnings(cfg, tracked)
        return calls

    assert count(TRACKED) == count(TRACKED + [f"apps/web/f{i}.ts" for i in range(200)])
