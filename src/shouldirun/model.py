"""Result types produced by the detection engine."""

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class DirectReason:
    """The component owns these changed files."""

    files: tuple[str, ...]
    kind: ClassVar[str] = "direct"


@dataclass(frozen=True)
class DependencyReason:
    """The component depends (possibly transitively) on an affected component."""

    via: str
    kind: ClassVar[str] = "dependency"


@dataclass(frozen=True)
class GlobalReason:
    """These changed files matched a global trigger."""

    files: tuple[str, ...]
    kind: ClassVar[str] = "global"


@dataclass(frozen=True)
class ForcedReason:
    """Everything was marked affected on request (``--all``)."""

    kind: ClassVar[str] = "forced"


@dataclass(frozen=True)
class FallbackReason:
    """The base commit could not be determined, so everything is affected (§6.5)."""

    why: str
    kind: ClassVar[str] = "fallback"


Reason = DirectReason | DependencyReason | GlobalReason | ForcedReason | FallbackReason


@dataclass(frozen=True)
class BaseRef:
    """The commit HEAD is compared against, and how it was chosen."""

    sha: str
    source: str


@dataclass(frozen=True)
class ComponentResult:
    name: str
    affected: bool
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Detection:
    components: tuple[ComponentResult, ...]
    changed_files: tuple[str, ...]
    unowned_files: tuple[str, ...]
    base: BaseRef | None = None
    head: str | None = None

    @property
    def affected(self) -> tuple[str, ...]:
        """Names of affected components, in config order."""
        return tuple(c.name for c in self.components if c.affected)
