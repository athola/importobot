"""JIRA/Xray API client for retrieving test issues."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from importobot.integrations.clients.base import (
    BaseAPIClient,
    ProgressCallback,
    ignore_progress,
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
        """Retrieve all issues from the Jira/Xray API, handling pagination."""
        start_at = 0
        total: int | None = None
        previous: list[Any] = []
        while True:
            params: dict[str, Any] = {
                "startAt": start_at,
                "maxResults": self._page_size,
            }
            project_ref = self._project_value()
            if project_ref is not None:
                params["jql"] = f"project={self._quote_jql(str(project_ref))}"

            response = self._request(
                "GET", self.api_url, params=params, headers=self._auth_headers()
            )
            payload = response.json()
            issues = payload.get("issues", [])
            if issues and issues == previous:
                logger.warning(
                    "Server repeated a page instead of advancing past %s issues",
                    start_at,
                )
                break
            previous = issues
            total = payload.get("total", total)
            progress_cb(
                items=len(issues),
                total=total,
                page=(start_at // self._page_size) + 1,
            )
            yield payload

            start_at += len(issues)
            if total is not None and start_at >= total:
                break
            if not issues:
                break


__all__ = ["JiraXrayClient"]
