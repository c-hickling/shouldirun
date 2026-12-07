"""Base selection inside GitHub Actions, from the event payload (§6.2)."""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shouldirun.ci.local import resolve_local_base, shallow_suffix
from shouldirun.errors import GitError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.model import BaseRef

_NULL_SHA = re.compile(r"0+")


def _payload(env: Mapping[str, str]) -> Any:
    path = env.get("GITHUB_EVENT_PATH")
    if not path:
        raise UnknownBaseError("cannot read the github event payload: GITHUB_EVENT_PATH is not set")
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UnknownBaseError(f"cannot read the github event payload: {exc}") from None


def _base_sha(event: str, payload: Any) -> str | None:
    """The base sha the event names, None for a new-branch push; KeyError/TypeError if absent."""
    if event in ("pull_request", "pull_request_target"):
        sha = payload["pull_request"]["base"]["sha"]
    elif event == "merge_group":
        sha = payload["merge_group"]["base_sha"]
    else:  # push
        sha = payload["before"]
        if isinstance(sha, str) and _NULL_SHA.fullmatch(sha):
            return None
    if not isinstance(sha, str) or not sha:
        raise TypeError("base sha is not a string")
    return sha


_SOURCES = {
    "pull_request": "github: pull_request base",
    "pull_request_target": "github: pull_request base",
    "merge_group": "github: merge_group base",
    "push": "github: push before",
}


def _check_pull_request_head(git: Git, payload: Any) -> None:
    """HEAD must contain the PR's commits, or the diff would silently miss them.

    pull_request checks out the merge commit (the PR head is its parent); pull_request_target
    checks out the *base* branch by default, which would make the diff empty.
    """
    try:
        head_sha = payload["pull_request"]["head"]["sha"]
    except (KeyError, TypeError):
        head_sha = None
    head = git.resolve_commit(head_sha) if isinstance(head_sha, str) and head_sha else None
    if head is None or not git.is_ancestor(head, "HEAD"):
        raise UnknownBaseError(
            "HEAD is not the pull request head; check out "
            "${{ github.event.pull_request.head.sha }} (or the merge ref) before running shouldirun"
        )


def resolve_github_base(git: Git, env: Mapping[str, str], default_branch: str) -> BaseRef:
    event = env.get("GITHUB_EVENT_NAME", "")
    if event not in _SOURCES:
        raise UnknownBaseError(f"github event '{event}' has no base commit")
    payload = _payload(env)
    try:
        sha = _base_sha(event, payload)
    except (KeyError, TypeError) as exc:
        raise UnknownBaseError(
            f"cannot read the github event payload: no base commit for '{event}' ({exc})"
        ) from None

    if event in ("pull_request", "pull_request_target"):
        _check_pull_request_head(git, payload)

    if sha is None:  # first push of a ref: only a new branch has something to compare with
        ref = payload.get("ref", "") if isinstance(payload, dict) else ""
        if ref.startswith("refs/tags/") or ref == f"refs/heads/{default_branch}":
            raise UnknownBaseError(
                f"the push that created {ref} has no previous commit to compare against"
            )
        local = resolve_local_base(git, default_branch)
        candidate = local.source.removeprefix("local: merge-base with ")
        return BaseRef(local.sha, f"github: new branch, merge-base with {candidate}")

    resolved = git.resolve_commit(sha)
    if resolved is None:
        message = f"base commit {sha[:7]} from the {event} event is not in this clone"
        if git.is_shallow():
            raise GitError(message + shallow_suffix(git))
        raise UnknownBaseError(message + " (force push?)")
    return BaseRef(resolved, _SOURCES[event])
