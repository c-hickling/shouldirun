"""Dependency graph output."""

from shouldirun.config import Config


def render_graph_text(config: Config) -> str:
    """One line per component in config order: ``name`` or ``name -> dep1, dep2``."""
    lines = []
    for name, component in config.components.items():
        deps = ", ".join(component.depends_on)
        lines.append(f"{name} -> {deps}" if deps else name)
    return "\n".join(lines) + "\n"
