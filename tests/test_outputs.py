import io
import json
from dataclasses import replace

import pytest
from rich.console import Console

from shouldirun.config import parse_config
from shouldirun.model import (
    BaseRef,
    ComponentResult,
    DependencyReason,
    Detection,
    DirectReason,
    FallbackReason,
    ForcedReason,
    GlobalReason,
    Reason,
)
from shouldirun.outputs.graph import render_graph_text
from shouldirun.outputs.json import render_json, to_dict
from shouldirun.outputs.table import describe_reason, render_table

D = Detection(
    components=(
        ComponentResult("shared", True, (DirectReason(("libs/shared/u.py",)),)),
        ComponentResult("api", True, (DependencyReason("shared"),)),
        ComponentResult("web", False, ()),
    ),
    changed_files=("libs/shared/u.py", "README.md"),
    unowned_files=("README.md",),
)


def test_json_shape() -> None:
    assert to_dict(D) == {
        "schema_version": 1,
        "base": None,
        "head": None,
        "changed_files": ["libs/shared/u.py", "README.md"],
        "unowned_files": ["README.md"],
        "affected": ["shared", "api"],
        "components": {
            "shared": {
                "affected": True,
                "reasons": [{"kind": "direct", "files": ["libs/shared/u.py"]}],
            },
            "api": {"affected": True, "reasons": [{"kind": "dependency", "via": "shared"}]},
            "web": {"affected": False, "reasons": []},
        },
    }


def test_render_json_is_valid_json_with_trailing_newline() -> None:
    buf = io.StringIO()
    render_json(D, buf)
    assert json.loads(buf.getvalue()) == to_dict(D)
    assert buf.getvalue().endswith("\n")


def test_global_reason_json() -> None:
    d = Detection(
        components=(ComponentResult("a", True, (GlobalReason(("uv.lock",)),)),),
        changed_files=("uv.lock",),
        unowned_files=(),
    )
    assert to_dict(d)["components"]["a"]["reasons"] == [{"kind": "global", "files": ["uv.lock"]}]


@pytest.mark.parametrize(
    ("reason", "text"),
    [
        (DirectReason(("a",)), "changed: a"),
        (DirectReason(("a", "b", "c")), "changed: a (+2 more)"),
        (DependencyReason("shared"), "depends on shared"),
        (GlobalReason(("uv.lock",)), "global trigger: uv.lock"),
    ],
)
def test_describe_reason(reason: Reason, text: str) -> None:
    assert describe_reason(reason) == text


def test_render_table_lists_components_and_summary() -> None:
    buf = io.StringIO()
    render_table(D, Console(file=buf, width=120, color_system=None))
    out = buf.getvalue()
    for expected in (
        "shared",
        "api",
        "web",
        "depends on shared",
        "2 changed files, 2 of 3 components affected",
        "Unowned files (affect nothing): README.md",
    ):
        assert expected in out


def test_render_graph_text() -> None:
    cfg = parse_config(
        {
            "version": 1,
            "components": {
                "shared": {"paths": ["libs/shared/**"]},
                "api": {"paths": ["services/api/**"], "depends_on": ["shared"]},
                "worker": {"paths": ["services/worker/**"], "depends_on": ["shared"]},
                "web": {"paths": ["apps/web/**"]},
                "gateway": {"paths": ["g/**"], "depends_on": ["api", "worker"]},
            },
        },
        source="t.yaml",
    )
    assert render_graph_text(cfg) == (
        "shared\napi -> shared\nworker -> shared\nweb\ngateway -> api, worker\n"
    )


def test_render_table_does_not_truncate_long_paths() -> None:
    long_path = "libs/shared/some/deeply/nested/package/module_with_a_long_name.py"
    d = Detection(
        components=(ComponentResult("shared", True, (DirectReason((long_path,)),)),),
        changed_files=(long_path,),
        unowned_files=(),
    )
    buf = io.StringIO()
    render_table(d, Console(file=buf, width=60, color_system=None))
    out = buf.getvalue()
    assert "…" not in out
    assert "module_with_a_long_name.py" in out


def test_render_table_singular_file() -> None:
    d = Detection(
        components=(ComponentResult("a", True, (DirectReason(("x",)),)),),
        changed_files=("x",),
        unowned_files=(),
    )
    buf = io.StringIO()
    render_table(d, Console(file=buf, width=120, color_system=None))
    assert "1 changed file, 1 of 1 components affected" in buf.getvalue()


BASED = replace(D, base=BaseRef("a" * 40, "local: merge-base with origin/main"), head="b" * 40)


def test_json_base_and_head() -> None:
    out = to_dict(BASED)
    assert out["base"] == {"sha": "a" * 40, "source": "local: merge-base with origin/main"}
    assert out["head"] == "b" * 40


def test_json_forced_reason() -> None:
    d = Detection(
        components=(ComponentResult("a", True, (ForcedReason(),)),),
        changed_files=(),
        unowned_files=(),
    )
    assert to_dict(d)["components"]["a"]["reasons"] == [{"kind": "forced"}]


def test_describe_forced() -> None:
    assert describe_reason(ForcedReason()) == "forced (--all)"


def test_table_shows_base_and_head() -> None:
    buf = io.StringIO()
    render_table(BASED, Console(file=buf, width=120, color_system=None))
    assert "base aaaaaaa (local: merge-base with origin/main), head bbbbbbb" in buf.getvalue()


def test_table_without_base_has_no_base_line() -> None:
    buf = io.StringIO()
    render_table(D, Console(file=buf, width=120, color_system=None))
    assert "base " not in buf.getvalue()


def test_json_fallback_reason() -> None:
    d = Detection(
        components=(ComponentResult("a", True, (FallbackReason("why"),)),),
        changed_files=(),
        unowned_files=(),
    )
    assert to_dict(d)["components"]["a"]["reasons"] == [{"kind": "fallback", "why": "why"}]


def test_describe_fallback() -> None:
    assert describe_reason(FallbackReason("no successful build yet")) == (
        "fallback: no successful build yet"
    )
