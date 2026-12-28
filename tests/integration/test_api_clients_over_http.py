"""API clients exercised against a real local HTTP server.

Stubbed responses are always truthy and accept any arguments, which hid
several transport bugs, so these tests use genuine ``requests`` objects.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from importobot.integrations.clients import (
    BaseAPIClient,
    JiraXrayClient,
    TestLinkClient,
    TestRailClient,
    ZephyrClient,
    zephyr,
)

Reply = tuple[int, Any, dict[str, str]]
Route = Callable[["Request"], Reply]


class Request:
    """The parts of a received request that routes look at."""

    def __init__(self, handler: BaseHTTPRequestHandler, body: bytes) -> None:
        parsed = urlparse(handler.path)
        self.path = parsed.path
        self.target = handler.path
        self.query = {key: vals[0] for key, vals in parse_qs(parsed.query).items()}
        self.headers = dict(handler.headers.items())
        self.json = json.loads(body) if body else None

    def integer(self, name: str, default: int = 0) -> int:
        """Return a numeric query parameter."""
        return int(self.query.get(name, default))


class Server:
    """A throwaway HTTP server that records what it was asked."""

    def __init__(self, route: Route) -> None:
        self.requests: list[Request] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                request = Request(self, self.rfile.read(length))
                outer.requests.append(request)
                assert len(outer.requests) < 100, "client is looping"
                status, payload, headers = route(request)
                body = json.dumps(payload).encode()
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = _serve
            do_POST = _serve

            def log_message(self, format: str, *args: Any) -> None:
                """Keep test output quiet."""

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._httpd.server_port}"
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        """Stop serving."""
        self._httpd.shutdown()
        self._httpd.server_close()


@pytest.fixture(name="serve")
def _serve() -> Iterator[Callable[[Route], Server]]:
    servers: list[Server] = []

    def start(route: Route) -> Server:
        servers.append(Server(route))
        return servers[-1]

    yield start
    for server in servers:
        server.close()


@pytest.fixture(name="sleeps", autouse=True)
def _sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr(
        BaseAPIClient, "_sleep", lambda _self, seconds: recorded.append(seconds)
    )
    return recorded


def _client(cls: type[BaseAPIClient], url: str, **overrides: Any) -> Any:
    options: dict[str, Any] = {
        "api_url": url,
        "tokens": ["SECRET-TOKEN"],
        "user": None,
        "project_name": "PRJ",
        "project_id": None,
        "max_concurrency": None,
        "verify_ssl": True,
    }
    return cls(**{**options, **overrides})


def _fetch(client: Any) -> list[Any]:
    return list(client.fetch_all(lambda **_info: None))


def _zephyr_keys(client: Any) -> list[str]:
    return [case["key"] for page in _fetch(client) for case in page["results"]]


def _zephyr_route(
    count: int,
    *,
    page_cap: int = 1000,
    detail_cap: int = 1000,
    two_stage: bool = True,
    totals: dict[str, Any] | None = None,
) -> Route:
    """Simulate a Zephyr server holding ``count`` cases."""
    cases = [{"key": f"PRJ-T{i}", "name": f"case {i}"} for i in range(count)]

    def route(request: Request) -> Reply:
        if request.path.startswith("/rest/tests/1.0") and not two_stage:
            return 404, {}, {}
        query = request.query.get("query", "")
        rows, cap = cases, page_cap
        if query.startswith("key IN"):
            wanted = set(re.findall(r'"([^"]+)"', query))
            rows, cap = [c for c in cases if c["key"] in wanted], detail_cap
        start = request.integer("startAt")
        size = min(request.integer("maxResults", 50), cap)
        page = rows[start : start + size]
        extra = {"total": len(rows)} if totals is None else totals
        return 200, {"results": page, **extra}, {}

    return route


class TestTransport:
    """Behaviour every client inherits."""

    def test_retry_after_is_honoured(
        self, serve: Callable[[Route], Server], sleeps: list[float]
    ) -> None:
        """A real 429 response is falsy, which used to skip the header."""
        replies: Iterator[Reply] = iter(
            [(429, {}, {"Retry-After": "17"}), (200, {"issues": []}, {})]
        )
        server = serve(lambda _request: next(replies))

        _fetch(_client(JiraXrayClient, server.url))

        assert sleeps == [17.0]

    @pytest.mark.parametrize("value", ["inf", "999999", "nan"])
    def test_retry_after_is_bounded(
        self, serve: Callable[[Route], Server], sleeps: list[float], value: str
    ) -> None:
        """The server cannot park the client for ever."""
        replies: Iterator[Reply] = iter(
            [(429, {}, {"Retry-After": value}), (200, {"issues": []}, {})]
        )
        server = serve(lambda _request: next(replies))

        _fetch(_client(JiraXrayClient, server.url))

        assert len(sleeps) == 1
        assert 0 <= sleeps[0] <= 300

    def test_client_error_is_reported_once_with_its_status(
        self, serve: Callable[[Route], Server], sleeps: list[float]
    ) -> None:
        """Retrying a rejected token cannot help and hides the reason."""
        server = serve(lambda _request: (401, {}, {}))

        with pytest.raises(RuntimeError, match="401"):
            _fetch(_client(JiraXrayClient, server.url))

        assert len(server.requests) == 1
        assert sleeps == []

    def test_server_error_is_retried_with_backoff(
        self, serve: Callable[[Route], Server], sleeps: list[float]
    ) -> None:
        """A brief outage is survived, and counts as no failure at all."""
        replies: Iterator[Reply] = iter(
            [(503, {}, {}), (502, {}, {}), (200, {"issues": []}, {})]
        )
        server = serve(lambda _request: next(replies))

        _fetch(_client(JiraXrayClient, server.url))

        assert sleeps == [1.0, 2.0]

    def test_every_request_has_a_timeout(
        self, serve: Callable[[Route], Server], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without one a stalled server hangs the command."""
        server = serve(_zephyr_route(3))
        client = _client(ZephyrClient, server.url)
        seen: list[Any] = []
        original = client._session.get

        def spy(url: str, **kwargs: Any) -> Any:
            seen.append(kwargs.get("timeout"))
            return original(url, **kwargs)

        monkeypatch.setattr(client._session, "get", spy)
        _fetch(client)

        assert seen
        assert None not in seen

    @pytest.mark.parametrize("cls", [ZephyrClient, TestLinkClient, JiraXrayClient])
    def test_credentials_do_not_follow_redirects_to_other_hosts(
        self, serve: Callable[[Route], Server], cls: type[BaseAPIClient]
    ) -> None:
        """Header and body tokens would otherwise reach the other host."""
        other = serve(lambda _request: (200, {}, {}))
        origin = serve(lambda request: (307, {}, {"Location": other.url + "/x"}))
        client = _client(cls, origin.url, tokens=["SECRET-TOKEN", "SECOND"])

        with pytest.raises(RuntimeError):
            _fetch(client)

        assert other.requests == []

    def test_redirect_within_the_same_server_is_followed(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Moved endpoints on the same server keep working."""

        def route(request: Request) -> Reply:
            if request.path == "/old":
                return 301, {}, {"Location": "/new?moved=1"}
            return 200, {"issues": [{"key": "A"}], "total": 1}, {}

        server = serve(route)

        assert _fetch(_client(JiraXrayClient, server.url + "/old"))[0]["total"] == 1


class TestZephyr:
    """Fetches are complete or fail."""

    @pytest.mark.parametrize("two_stage", [True, False])
    @pytest.mark.parametrize("page_cap", [1000, 50])
    @pytest.mark.parametrize("totals", [None, {}, {"size": 100}, {"count": 50}])
    def test_all_cases_are_fetched(
        self,
        serve: Callable[[Route], Server],
        two_stage: bool,
        page_cap: int,
        totals: dict[str, Any] | None,
    ) -> None:
        """A short page or a page-sized count is not the end of the list."""
        route = _zephyr_route(
            230, page_cap=page_cap, two_stage=two_stage, totals=totals
        )

        keys = _zephyr_keys(_client(ZephyrClient, serve(route).url))

        assert keys == [f"PRJ-T{i}" for i in range(230)]

    def test_details_are_paged_when_the_server_caps_them(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """The detail query can be capped lower than the key query."""
        server = serve(_zephyr_route(230, detail_cap=30))

        assert len(_zephyr_keys(_client(ZephyrClient, server.url))) == 230

    @pytest.mark.parametrize("two_stage", [True, False])
    def test_failed_page_is_an_error(
        self, serve: Callable[[Route], Server], two_stage: bool
    ) -> None:
        """Keeping the first page and carrying on loses cases silently."""
        healthy = _zephyr_route(230, two_stage=two_stage)

        def route(request: Request) -> Reply:
            if request.integer("startAt") >= 100:
                return 503, {}, {}
            return healthy(request)

        with pytest.raises(RuntimeError, match="503"):
            _fetch(_client(ZephyrClient, serve(route).url))

    @pytest.mark.parametrize("two_stage", [True, False])
    def test_server_ignoring_the_offset_does_not_loop(
        self, serve: Callable[[Route], Server], two_stage: bool
    ) -> None:
        """A repeated page brings nothing new, so the fetch ends."""
        healthy = _zephyr_route(30, two_stage=two_stage, totals={})

        def route(request: Request) -> Reply:
            request.query["startAt"] = "0"
            return healthy(request)

        assert len(_zephyr_keys(_client(ZephyrClient, serve(route).url))) == 30

    def test_items_are_counted_once(self, serve: Callable[[Route], Server]) -> None:
        """Key and detail stages both reported the same cases."""
        client = _client(ZephyrClient, serve(_zephyr_route(230)).url)
        counted: list[int] = []

        list(client.fetch_all(lambda **info: counted.append(info["items"])))

        assert sum(counted) == 230

    def test_context_path_is_kept(self, serve: Callable[[Route], Server]) -> None:
        """Jira is often served under a path such as ``/jira``."""
        inner = _zephyr_route(3)

        def route(request: Request) -> Reply:
            if not request.path.startswith("/jira/"):
                return 404, {}, {}
            request.path = request.path.removeprefix("/jira")
            return inner(request)

        server = serve(route)

        assert len(_zephyr_keys(_client(ZephyrClient, server.url + "/jira"))) == 3

    def test_unrelated_path_falls_back_to_the_root(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """A pasted page address used to work and still does."""
        server = serve(_zephyr_route(3))

        assert len(_zephyr_keys(_client(ZephyrClient, server.url + "/browse/PRJ"))) == 3

    def test_basic_auth_is_preferred_to_anonymous(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Anonymous access answers, but only with the public cases."""

        def route(request: Request) -> Reply:
            auth = request.headers.get("Authorization", "")
            if auth.startswith("Bearer"):
                return 401, {}, {}
            count = 3 if auth.startswith("Basic") else 1
            return _zephyr_route(count)(request)

        server = serve(route)

        assert len(_zephyr_keys(_client(ZephyrClient, server.url, user="me"))) == 3

    def test_tokens_are_not_logged(
        self, serve: Callable[[Route], Server], caplog: pytest.LogCaptureFixture
    ) -> None:
        """Debug logs get attached to bug reports."""
        server = serve(_zephyr_route(3))
        with caplog.at_level(logging.DEBUG, logger=zephyr.logger.name):
            _fetch(_client(ZephyrClient, server.url, user="me"))

        assert "Probe:" in caplog.text
        assert "SECRET-TOKEN" not in caplog.text


class TestOtherClients:
    """Pagination of the remaining platforms."""

    def test_testrail_native_next_link(self, serve: Callable[[Route], Server]) -> None:
        """TestRail links put the offset in the path, not after a ``?``."""

        def route(request: Request) -> Reply:
            offset = request.integer("offset")
            link = f"/api/v2/get_sections/1&limit=2&offset={offset + 2}"
            page = [{"id": i} for i in range(offset, min(offset + 2, 5))]
            following = link if offset + 2 < 5 else None
            return 200, {"sections": page, "_links": {"next": following}}, {}

        pages = _fetch(_client(TestRailClient, serve(route).url))

        assert [row["id"] for page in pages for row in page["sections"]] == [*range(5)]

    def test_testrail_link_that_does_not_advance_is_an_error(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Requesting the same page for ever helps nobody."""
        reply: Reply = (
            200,
            {"cases": [{"id": 1}], "_links": {"next": "/x&offset=0"}},
            {},
        )
        server = serve(lambda _request: reply)

        with pytest.raises(RuntimeError, match="advance"):
            _fetch(_client(TestRailClient, server.url))

    def test_testrail_unpaginated_list(self, serve: Callable[[Route], Server]) -> None:
        """Servers before 6.7 return a bare list."""
        server = serve(lambda _request: (200, [{"id": 1}], {}))

        assert _fetch(_client(TestRailClient, server.url)) == [[{"id": 1}]]

    def test_jira_server_ignoring_the_offset_does_not_loop(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """The first page is kept and the repeat is dropped."""
        payload = {"issues": [{"key": "A-1"}], "startAt": 0, "total": 9}
        server = serve(lambda _request: (200, payload, {}))

        assert len(_fetch(_client(JiraXrayClient, server.url))) == 1

    def test_jira_project_name_is_quoted(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """A name with a space is not valid JQL without quotes."""
        server = serve(lambda _request: (200, {"issues": []}, {}))

        _fetch(_client(JiraXrayClient, server.url, project_name='My "X" App'))

        assert server.requests[0].query["jql"] == 'project="My \\"X\\" App"'

    def test_testlink_repeated_cursor_is_an_error(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """A cursor that never changes would loop."""
        server = serve(lambda _request: (200, {"data": [{"id": 1}], "next": "a"}, {}))

        with pytest.raises(RuntimeError, match="advance"):
            _fetch(_client(TestLinkClient, server.url))
