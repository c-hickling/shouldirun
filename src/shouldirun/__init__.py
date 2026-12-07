"""Tell a CI pipeline which components of a monorepo changed."""

from importlib.metadata import version

__version__ = version("shouldirun")

__all__ = ["__version__"]
