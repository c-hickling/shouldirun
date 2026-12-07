"""Errors that map to process exit codes."""


class ShouldirunError(Exception):
    """An expected failure, reported to the user without a traceback."""

    exit_code: int = 1


class ConfigError(ShouldirunError):
    """The config file is missing, unreadable or invalid."""

    exit_code = 1


class GitError(ShouldirunError):
    """A git command failed, or the base commit could not be resolved."""

    exit_code = 2


class UnknownBaseError(GitError):
    """No trustworthy base commit; settings.on_unknown_base decides what happens."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why
