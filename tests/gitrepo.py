"""A tiny DSL for building throwaway git repositories in tests."""

import subprocess
from collections.abc import Mapping
from pathlib import Path


class Repo:
    def __init__(self, path: Path) -> None:
        self.path = path

    def git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args], cwd=self.path, capture_output=True, text=True, check=True
        )
        return proc.stdout.strip()

    def commit(self, files: Mapping[str, str | None], message: str = "c") -> str:
        """Write (or, for None, delete) files, commit them all and return the new HEAD sha."""
        for name, content in files.items():
            target = self.path / name
            if content is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def branch(self, name: str, start: str = "HEAD") -> None:
        self.git("checkout", "-q", "-b", name, start)

    def checkout(self, ref: str) -> None:
        self.git("checkout", "-q", ref)

    def set_ref(self, ref: str, sha: str) -> None:
        self.git("update-ref", ref, sha)

    def shallow_clone(self, dest: Path, branch: str | None = None) -> "Repo":
        """``git clone --depth 1`` (single-branch, like CI checkouts) of ``branch`` or HEAD."""
        extra = ["--branch", branch] if branch else []
        subprocess.run(
            ["git", "clone", "-q", "--depth", "1", *extra, f"file://{self.path}", str(dest)],
            capture_output=True,
            text=True,
            check=True,
        )
        return Repo(dest)


def init_repo(path: Path) -> Repo:
    path.mkdir(parents=True, exist_ok=True)
    repo = Repo(path)
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.name", "Test")
    repo.git("config", "user.email", "test@example.invalid")
    repo.git("config", "commit.gpgsign", "false")
    return repo
