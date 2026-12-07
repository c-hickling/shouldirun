import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from shouldirun.ci.http import HttpError, urllib_get


class Server:
    def __init__(self) -> None:
        self.statuses: list[int] = []
        self.requests: list[dict[str, str]] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                server.requests.append(dict(self.headers))
                status = server.statuses.pop(0) if server.statuses else 200
                self.send_response(status)
                self.end_headers()
                self.wfile.write(b'{"ok": true}')

            def log_message(self, *args: object) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/x"


@pytest.fixture
def server() -> Iterator[Server]:
    s = Server()
    thread = threading.Thread(target=s.httpd.serve_forever, daemon=True)
    thread.start()
    yield s
    s.httpd.shutdown()


def test_urllib_get_returns_body_and_sends_headers(server: Server) -> None:
    assert urllib_get(server.url, {"Authorization": "Bearer t"}) == b'{"ok": true}'
    assert server.requests[0]["Authorization"] == "Bearer t"


def test_urllib_get_retries_once_on_500(server: Server) -> None:
    server.statuses = [500, 200]
    assert urllib_get(server.url, {}) == b'{"ok": true}'
    assert len(server.requests) == 2


def test_urllib_get_gives_up_after_one_retry(server: Server) -> None:
    server.statuses = [503, 503, 200]
    with pytest.raises(HttpError) as exc:
        urllib_get(server.url, {})
    assert exc.value.status == 503
    assert len(server.requests) == 2


def test_urllib_get_4xx_raises_without_retry(server: Server) -> None:
    server.statuses = [404]
    with pytest.raises(HttpError) as exc:
        urllib_get(server.url, {})
    assert exc.value.status == 404
    assert len(server.requests) == 1


def test_urllib_get_network_error() -> None:
    with pytest.raises(HttpError) as exc:
        urllib_get("http://127.0.0.1:9/unreachable", {})
    assert exc.value.status is None


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shouldirun.ci.http.RETRY_DELAY_SECONDS", 0)
