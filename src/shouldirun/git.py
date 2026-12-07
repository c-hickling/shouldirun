"""A small wrapper around the git CLI. No shell; stderr goes into GitError messages."""

import subprocess
from pathlib import Path

from shouldirun.errors import GitError


def _exec(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed "git" executable, no shell
        ["git", *args],  # noqa: S607 - resolve git from PATH like any git tool
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
        check=False,
    )


class Git:
    """Git commands run from the repository root, so paths are always root-relative."""

    def __init__(self, root: Path) -> None:
        self.root = root

    @classmethod
    def discover(cls, cwd: Path) -> "Git | None":
        """The repository containing ``cwd``, or None (not a repo, or git not installed).

        Other failures (a broken ``.git``, "dubious ownership" in CI containers) raise
        GitError with git's own message rather than pretending there is no repo.
        """
        try:
            proc = _exec(["rev-parse", "--show-toplevel"], cwd)
        except FileNotFoundError:
            return None
        if proc.returncode != 0:
            if "not a git repository (or any" in proc.stderr:
                return None
            raise GitError(f"git rev-parse --show-toplevel failed: {proc.stderr.strip()}")
        return cls(Path(proc.stdout.strip()).resolve())

    def _run(self, *args: str) -> str:
        proc = _exec(list(args), self.root)
        if proc.returncode != 0:
            raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc.stdout

    def _ok(self, *args: str) -> subprocess.CompletedProcess[str]:
        return _exec(list(args), self.root)

    def head(self) -> str:
        proc = self._ok("rev-parse", "--verify", "--quiet", "HEAD^{commit}")
        if proc.returncode != 0:
            raise GitError("repository has no commits yet")
        return proc.stdout.strip()

    def resolve_commit(self, ref: str) -> str | None:
        proc = self._ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        return proc.stdout.strip() if proc.returncode == 0 else None

    def merge_base(self, a: str, b: str) -> str | None:
        proc = self._ok("merge-base", a, b)
        return proc.stdout.strip() if proc.returncode == 0 else None

    def is_ancestor(self, a: str, b: str) -> bool:
        return self._ok("merge-base", "--is-ancestor", a, b).returncode == 0

    def is_shallow(self) -> bool:
        return self._run("rev-parse", "--is-shallow-repository").strip() == "true"

    def diff_names(self, base: str) -> list[str]:
        """Files changed on HEAD since its merge base with ``base``, renames split in two."""
        out = self._run(
            "diff", "--name-only", "-z", "--no-renames", "--no-relative", f"{base}...HEAD"
        )
        return [name for name in out.split("\0") if name]

    def ls_files(self) -> list[str]:
        return [name for name in self._run("ls-files", "-z").split("\0") if name]
