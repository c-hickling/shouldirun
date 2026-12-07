"""Errors that map to process exit codes."""


class ShouldirunError(Exception):
    """An expected failure, reported to the user without a traceback."""

    exit_code: int = 1


class ConfigError(ShouldirunError):
    """The config file is missing, unreadable or invalid."""

    exit_code = 1
