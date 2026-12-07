"""Base selection for local runs: the merge base with the default branch."""

from shouldirun.errors import GitError
from shouldirun.git import Git
from shouldirun.model import BaseRef

SHALLOW_HINT = (
    "the clone is shallow, so the base commit is probably missing; fetch full history "
    "(Azure Pipelines: `fetchDepth: 0` on the checkout step; GitHub Actions: "
    "`fetch-depth: 0` on actions/checkout)"
)


def shallow_suffix(git: Git) -> str:
    """``"; <hint>"`` when the clone is shallow, else an empty string."""
    return f"; {SHALLOW_HINT}" if git.is_shallow() else ""


def resolve_local_base(git: Git, default_branch: str) -> BaseRef:
    """Merge base of HEAD with ``origin/<default_branch>``, else ``<default_branch>``.

    This is what a pull request from the current branch would be compared against.
    """
    for candidate in (f"origin/{default_branch}", default_branch):
        if git.resolve_commit(candidate) is None:
            continue
        merge_base = git.merge_base(candidate, "HEAD")
        if merge_base is None:
            raise GitError(f"no common history between {candidate} and HEAD{shallow_suffix(git)}")
        return BaseRef(merge_base, f"local: merge-base with {candidate}")
    raise GitError(
        f"cannot find origin/{default_branch} or {default_branch} to compare against; "
        f"pass --base REF, --files or --all{shallow_suffix(git)}"
    )
