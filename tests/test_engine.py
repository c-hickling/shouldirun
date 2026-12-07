from hypothesis import given
from hypothesis import strategies as st

from shouldirun.config import Config, parse_config
from shouldirun.engine import dependents, detect, detect_all, detect_fallback
from shouldirun.model import (
    DependencyReason,
    DirectReason,
    FallbackReason,
    ForcedReason,
    GlobalReason,
)

CFG = parse_config(
    {
        "version": 1,
        "global_triggers": ["azure-pipelines.yml", "uv.lock"],
        "components": {
            "shared": {"paths": ["libs/shared/**"]},
            "api": {"paths": ["services/api/**"], "depends_on": ["shared"]},
            "worker": {"paths": ["services/worker/**"], "depends_on": ["shared"]},
            "web": {"paths": ["apps/web/**"], "ignore": ["apps/web/**/*.md"]},
            "gateway": {"paths": ["services/gateway/**"], "depends_on": ["api"]},
        },
    },
    source="t.yaml",
)


def reasons(cfg: Config, files: list[str], name: str) -> tuple[object, ...]:
    result = detect(cfg, files)
    return next(c.reasons for c in result.components if c.name == name)


def test_direct_change_affects_owner_only() -> None:
    d = detect(CFG, ["apps/web/main.ts"])
    assert d.affected == ("web",)
    assert reasons(CFG, ["apps/web/main.ts"], "web") == (DirectReason(("apps/web/main.ts",)),)


def test_shared_change_expands_transitively() -> None:
    files = ["libs/shared/u.py"]
    assert detect(CFG, files).affected == ("shared", "api", "worker", "gateway")
    assert reasons(CFG, files, "api") == (DependencyReason("shared"),)
    assert reasons(CFG, files, "gateway") == (DependencyReason("api"),)


def test_directly_affected_gets_no_dependency_reason() -> None:
    files = ["libs/shared/u.py", "services/api/a.py"]
    assert reasons(CFG, files, "api") == (DirectReason(("services/api/a.py",)),)


def test_diamond_dependency_affected_once() -> None:
    diamond = parse_config(
        {
            "version": 1,
            "components": {
                "base": {"paths": ["base/**"]},
                "left": {"paths": ["left/**"], "depends_on": ["base"]},
                "right": {"paths": ["right/**"], "depends_on": ["base"]},
                "top": {"paths": ["top/**"], "depends_on": ["left", "right"]},
            },
        },
        source="t.yaml",
    )
    d = detect(diamond, ["base/x"])
    assert d.affected == ("base", "left", "right", "top")
    assert reasons(diamond, ["base/x"], "top") == (DependencyReason("left"),)


def test_global_trigger_affects_everything() -> None:
    files = ["uv.lock", "apps/web/main.ts"]
    d = detect(CFG, files)
    assert d.affected == ("shared", "api", "worker", "web", "gateway")
    assert reasons(CFG, files, "web") == (
        DirectReason(("apps/web/main.ts",)),
        GlobalReason(("uv.lock",)),
    )
    assert reasons(CFG, files, "shared") == (GlobalReason(("uv.lock",)),)


def test_ignored_only_change_affects_nothing() -> None:
    d = detect(CFG, ["apps/web/docs/a.md"])
    assert d.affected == ()
    assert d.unowned_files == ("apps/web/docs/a.md",)


def test_unowned_files_reported() -> None:
    d = detect(CFG, ["README.md", "libs/shared/u.py"])
    assert d.unowned_files == ("README.md",)


def test_files_are_normalized_and_deduplicated() -> None:
    d = detect(CFG, ["./libs/shared/u.py", "libs\\shared\\u.py", ""])
    assert d.changed_files == ("libs/shared/u.py",)


def test_no_files_nothing_affected() -> None:
    d = detect(CFG, [])
    assert d.affected == ()
    assert all(not c.affected for c in d.components)


def test_dependents_reverse_graph() -> None:
    assert dependents(CFG) == {
        "shared": ["api", "worker"],
        "api": ["gateway"],
        "worker": [],
        "web": [],
        "gateway": [],
    }


PATHS = [
    "libs/shared/u.py",
    "services/api/a.py",
    "services/worker/w.py",
    "services/gateway/g.py",
    "apps/web/main.ts",
    "apps/web/x.md",
    "README.md",
    "docs/guide.md",
]


@given(st.lists(st.sampled_from(PATHS)))
def test_expansion_is_closed_and_deterministic(files: list[str]) -> None:
    d = detect(CFG, files)
    affected = set(d.affected)
    reverse = dependents(CFG)
    for c in affected:
        assert set(reverse[c]) <= affected
    assert set(detect(CFG, list(reversed(files))).affected) == affected


def test_detect_all_forces_everything() -> None:
    d = detect_all(CFG)
    assert d.affected == ("shared", "api", "worker", "web", "gateway")
    assert all(c.reasons == (ForcedReason(),) for c in d.components)
    assert d.changed_files == ()


def test_detect_fallback_marks_everything() -> None:
    d = detect_fallback(CFG, "no successful build yet")
    assert d.affected == ("shared", "api", "worker", "web", "gateway")
    assert all(c.reasons == (FallbackReason("no successful build yet"),) for c in d.components)
