from collections.abc import Mapping
from pathlib import Path

import pytest

from shouldirun.config import find_cycle, load_config, parse_config
from shouldirun.errors import ConfigError

EXAMPLE_YAML = """\
version: 1

global_triggers:
  - azure-pipelines.yml
  - uv.lock

components:
  shared:
    paths: ["libs/shared/**"]
  api:
    paths: ["services/api/**"]
    depends_on: [shared]
  worker:
    paths: ["services/worker/**"]
    depends_on: [shared]
  web:
    paths: ["apps/web/**"]
    ignore: ["apps/web/**/*.md"]
"""


def cfg(**components: Mapping[str, object]) -> dict[str, object]:
    return {"version": 1, "components": components}


def parse(data: object) -> object:
    return parse_config(data, source="t.yaml")


def test_minimal_config_gets_defaults() -> None:
    c = parse_config(cfg(api={"paths": ["a/**"]}), source="t.yaml")
    assert c.settings.default_branch == "main"
    assert c.settings.on_unknown_base == "all"
    assert c.global_triggers == []
    assert c.components["api"].ignore == []
    assert c.components["api"].depends_on == []


def test_component_order_is_preserved() -> None:
    c = parse_config(
        cfg(web={"paths": ["w"]}, api={"paths": ["a"]}, shared={"paths": ["s"]}),
        source="t.yaml",
    )
    assert list(c.components) == ["web", "api", "shared"]


def test_unknown_key_is_rejected() -> None:
    with pytest.raises(
        ConfigError, match=r"t\.yaml: components\.api\.depend_on: Extra inputs are not permitted"
    ):
        parse(cfg(api={"paths": ["a"], "depend_on": []}))


def test_wrong_version_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"version"):
        parse({"version": 2, "components": {"api": {"paths": ["a"]}}})


def test_component_needs_paths() -> None:
    with pytest.raises(ConfigError, match=r"components\.api\.paths"):
        parse(cfg(api={"paths": []}))


def test_no_components_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"components"):
        parse({"version": 1, "components": {}})


def test_invalid_name_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"components\.Api: invalid component name 'Api'"):
        parse(cfg(Api={"paths": ["a"]}))


@pytest.mark.parametrize("name", ["any", "affected", "components"])
def test_reserved_name_is_rejected(name: str) -> None:
    with pytest.raises(ConfigError, match=rf"components\.{name}: '{name}' is reserved"):
        parse(cfg(**{name: {"paths": ["a"]}}))


def test_unknown_dependency_is_rejected() -> None:
    with pytest.raises(
        ConfigError, match=r"components\.api\.depends_on: unknown component 'shraed'"
    ):
        parse(cfg(api={"paths": ["a"], "depends_on": ["shraed"]}))


def test_self_dependency_is_rejected() -> None:
    with pytest.raises(
        ConfigError, match=r"components\.api\.depends_on: component cannot depend on itself"
    ):
        parse(cfg(api={"paths": ["a"], "depends_on": ["api"]}))


def test_cycle_is_reported_in_full() -> None:
    with pytest.raises(ConfigError, match=r"dependency cycle: api -> shared -> worker -> api"):
        parse(
            cfg(
                api={"paths": ["a"], "depends_on": ["shared"]},
                shared={"paths": ["s"], "depends_on": ["worker"]},
                worker={"paths": ["w"], "depends_on": ["api"]},
            )
        )


@pytest.mark.parametrize("field", ["paths", "ignore", "global_triggers"])
def test_negated_pattern_is_rejected(field: str) -> None:
    data: dict[str, object]
    if field == "global_triggers":
        data = {**cfg(web={"paths": ["w/**"]}), "global_triggers": ["!docs/**"]}
    elif field == "ignore":
        data = cfg(web={"paths": ["w/**"], "ignore": ["!docs/**"]})
    else:
        data = cfg(web={"paths": ["!docs/**"]})
    with pytest.raises(
        ConfigError,
        match=r"negated pattern '!docs/\*\*' is not supported; use ignore instead",
    ):
        parse(data)


def test_find_cycle_none_for_dag() -> None:
    assert find_cycle({"a": ["b"], "b": [], "c": ["a", "b"]}) is None


def test_load_config_reads_yaml(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text(EXAMPLE_YAML, encoding="utf-8")
    c = load_config(p)
    assert "worker" in c.components
    assert c.components["worker"].depends_on == ["shared"]


def test_load_config_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"config file not found"):
        load_config(tmp_path / "nope.yaml")


def test_load_config_invalid_yaml(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text("components: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"invalid YAML"):
        load_config(p)


@pytest.mark.parametrize("text", ["", "- a\n", "42\n"])
def test_load_config_empty_or_non_mapping(tmp_path: Path, text: str) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=r"expected a mapping at the top level"):
        load_config(p)


def test_duplicate_component_key_is_rejected(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text(
        "version: 1\ncomponents:\n  api: {paths: [a]}\n  api: {paths: [b]}\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match=r"duplicate key 'api' \(line 4, column 3\)"):
        load_config(p)


def test_config_path_is_directory(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"cannot read config file"):
        load_config(tmp_path)


def test_config_not_utf8(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_bytes(b"version: 1\ncomponents: {a: {paths: ['\xff']}}\n")
    with pytest.raises(ConfigError, match=r"cannot read config file"):
        load_config(p)


def test_yaml_error_reports_problem_and_location(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text("version: 1\ncomponents: [\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc:
        load_config(p)
    message = str(exc.value)
    assert "invalid YAML: expected the node content" in message
    assert "(line 3, column 1)" in message
    assert "while parsing" not in message


def test_unhashable_yaml_key_is_a_config_error(tmp_path: Path) -> None:
    p = tmp_path / "shouldirun.yaml"
    p.write_text("version: 1\ncomponents:\n  ? [a, b]\n  : {paths: [a]}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"invalid YAML: found unhashable key"):
        load_config(p)
