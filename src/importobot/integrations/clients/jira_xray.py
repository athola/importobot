"""JIRA/Xray API client for retrieving test issues."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from importobot.integrations.clients.base import (
    APIResponseError,
    BaseAPIClient,
    ProgressCallback,
    ignore_progress,
    row_identities,
)
from importobot.utils.logging import get_logger

logger = get_logger()


class JiraXrayClient(BaseAPIClient):
    """Client for performing Jira/Xray issue searches."""

    __test__ = False
    _page_size = 200

    @staticmethod
    def _quote_jql(value: str) -> str:
        """Quote a project reference unless it is a plain numeric id."""
        if value.isdigit():
            return value
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'

    def fetch_all(
        self, progress_cb: ProgressCallback = ignore_progress
    ) -> Iterator[dict[str, Any]]:
        """Retrieve all issues from the Jira/Xray API, handling pagination.

        Raises:
            APIResponseError: If the server delivers fewer issues than it reported.
        """
        self._error_suppressed = False
        position: dict[str, Any] | None = {"startAt": 0}
        seen: set[str] = set()
        total: int | None = None
        received = 0
        page = 1
        while position is not None:
            payload = self._fetch_page(position)
            issues = payload.get("issues") or []
            total = payload.get("total", total)
            new = row_identities(issues) - seen
            # A page without new issues holds nothing to convert
            if new or page == 1:
                progress_cb(items=len(issues), total=total, page=page)
                yield payload

            elif issues:
                logger.warning(
                    "Server repeated a page instead of advancing past %s issues",
                    received,
                )

            seen |= new
            received += len(issues)
            page += 1
            finished = not new or (total is not None and received >= total)
            position = self._next_position(payload, position, received, finished)

        self._require_complete(len(seen), total, "issues")

    def _fetch_page(self, position: dict[str, Any]) -> dict[str, Any]:
        """Request one page of the search."""
        params: dict[str, Any] = {**position, "maxResults": self._page_size}
        project_ref = self._project_value()
        if project_ref is not None:
            params["jql"] = f"project={self._quote_jql(str(project_ref))}"

        payload = self._request_json(
            "GET", self.api_url, params=params, headers=self._auth_headers()
        )
        # The address of a single issue answers with the issue itself
        self._require_results(
            payload,
            "issues",
            found=isinstance(payload, dict)
            and (isinstance(payload.get("issues"), list) or "fields" in payload),
        )
        return dict(payload)

    @staticmethod
    def _next_position(
        payload: dict[str, Any],
        current: dict[str, Any],
        received: int,
        finished: bool,
    ) -> dict[str, Any] | None:
        """Return the parameters of the next page, or None after the last one.

        Jira Server counts from an offset. Jira Cloud hands out a token for the
        next page and says which page is the last, but gives no total.
        """
        token = payload.get("nextPageToken")
        if payload.get("isLast"):
            return None
        if token and token != current.get("nextPageToken"):
            return {"nextPageToken": token}
        stopped = finished or "nextPageToken" in current
        if token or (stopped and payload.get("isLast") is False):
            raise APIResponseError(
                f"Jira announced more issues after the first {received} but did "
                "not deliver them"
            )
        return None if stopped else {"startAt": received}


__all__ = ["JiraXrayClient"]
