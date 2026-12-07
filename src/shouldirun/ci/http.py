"""A minimal HTTP GET for the one Azure DevOps API call, on the standard library."""

import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping

HttpGet = Callable[[str, Mapping[str, str]], bytes]
"""(url, headers) -> response body. Raises HttpError."""

TIMEOUT_SECONDS = 10
RETRY_DELAY_SECONDS = 1.0


class HttpError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _get_once(url: str, headers: Mapping[str, str]) -> bytes:
    request = urllib.request.Request(url, headers=dict(headers))  # noqa: S310 - https/http only
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            body: bytes = response.read()
            return body
    except urllib.error.HTTPError as exc:
        raise HttpError(f"HTTP {exc.code}: {exc.reason}", status=exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HttpError(f"request failed: {exc}") from None


def urllib_get(url: str, headers: Mapping[str, str]) -> bytes:
    """GET with a 10 s timeout and one retry on network errors and 5xx; 4xx is final."""
    try:
        return _get_once(url, headers)
    except HttpError as exc:
        if exc.status is not None and exc.status < 500:
            raise
    time.sleep(RETRY_DELAY_SECONDS)
    return _get_once(url, headers)
