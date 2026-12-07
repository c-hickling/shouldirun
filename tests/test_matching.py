import pytest

from shouldirun.config import Config, parse_config
from shouldirun.matching import Matcher, anchor, normalize_path


def make(components: dict[str, object], global_triggers: list[str] | None = None) -> Config:
    data: dict[str, object] = {"version": 1, "components": components}
    if global_triggers is not None:
        data["global_triggers"] = global_triggers
    return parse_config(data, source="t.yaml")


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("uv.lock", "/uv.lock"),
        ("/uv.lock", "/uv.lock"),
        ("**/uv.lock", "**/uv.lock"),
        ("services/api/**", "/services/api/**"),
    ],
)
def test_anchor(pattern: str, expected: str) -> None:
    assert anchor(pattern) == expected


@pytest.mark.parametrize(
    "path", ["./services/api/a.py", "services\\api\\a.py", "/services/api/a.py"]
)
def test_normalize_path(path: str) -> None:
    assert normalize_path(path) == "services/api/a.py"


def test_root_pattern_does_not_match_nested() -> None:
    m = Matcher(make({"a": {"paths": ["a/**"]}}, global_triggers=["uv.lock"]))
    assert m.is_global_trigger("uv.lock")
    assert not m.is_global_trigger("sub/uv.lock")


def test_double_star_prefix_matches_any_depth() -> None:
    m = Matcher(make({"a": {"paths": ["a/**"]}}, global_triggers=["**/uv.lock"]))
    assert m.is_global_trigger("uv.lock")
    assert m.is_global_trigger("sub/uv.lock")


def test_bare_directory_pattern_matches_contents() -> None:
    m = Matcher(make({"api": {"paths": ["services/api"]}}))
    assert m.owners("services/api/x/y.py") == ["api"]


def test_ignore_removes_file_for_that_component_only() -> None:
    m = Matcher(
        make(
            {
                "web": {"paths": ["apps/web/**"], "ignore": ["apps/web/**/*.md"]},
                "docs": {"paths": ["**/*.md"]},
            }
        )
    )
    assert m.owners("apps/web/README.md") == ["docs"]
    assert m.owners("apps/web/main.ts") == ["web"]


def test_file_with_several_owners() -> None:
    m = Matcher(make({"b": {"paths": ["libs/**"]}, "a": {"paths": ["libs/**"]}}))
    assert m.owners("libs/x.py") == ["b", "a"]


def test_normalize_path_strips_carriage_return() -> None:
    assert normalize_path("uv.lock\r") == "uv.lock"
