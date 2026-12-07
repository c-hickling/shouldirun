"""Config file models, loading and validation."""

import re
from collections.abc import Hashable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from shouldirun.errors import ConfigError

COMPONENT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
RESERVED_NAMES = frozenset({"any", "affected", "components"})  # CI output names

Pattern = Annotated[str, Field(min_length=1)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Settings(_Model):
    default_branch: str = "main"
    on_unknown_base: Literal["all", "error"] = "all"


class Component(_Model):
    paths: Annotated[list[Pattern], Field(min_length=1)]
    ignore: list[Pattern] = []
    depends_on: list[str] = []


class Config(_Model):
    version: Literal[1]
    settings: Settings = Settings()
    global_triggers: list[Pattern] = []
    components: Annotated[dict[str, Component], Field(min_length=1)]


def find_cycle(graph: Mapping[str, Sequence[str]]) -> list[str] | None:
    """Return one dependency cycle as a closed path (``[a, b, a]``), or None.

    Nodes are visited in mapping order so the reported cycle is deterministic.
    """
    done: set[str] = set()
    stack: list[str] = []
    on_stack: set[str] = set()

    def visit(node: str) -> list[str] | None:
        stack.append(node)
        on_stack.add(node)
        for dep in graph.get(node, ()):
            if dep in on_stack:
                return [*stack[stack.index(dep) :], dep]
            if dep not in done:
                cycle = visit(dep)
                if cycle:
                    return cycle
        stack.pop()
        on_stack.discard(node)
        done.add(node)
        return None

    for node in graph:
        if node not in done:
            cycle = visit(node)
            if cycle:
                return cycle
    return None


def _patterns(config: Config) -> Iterator[tuple[str, str]]:
    """Yield (location, pattern) for every pattern in the config."""
    for pattern in config.global_triggers:
        yield "global_triggers", pattern
    for name, component in config.components.items():
        for pattern in component.paths:
            yield f"components.{name}.paths", pattern
        for pattern in component.ignore:
            yield f"components.{name}.ignore", pattern


def _check_meaning(config: Config, source: str) -> None:
    def fail(message: str) -> ConfigError:
        return ConfigError(f"{source}: {message}")

    for name in config.components:
        if not COMPONENT_NAME_RE.match(name):
            raise fail(
                f"components.{name}: invalid component name '{name}' "
                "(use lowercase letters, digits and _, starting with a letter)"
            )
        if name in RESERVED_NAMES:
            raise fail(f"components.{name}: '{name}' is reserved")

    for location, pattern in _patterns(config):
        if pattern.startswith("!"):
            raise fail(
                f"{location}: negated pattern '{pattern}' is not supported; use ignore instead"
            )

    for name, component in config.components.items():
        for dep in component.depends_on:
            if dep == name:
                raise fail(f"components.{name}.depends_on: component cannot depend on itself")
            if dep not in config.components:
                raise fail(f"components.{name}.depends_on: unknown component '{dep}'")

    cycle = find_cycle({n: c.depends_on for n, c in config.components.items()})
    if cycle:
        raise fail(f"dependency cycle: {' -> '.join(cycle)}")


def parse_config(data: object, source: str) -> Config:
    """Validate already-parsed YAML data and return the config."""
    if not isinstance(data, dict):
        raise ConfigError(f"{source}: expected a mapping at the top level")
    try:
        config = Config.model_validate(data)
    except ValidationError as exc:
        lines = [
            f"{source}: {'.'.join(map(str, err['loc']))}: {err['msg']}" for err in exc.errors()
        ]
        raise ConfigError("\n".join(lines)) from None
    _check_meaning(config, source)
    return config


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects repeated mapping keys instead of keeping the last one."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[Hashable] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if isinstance(key, Hashable):
                if key in seen:
                    raise yaml.constructor.ConstructorError(
                        problem=f"duplicate key '{key}'", problem_mark=key_node.start_mark
                    )
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _describe_yaml_error(exc: yaml.YAMLError) -> str:
    if isinstance(exc, yaml.MarkedYAMLError) and exc.problem:
        mark = exc.problem_mark
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
        return f"{exc.problem}{where}"
    return str(exc).splitlines()[0] if str(exc) else type(exc).__name__


def load_config(path: Path) -> Config:
    """Read, parse and validate a config file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read config file: {path}: {exc}") from None
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {_describe_yaml_error(exc)}") from None
    return parse_config(data, source=str(path))
