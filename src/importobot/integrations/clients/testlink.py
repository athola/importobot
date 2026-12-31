"""TestLink API client for retrieving test suites."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from importobot.integrations.clients.base import (
    BaseAPIClient,
    ProgressCallback,
    ignore_progress,
)


class TestLinkClient(BaseAPIClient):
    """Client for interacting with the TestLink XML-RPC JSON bridge endpoint."""

    __test__ = False

    def fetch_all(
        self, progress_cb: ProgressCallback = ignore_progress
    ) -> Iterator[dict[str, Any]]:
        """Retrieve all test suites from the TestLink API, handling pagination.

        Raises:
            APIResponseError: If the server reports an error, which TestLink does
                with a successful status, or delivers less than it reported.
        """
        self._error_suppressed = False
        total: int | None = None
        received = 0
        next_cursor: str | None = None
        page = 1
        while True:
            payload = {
                "devKey": self.tokens[0] if self.tokens else "",
                "command": "fetchTestSuite",
                "project": self._project_value(),
            }
            if next_cursor:
                payload["next"] = next_cursor

            body = self._request_json(
                "POST",
                self.api_url,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            self._require_results(
                body,
                "data",
                found=isinstance(body, dict) and isinstance(body.get("data"), list),
            )
            data = body.get("data", [])
            received += len(data)
            total = body.get("total", total)
            progress_cb(items=len(data), total=total, page=page)
            yield body

            previous_cursor, next_cursor = next_cursor, body.get("next")
            if not next_cursor:
                break
            if next_cursor == previous_cursor:
                raise RuntimeError(
                    f"TestLink pagination did not advance past {next_cursor!r}"
                )
            page += 1

        self._require_complete(received, total, "suites")


__all__ = ["TestLinkClient"]
