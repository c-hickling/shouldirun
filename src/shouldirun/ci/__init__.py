"""Choosing the base commit and collecting the files changed since it."""

from collections.abc import Callable, Mapping
from typing import Literal

from shouldirun.ci.azure import resolve_azure_base
from shouldirun.ci.github import resolve_github_base
from shouldirun.ci.http import HttpGet
from shouldirun.ci.local import SHALLOW_HINT, resolve_local_base, shallow_suffix
from shouldirun.config import Settings
from shouldirun.errors import GitError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.model import BaseRef

__all__ = ["SHALLOW_HINT", "changed_files", "detect_environment", "resolve_base"]

Environment = Literal["github", "azure", "local"]


def detect_environment(env: Mapping[str, str]) -> Environment:
    if env.get("GITHUB_ACTIONS") == "true":
        return "github"
    if env.get("TF_BUILD", "").lower() == "true":
        return "azure"
    return "local"


def resolve_base(
    git: Git,
    settings: Settings,
    explicit: str | None,
    env: Mapping[str, str],
    http: HttpGet,
) -> BaseRef:
    """Pick the base commit: ``--base``, else the CI system's, else the local merge base.

    Raises UnknownBaseError when a CI system gives no trustworthy base (§6.5).
    """
    if explicit is not None:
        sha = git.resolve_commit(explicit)
        if sha is None:
            raise GitError(f"unknown ref '{explicit}'{shallow_suffix(git)}")
        return BaseRef(sha, f"--base {explicit}")

    environment = detect_environment(env)
    if environment == "github":
        return resolve_github_base(git, env, settings.default_branch)
    if environment == "azure":
        return resolve_azure_base(git, env, http)
    return resolve_local_base(git, settings.default_branch)


def changed_files(git: Git, base: BaseRef, warn: Callable[[str], None]) -> list[str]:
    """Files changed on HEAD since its merge base with ``base``."""
    short = base.sha[:7]
    if git.merge_base(base.sha, "HEAD") is None:
        raise GitError(f"no common history between base {short} and HEAD{shallow_suffix(git)}")
    if base.sha != git.head() and git.is_ancestor("HEAD", base.sha):
        # e.g. a manual rebuild of an older commit: the diff would be empty and skip everything
        raise UnknownBaseError(f"HEAD is behind the base {short} (rebuilding an older commit?)")
    if not git.is_ancestor(base.sha, "HEAD"):
        warn(
            f"base {short} is not an ancestor of HEAD (force push?); "
            "diffing against their merge base"
        )
    return git.diff_names(base.sha)
