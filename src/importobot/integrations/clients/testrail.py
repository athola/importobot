"""TestRail API client for retrieving test runs and cases."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from importobot.integrations.clients.base import (
    BaseAPIClient,
    ProgressCallback,
    ignore_progress,
)

_OFFSET_PATTERN = re.compile(r"[?&]offset=(\d+)")


class TestRailClient(BaseAPIClient):
    """Manage interactions with the TestRail API to retrieve test runs and cases."""

    __test__ = False

    def __init__(self, **kwargs: Any) -> None:
        """Initialize the TestRailClient with API connection parameters."""
        super().__init__(**kwargs)
        if self.user and self.tokens:
            self._session.auth = (self.user, self.tokens[0])

    def _auth_headers(self) -> dict[str, str]:
        """Return empty auth headers for TestRail Basic authentication.

        TestRail uses HTTP Basic authentication with (username, API token) credentials.
        Instead of setting custom Authorization headers like Bearer tokens, TestRail
        configures the requests session directly via self._session.auth = (user, token)
        in the __init__ method. The requests library then automatically handles
        the Basic authentication headers for all requests made through this session.

        Returns:
            Empty dict since authentication is handled by session.auth, not headers.
        """
        return {}

    def fetch_all(
        self, progress_cb: ProgressCallback = ignore_progress
    ) -> Iterator[dict[str, Any]]:
        """Retrieve all items of a TestRail list endpoint, handling pagination.

        TestRail's own pages carry no total. It is compared with what arrived
        when a server gives one.
        """
        self._error_suppressed = False
        total: int | None = None
        received = 0
        offset = 0
        page = 1
        while True:
            params = {"offset": offset}
            payload = self._request_json(
                "GET", self.api_url, params=params, headers=self._auth_headers()
            )

            # Servers before TestRail 6.7 return an unpaginated list
            paginated = isinstance(payload, dict)
            self._require_results(
                payload,
                "cases",
                found=isinstance(payload, list)
                or (paginated and not payload.get("error")),
            )
            rows = self._rows(payload) if paginated else payload
            received += len(rows)
            total = payload.get("total", total) if paginated else None
            progress_cb(items=len(rows), total=total, page=page)
            yield payload

            next_link = (payload.get("_links") or {}).get("next") if paginated else None
            if not next_link:
                break

            # Native links read "/api/v2/get_cases/1&limit=250&offset=250", which
            # has no query string for a URL parser to find.
            match = _OFFSET_PATTERN.search(next_link)
            next_offset = int(match.group(1)) if match else offset + len(rows)
            if next_offset <= offset:
                raise RuntimeError(
                    f"TestRail pagination did not advance past offset {offset}"
                )
            offset = next_offset
            page += 1

        self._require_complete(received, total, "items")

    @staticmethod
    def _rows(payload: dict[str, Any]) -> list[Any]:
        """Return the page's items, whichever endpoint they came from."""
        return next(
            (value for value in payload.values() if isinstance(value, list)), []
        )


__all__ = ["TestRailClient"]
