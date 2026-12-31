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

from importobot.exceptions import ImportobotError
from importobot.integrations.clients import (
    BaseAPIClient,
    JiraXrayClient,
    TestLinkClient,
    TestRailClient,
    ZephyrClient,
    zephyr,
)
from importobot.integrations.clients.base import readable_url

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
                body = (
                    payload
                    if isinstance(payload, bytes)
                    else json.dumps(payload).encode()
                )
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
    return list(client.fetch_all())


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
        url = server.url.replace("//", "//me:HIDDEN@") + "/api?key=HIDDEN"

        with pytest.raises(RuntimeError) as raised:
            _fetch(_client(JiraXrayClient, url))

        assert str(raised.value) == f"Request to {server.url}/api failed with HTTP 401"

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

    @pytest.mark.parametrize("two_stage", [True, False])
    @pytest.mark.parametrize("ending", ["empty", "repeated", "overlapping"])
    def test_fewer_cases_than_reported_is_an_error(
        self, serve: Callable[[Route], Server], two_stage: bool, ending: str
    ) -> None:
        """A list that stops early used to be saved as the whole project."""
        healthy = _zephyr_route(230, two_stage=two_stage, totals={"total": 230})
        starts = {"empty": 1000, "repeated": 0, "overlapping": 50}

        def route(request: Request) -> Reply:
            if request.integer("startAt") >= 100:
                request.query["startAt"] = str(starts[ending])
                request.query["maxResults"] = "100"
            return healthy(request)

        arrived = {"empty": 100, "repeated": 100, "overlapping": 150}[ending]

        with pytest.raises(
            ImportobotError, match=f"reported 230 test cases .* only {arrived} arrived"
        ):
            _fetch(_client(ZephyrClient, serve(route).url))

    def test_total_sent_only_with_the_first_page_still_counts(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Later pages may leave the total out."""
        first = _zephyr_route(230, two_stage=False, totals={"total": 230})
        later = _zephyr_route(180, two_stage=False, totals={})

        def route(request: Request) -> Reply:
            return (later if request.integer("startAt") else first)(request)

        with pytest.raises(ImportobotError, match="only 180 arrived"):
            _fetch(_client(ZephyrClient, serve(route).url))

    def test_missing_details_are_an_error(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Cases that were listed but not delivered are named."""
        healthy = _zephyr_route(5)

        def route(request: Request) -> Reply:
            query = request.query.get("query", "")
            if query.startswith("key IN"):
                request.query["query"] = query.replace('"PRJ-T3"', '"PRJ-T99"')
            return healthy(request)

        with pytest.raises(
            ImportobotError, match=r"details for only 4 of 5 .*missing: PRJ-T3\)"
        ):
            _fetch(_client(ZephyrClient, serve(route).url))

    def test_listed_case_without_a_key_is_an_error(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Its details cannot be asked for, so it would be lost."""
        healthy = _zephyr_route(2)

        def route(request: Request) -> Reply:
            status, payload, headers = healthy(request)
            if request.query["query"].startswith("testCase"):
                payload = {"results": [{"key": "PRJ-T0"}, {"id": 7}]}
            return status, payload, headers

        with pytest.raises(ImportobotError, match="without a key"):
            _fetch(_client(ZephyrClient, serve(route).url))

    @pytest.mark.parametrize("wrapper", ["pagination", "paging", "meta", "info"])
    def test_nested_total_is_used(
        self, serve: Callable[[Route], Server], wrapper: str
    ) -> None:
        """Servers differ in where they put the total."""
        route = _zephyr_route(3, two_stage=False, totals={wrapper: {"total": 4}})

        with pytest.raises(ImportobotError, match="reported 4 test cases"):
            _fetch(_client(ZephyrClient, serve(route).url))

    def test_suppressed_error_keeps_what_was_fetched(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """A handler that accepts the loss is not overruled by the count."""
        healthy = _zephyr_route(230, two_stage=False)

        def route(request: Request) -> Reply:
            if request.integer("startAt") >= 100:
                return 503, {}, {}
            return healthy(request)

        client = _client(ZephyrClient, serve(route).url)
        client.set_error_handler(lambda _info: True)

        assert len(_zephyr_keys(client)) == 100

    def test_later_pattern_with_credentials_beats_anonymous_access(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """The first endpoint shows public cases to anybody but rejects tokens."""

        def route(request: Request) -> Reply:
            authorized = "Authorization" in request.headers
            if request.path.startswith("/rest/tests/1.0") and authorized:
                return 401, {}, {}
            return _zephyr_route(3 if authorized else 1)(request)

        assert _zephyr_keys(_client(ZephyrClient, serve(route).url)) == [
            "PRJ-T0",
            "PRJ-T1",
            "PRJ-T2",
        ]

    def test_dual_token_login_sends_both_tokens(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Some gateways want a token of their own next to Jira's."""

        def route(request: Request) -> Reply:
            sent = (
                request.headers.get("Authorization"),
                request.headers.get("X-Authorization"),
            )
            if sent != ("Bearer FIRST", "SECOND"):
                return 401, {}, {}
            return _zephyr_route(3)(request)

        client = _client(ZephyrClient, serve(route).url, tokens=["FIRST", "SECOND"])

        assert len(_zephyr_keys(client)) == 3

    def test_connection_failure_is_explained(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """A plain HTTP server answers a TLS greeting with rubbish."""
        server = serve(_zephyr_route(1))
        url = server.url.replace("http://", "https://")

        with pytest.raises(ImportobotError, match="SSLError") as raised:
            _fetch(_client(ZephyrClient, url))

        assert "SECRET-TOKEN" not in str(raised.value)

    def test_rejected_credentials_are_explained(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Every distinct reason is given once."""
        server = serve(
            lambda request: (
                (401, {}, {}) if "/rest/tests" in request.path else (404, {}, {})
            )
        )

        with pytest.raises(ImportobotError) as raised:
            _fetch(_client(ZephyrClient, server.url))

        assert str(raised.value) == (
            "Unable to establish working connection to Zephyr API at "
            f"{server.url}: HTTP 401 (credentials rejected); HTTP 404"
        )

    def test_login_page_is_explained(self, serve: Callable[[Route], Server]) -> None:
        """An expired session is often answered with a page instead of a 401."""
        page: Reply = (200, b"<html>", {"Content-Type": "text/html"})
        server = serve(lambda _request: page)

        with pytest.raises(ImportobotError, match=r"no JSON \(text/html\)"):
            _fetch(_client(ZephyrClient, server.url))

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

    def test_testrail_documented_address(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """The endpoint sits where the query belongs, and paging is added to it."""
        server = serve(lambda _request: (200, {"cases": []}, {}))

        _fetch(_client(TestRailClient, server.url + "/index.php?/api/v2/get_cases/1"))

        assert server.requests[0].target == "/index.php?/api/v2/get_cases/1&offset=0"

    def test_testrail_unpaginated_list(self, serve: Callable[[Route], Server]) -> None:
        """Servers before 6.7 return a bare list."""
        server = serve(lambda _request: (200, [{"id": 1}], {}))

        assert _fetch(_client(TestRailClient, server.url)) == [[{"id": 1}]]

    def test_jira_server_ignoring_the_offset_does_not_loop(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Without a total, the first page is kept and the repeat is dropped."""
        payload = {"issues": [{"key": "A-1"}], "startAt": 0}
        server = serve(lambda _request: (200, payload, {}))

        assert _fetch(_client(JiraXrayClient, server.url)) == [payload]

    @pytest.mark.parametrize("ending", ["empty", "repeated"])
    def test_jira_fewer_issues_than_reported_is_an_error(
        self, serve: Callable[[Route], Server], ending: str
    ) -> None:
        """A search that stops early used to be saved as complete."""

        def route(request: Request) -> Reply:
            more = request.integer("startAt") > 0
            rows = [] if more and ending == "empty" else [{"key": "A-1"}]
            return 200, {"issues": rows, "total": 9}, {}

        with pytest.raises(
            ImportobotError, match=r"reported 9 issues .* only 1 arrived"
        ):
            _fetch(_client(JiraXrayClient, serve(route).url))

    def test_jira_empty_last_page_is_not_returned(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """It holds no test, but it was converted to an unnamed one."""

        def route(request: Request) -> Reply:
            rows = [] if request.integer("startAt") else [{"key": "A-1"}]
            return 200, {"issues": rows}, {}

        assert _fetch(_client(JiraXrayClient, serve(route).url)) == [
            {"issues": [{"key": "A-1"}]}
        ]

    @staticmethod
    def _jira_cloud(request: Request) -> Reply:
        """Page by token, give no total and ignore the offset, as Jira Cloud does."""
        start = request.integer("nextPageToken")
        rows = [{"key": f"P-{i}"} for i in range(start, min(start + 2, 5))]
        if start + 2 >= 5:
            return 200, {"issues": rows, "isLast": True}, {}
        token = str(start + 2)
        return 200, {"issues": rows, "isLast": False, "nextPageToken": token}, {}

    def test_jira_cloud_token_paging(self, serve: Callable[[Route], Server]) -> None:
        """Every page is fetched, and an offset is not sent next to a token."""
        server = serve(self._jira_cloud)

        pages = _fetch(_client(JiraXrayClient, server.url))

        assert [row["key"] for page in pages for row in page["issues"]] == [
            f"P-{i}" for i in range(5)
        ]
        assert [
            (request.query.get("startAt"), request.query.get("nextPageToken"))
            for request in server.requests
        ] == [("0", None), (None, "2"), (None, "4")]

    @pytest.mark.parametrize("follow_up", [{"nextPageToken": "2"}, {}])
    def test_jira_cloud_paging_that_stops_early_is_an_error(
        self, serve: Callable[[Route], Server], follow_up: dict[str, str]
    ) -> None:
        """A repeated token loops and a missing one loses the remaining issues."""

        def route(request: Request) -> Reply:
            if "nextPageToken" not in request.query:
                return self._jira_cloud(request)
            return 200, {"issues": [{"key": "P-2"}], "isLast": False, **follow_up}, {}

        with pytest.raises(ImportobotError, match="more issues"):
            _fetch(_client(JiraXrayClient, serve(route).url))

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

    @pytest.mark.parametrize(
        ("cls", "rows"), [(TestLinkClient, "data"), (TestRailClient, "cases")]
    )
    def test_fewer_rows_than_reported_is_an_error(
        self, serve: Callable[[Route], Server], cls: type[BaseAPIClient], rows: str
    ) -> None:
        """The total is compared when the server gives one."""
        server = serve(lambda _request: (200, {rows: [{"id": 1}], "total": 3}, {}))

        with pytest.raises(ImportobotError, match=r"reported 3 .* only 1 arrived"):
            _fetch(_client(cls, server.url))


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        (
            "https://user:pw@h:8443/api?token=x#y",  # pragma: allowlist secret
            "https://h:8443/api",
        ),
        (
            "https://t.example/index.php?/api/v2/get_cases/1&key=x",
            "https://t.example/index.php?/api/v2/get_cases/1",
        ),
    ],
)
def test_readable_url_keeps_the_endpoint_only(url: str, shown: str) -> None:
    """TestRail has its endpoint in the query, which must stay visible."""
    assert readable_url(url) == shown


class TestUnusableAnswers:
    """Answers with status 200 that hold no test cases."""

    @pytest.mark.parametrize("cls", [JiraXrayClient, TestLinkClient, TestRailClient])
    def test_page_that_is_not_json_is_described(
        self, serve: Callable[[Route], Server], cls: type[BaseAPIClient]
    ) -> None:
        """The JSON error alone does not say which address is wrong."""
        page: Reply = (200, b"<html>", {"Content-Type": "text/html"})
        server = serve(lambda _request: page)
        url = f"{server.url}/api?api_token=HIDDEN"

        with pytest.raises(ImportobotError) as raised:
            _fetch(_client(cls, url))

        assert str(raised.value) == (
            f"{server.url}/api did not return JSON (HTTP 200, text/html). "
            "Check the API URL and the credentials."
        )

    @pytest.mark.parametrize(
        ("cls", "payload", "message"),
        [
            (
                TestLinkClient,
                [{"code": 2000, "message": "invalid developer key"}],
                "invalid developer key",
            ),
            (
                TestLinkClient,
                {"code": 2000, "message": "invalid developer key"},
                "invalid developer key",
            ),
            (TestLinkClient, {"error": "no such project"}, "no such project"),
            (
                JiraXrayClient,
                {"errorMessages": ["bad JQL", "no project"]},
                "bad JQL; no project",
            ),
            (TestRailClient, {"error": "Not a valid ID"}, "Not a valid ID"),
        ],
    )
    def test_error_sent_as_success_is_reported(
        self,
        serve: Callable[[Route], Server],
        cls: type[BaseAPIClient],
        payload: Any,
        message: str,
    ) -> None:
        """It used to be saved as if it were test data."""
        server = serve(lambda _request: (200, payload, {}))

        with pytest.raises(ImportobotError) as raised:
            _fetch(_client(cls, server.url))

        assert str(raised.value) == f"{server.url} reported an error: {message}"

    def test_zephyr_error_sent_as_success_is_reported(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """The probe used to take any object for a working endpoint."""
        payload = {"errorMessages": ["Zephyr is not licensed"]}
        server = serve(lambda _request: (200, payload, {}))

        with pytest.raises(ImportobotError, match="Zephyr is not licensed"):
            _fetch(_client(ZephyrClient, server.url))

    def test_token_echoed_by_the_server_is_masked(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """Error messages end up in logs."""
        payload = {"error": "unknown key SECRET-TOKEN"}
        server = serve(lambda _request: (200, payload, {}))

        with pytest.raises(ImportobotError, match=r"unknown key \*\*\*$"):
            _fetch(_client(TestLinkClient, server.url))

    @pytest.mark.parametrize(
        ("cls", "field"), [(JiraXrayClient, "issues"), (TestLinkClient, "data")]
    )
    def test_answer_without_the_expected_list_is_an_error(
        self, serve: Callable[[Route], Server], cls: type[BaseAPIClient], field: str
    ) -> None:
        """Another endpoint's answer is not an empty project."""
        server = serve(lambda _request: (200, {"version": 1}, {}))

        with pytest.raises(ImportobotError, match=f"no '{field}' list"):
            _fetch(_client(cls, server.url))

    def test_single_jira_issue_is_accepted(
        self, serve: Callable[[Route], Server]
    ) -> None:
        """The address of one issue answers with the issue itself."""
        issue = {"key": "A-1", "fields": {"summary": "Log in"}}
        server = serve(lambda _request: (200, issue, {}))

        assert _fetch(_client(JiraXrayClient, server.url)) == [issue]
