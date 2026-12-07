"""Choosing the base commit and collecting the files changed since it."""

from collections.abc import Callable

from shouldirun.ci.local import SHALLOW_HINT, resolve_local_base, shallow_suffix
from shouldirun.config import Settings
from shouldirun.errors import GitError
from shouldirun.git import Git
from shouldirun.model import BaseRef

__all__ = ["SHALLOW_HINT", "changed_files", "resolve_base"]


def resolve_base(git: Git, settings: Settings, explicit: str | None) -> BaseRef:
    """Pick the base commit: ``--base`` if given, otherwise the local merge base."""
    if explicit is not None:
        sha = git.resolve_commit(explicit)
        if sha is None:
            raise GitError(f"unknown ref '{explicit}'{shallow_suffix(git)}")
        return BaseRef(sha, f"--base {explicit}")

    return resolve_local_base(git, settings.default_branch)


def changed_files(git: Git, base: BaseRef, warn: Callable[[str], None]) -> list[str]:
    """Files changed on HEAD since its merge base with ``base``."""
    short = base.sha[:7]
    if git.merge_base(base.sha, "HEAD") is None:
        raise GitError(f"no common history between base {short} and HEAD{shallow_suffix(git)}")
    if not git.is_ancestor(base.sha, "HEAD"):
        warn(
            f"base {short} is not an ancestor of HEAD (force push?); "
            "diffing against their merge base"
        )
    return git.diff_names(base.sha)
