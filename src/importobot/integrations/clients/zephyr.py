"""Zephyr API client for retrieving test cases with adaptive API discovery."""

from __future__ import annotations

import base64
import logging
from collections.abc import Iterator
from enum import Enum
from http import HTTPStatus
from typing import Any, ClassVar
from urllib.parse import urlparse

import requests

from importobot.integrations.clients.base import (
    APIResponseError,
    BaseAPIClient,
    ProgressCallback,
    _KeyBatch,
    ignore_progress,
    readable_url,
    reported_error,
    row_identities,
)
from importobot.utils.logging import get_logger

logger = get_logger()

_DETAIL_FIELDS = "key,name,status,testScript,customFields"


class ZephyrClient(BaseAPIClient):
    """
    Manage interactions with the Zephyr API to retrieve test cases.

    This client will automatically discover and adapt to different Zephyr API patterns,
    authentication methods, and pagination strategies.
    """

    __test__ = False

    # Configurable page sizes with auto-detection defaults
    DEFAULT_PAGE_SIZES: ClassVar[list[int]] = [100, 200, 250, 500]

    # Multiple API endpoint patterns to try
    API_PATTERNS: ClassVar[list[dict[str, Any]]] = [
        # Two-stage approach: keys from /rest/tests/1.0, details from /rest/atm/1.0
        {
            "name": "working_two_stage",
            "keys_search": "/rest/tests/1.0/testcase/search",
            "details_search": "/rest/atm/1.0/testcase/search",
            "requires_keys_stage": True,
            "supports_field_selection": True,
        },
        # Direct search approach - single endpoint for full test case data
        {
            "name": "direct_search",
            "testcase_search": "/rest/atm/1.0/testcase/search",
            "requires_keys_stage": False,
            "supports_field_selection": True,
        },
        {
            "name": "direct_search_rest_tests",
            "testcase_search": "/rest/tests/1.0/testcase/search",
            "requires_keys_stage": False,
            "supports_field_selection": True,
        },
        {
            "name": "two_stage_rest_tests",
            "keys_search": "/rest/tests/1.0/testcase/search",
            "details_search": "/rest/tests/1.0/testcase/search",
            "requires_keys_stage": True,
            "supports_field_selection": True,
        },
        # Alternative Zephyr patterns
        {
            "name": "alternative",
            "testcase_search": "/rest/zephyr/latest/testcase",
            "requires_keys_stage": False,
            "supports_field_selection": False,
        },
    ]

    class AuthType(Enum):
        """Supported Zephyr authentication strategies."""

        BEARER = "bearer"
        API_KEY = "api_key"
        BASIC = "basic"
        DUAL_TOKEN = "dual_token"

    # Multiple authentication strategies
    AUTH_STRATEGIES: ClassVar[list[dict[str, Any]]] = [
        {"type": AuthType.BEARER, "header": "Authorization", "format": "Bearer {}"},
        {"type": AuthType.BASIC, "use_session_auth": True},
        {"type": AuthType.DUAL_TOKEN, "headers": ["Authorization", "X-Authorization"]},
        # Sends no credential, so it finds only what anonymous users may see
        {"type": AuthType.API_KEY, "header": "X-Atlassian-Token", "format": "no-check"},
    ]

    def __init__(self, **kwargs: Any) -> None:
        """Initialize ZephyrClient with API connection parameters."""
        verify_ssl = kwargs.pop("verify_ssl", True)
        super().__init__(verify_ssl=verify_ssl, **kwargs)
        self._discovered_pattern: dict[str, Any] | None = None
        self._working_auth_strategy: dict[str, Any] | None = None
        self._effective_page_size: int = self.DEFAULT_PAGE_SIZES[0]
        # Why the probes failed, one entry per kind of failure
        self._probe_failures: dict[str, str] = {}
        self._base_roots = self._candidate_roots(self.api_url)
        self._base_root = self._base_roots[0]

    @staticmethod
    def _candidate_roots(api_url: str) -> list[str]:
        """Return the addresses the REST API may live under, likeliest first.

        Jira is often served under a context path (``https://host/jira``), but
        users also paste endpoint or page addresses, so the bare host is tried
        when nothing answers below the path.
        """
        parsed = urlparse(api_url)
        if not parsed.netloc:
            return [api_url.rstrip("/")]
        host = f"{parsed.scheme}://{parsed.netloc}"
        context = f"{parsed.path.rstrip('/')}/".split("/rest/")[0].rstrip("/")
        return [f"{host}{context}", host] if context else [host]

    def _build_pattern_url(self, path: str) -> str:
        """Build a URL for a given pattern path below the API's base address."""
        if path.startswith(("http://", "https://")):
            return path
        return f"{self._base_root}/{path.lstrip('/')}"

    @staticmethod
    def _pattern_uses_project_param(pattern: dict[str, Any]) -> bool:
        """Determine if API pattern accepts separate `projectKey` parameter."""
        path = pattern.get("testcase_search") or pattern.get("keys_search") or ""
        return "rest/atm" in path

    def _build_probe_request(
        self,
        pattern: dict[str, Any],
        project_ref: str | int | None,
        *,
        page_size: int = 1,
        fields: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Construct a test request for API discovery and page-size detection."""
        if pattern["requires_keys_stage"]:
            if project_ref is None:
                return self._build_pattern_url(pattern["keys_search"]), {
                    "maxResults": page_size,
                    "fields": "key",
                }

            params: dict[str, Any] = {
                "query": f'testCase.projectKey IN ("{project_ref}")',
                "maxResults": page_size,
                "fields": "key",
            }
            return self._build_pattern_url(pattern["keys_search"]), params

        params = {
            "maxResults": page_size,
            "fields": fields,
        }
        if project_ref is not None:
            params["query"] = f'testCase.projectKey IN ("{project_ref}")'
            if self._pattern_uses_project_param(pattern):
                params.setdefault("projectKey", project_ref)

        return self._build_pattern_url(pattern["testcase_search"]), params

    @staticmethod
    def _clean_params(params: dict[str, Any]) -> dict[str, Any]:
        """Remove `None` values from parameters to prevent sending ambiguous values."""
        return {key: value for key, value in params.items() if value is not None}

    @staticmethod
    def _extract_results(payload: Any) -> list[dict[str, Any]]:
        """Normalize payloads into a list of result dictionaries.

        Supports various Zephyr endpoint response structures, including:
        - Standard: `{"results": [...]}`
        - Alternative: `{"data": [...]}`
        - Direct list: `[...]`
        - Nested: `{"testCases": [...]}` or `{"cases": [...]}`
        - Wrapped: `{"value": {"results": [...]}}`
        - Legacy: `{"items": [...]}`
        """
        if isinstance(payload, list):
            return payload

        if not isinstance(payload, dict):
            return []

        # Try common result containers
        for key in ["results", "data", "testCases", "cases", "items", "values"]:
            results = payload.get(key)
            if isinstance(results, list):
                return results

        # Try nested structures (e.g., {"value": {"results": [...]}})
        for key in ["value", "response", "content"]:
            nested = payload.get(key)
            if isinstance(nested, dict):
                for nested_key in ["results", "data", "testCases", "cases", "items"]:
                    nested_results = nested.get(nested_key)
                    if isinstance(nested_results, list):
                        return nested_results

        # Try single item wrapped in dict
        if any(key in payload for key in ["key", "id", "name", "testScript"]):
            return [payload]

        return []

    @staticmethod
    def _get_total_from_dict(payload: dict[str, Any]) -> int | None:
        """Extract the total count from a dictionary.

        ``count`` and ``size`` are not used: servers also give them the length of
        the current page, and stopping there would lose every later page.
        """
        for key in ["total", "totalCount"]:
            total = payload.get(key)
            if isinstance(total, int):
                return total
        return None

    @staticmethod
    def _get_total_from_nested_dict(
        payload: dict[str, Any], parent_keys: list[str]
    ) -> int | None:
        """Extract the total count from a nested dictionary."""
        for parent_key in parent_keys:
            nested_dict = payload.get(parent_key)
            if isinstance(nested_dict, dict):
                total = ZephyrClient._get_total_from_dict(nested_dict)
                if total is not None:
                    return total
        return None

    @staticmethod
    def _extract_total(payload: Any, default_value: int | None = None) -> int | None:
        """Retrieve the total count from the payload if available."""
        if not isinstance(payload, dict):
            return default_value

        total = ZephyrClient._get_total_from_dict(payload)
        if total is not None:
            return total

        total = ZephyrClient._get_total_from_nested_dict(
            payload, ["pagination", "paging", "meta", "info"]
        )
        if total is not None:
            return total

        total = ZephyrClient._get_total_from_nested_dict(
            payload, ["value", "response", "content"]
        )
        if total is not None:
            return total

        return default_value

    def fetch_all(
        self, progress_cb: ProgressCallback = ignore_progress
    ) -> Iterator[dict[str, Any]]:
        """Retrieve test cases using auto-discovered API pattern and authentication.

        Raises:
            APIResponseError: If no endpoint answers, or if fewer test cases arrive
                than the server reported.
        """
        self._error_suppressed = False
        if not self._discover_working_configuration():
            reasons = "; ".join(self._probe_failures.values()) or "no usable endpoint"
            raise APIResponseError(
                "Unable to establish working connection to Zephyr API at "
                f"{readable_url(self.api_url)}: {reasons}"
            )

        # Use the discovered pattern to fetch data
        requires_keys_stage = (
            self._discovered_pattern and self._discovered_pattern["requires_keys_stage"]
        )
        if requires_keys_stage:
            yield from self._fetch_with_keys_stage(progress_cb)
            return

        yield from self._fetch_direct_search(progress_cb)

    def _discover_working_configuration(self) -> bool:
        """Discover working API pattern and authentication strategy.

        Every endpoint is tried with the supplied credentials before any is tried
        without them. An endpoint may reject a token and still show its public
        cases, which would hide a later endpoint that accepts the token.
        """
        if self._discovered_pattern and self._working_auth_strategy:
            return True

        self._probe_failures.clear()
        project_ref = self._project_value()
        usable = [auth for auth in self.AUTH_STRATEGIES if self._has_credentials(auth)]
        anonymous = [a for a in usable if a["type"] == self.AuthType.API_KEY]
        authenticated = [a for a in usable if a not in anonymous]

        for strategies in filter(None, (authenticated, anonymous)):
            for root in self._base_roots:
                self._base_root = root
                for pattern in self._candidate_patterns(project_ref):
                    auth_strategy = self._try_pattern(pattern, project_ref, strategies)
                    if auth_strategy is not None:
                        self._use_configuration(pattern, auth_strategy, project_ref)
                        return True

        logger.error("Failed to discover working Zephyr API configuration")
        return False

    def _use_configuration(
        self,
        pattern: dict[str, Any],
        auth_strategy: dict[str, Any],
        project_ref: str | int | None,
    ) -> None:
        """Remember a combination that works and settle its page size."""
        self._discovered_pattern = pattern
        self._working_auth_strategy = auth_strategy
        self._detect_optimal_page_size(pattern, auth_strategy, project_ref)

        if auth_strategy["type"] == self.AuthType.API_KEY and self.tokens:
            logger.warning(
                "Zephyr rejected the supplied credentials; continuing with "
                "anonymous access, which may not include every test case"
            )
        logger.info(
            "Discovered working configuration: API pattern=%s, Auth=%s, Page size=%d",
            pattern["name"],
            str(auth_strategy["type"]),
            self._effective_page_size,
        )

    def _candidate_patterns(
        self, project_ref: str | int | None
    ) -> Iterator[dict[str, Any]]:
        """Yield candidate API patterns for discovery.

        Logs debug messages for patterns being attempted or skipped.
        """
        for pattern in self.API_PATTERNS:
            if pattern.get("requires_keys_stage") and not project_ref:
                logger.debug(
                    "Skipping API pattern %s because no project reference was supplied",
                    pattern["name"],
                )
                continue
            logger.debug("Trying API pattern: %s", pattern["name"])
            yield pattern

    def _try_pattern(
        self,
        pattern: dict[str, Any],
        project_ref: str | int | None,
        strategies: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Return the first of the strategies that works for an API pattern.

        Logs debug messages for authentication strategies being attempted.
        """
        fields = "key" if pattern["supports_field_selection"] else None

        for auth_strategy in strategies:
            logger.debug("Trying auth strategy: %s", auth_strategy["type"])
            if self._test_api_connection(
                pattern,
                auth_strategy,
                project_ref,
                fields=fields,
            ):
                return auth_strategy
        return None

    def _has_credentials(self, auth_strategy: dict[str, Any]) -> bool:
        """Check that a strategy would send a credential the client holds.

        Otherwise it would go out as an anonymous request under another name.
        """
        required = {
            self.AuthType.BEARER: bool(self.tokens),
            self.AuthType.BASIC: bool(self.user and self.tokens),
            self.AuthType.DUAL_TOKEN: len(self.tokens) > 1,
        }
        return required.get(auth_strategy["type"], True)

    def _test_api_connection(
        self,
        pattern: dict[str, Any],
        auth_strategy: dict[str, Any],
        project_ref: str | int | None,
        *,
        fields: str | None,
    ) -> bool:
        """Test if an API pattern and auth strategy combination is functional.

        The reason for a failure is kept for the error raised if nothing works.
        """
        headers = self._build_auth_headers(auth_strategy)
        test_url, params = self._build_probe_request(
            pattern, project_ref, page_size=1, fields=fields
        )
        try:
            response = self._session.get(
                test_url,
                params=self._clean_params(params),
                headers=headers,
                timeout=10,
                verify=self._verify_ssl,
                allow_redirects=False,
            )
        except requests.RequestException as error:
            failure: str | None = self._describe_connection_error(error)
        else:
            logger.debug(
                "Probe: status=%s url=%s auth=%s verify=%s",
                response.status_code,
                response.request.url,
                auth_strategy["type"].value,
                self._verify_ssl,
            )
            failure = self._describe_unusable_answer(response, pattern)

        if failure is None:
            return True
        kind = failure.split(":")[0]
        rejected = kind.startswith(("HTTP 401", "HTTP 403"))
        logger.log(
            logging.WARNING if rejected else logging.DEBUG,
            "%s with API pattern %s, auth %s: %s",
            "Authentication failed" if rejected else "Probe failed",
            pattern["name"],
            auth_strategy["type"].value,
            failure,
        )
        self._probe_failures.setdefault(kind, failure)
        return False

    @staticmethod
    def _describe_connection_error(error: requests.RequestException) -> str:
        """Name a transport failure without the address, which holds the query."""
        cause = error.args[0] if error.args else error
        return f"{type(error).__name__}: {getattr(cause, 'reason', cause)}"

    def _describe_unusable_answer(
        self, response: requests.Response, pattern: dict[str, Any]
    ) -> str | None:
        """Return why an endpoint cannot be used, or None if it can."""
        status = int(response.status_code)
        if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            return f"HTTP {status} (credentials rejected)"
        if status != HTTPStatus.OK:
            return f"HTTP {status}"
        try:
            data = response.json()
        except ValueError:
            content_type = response.headers.get("Content-Type", "no content type")
            return f"HTTP {status} with no JSON ({content_type})"
        if self._extract_results(data):
            return None
        error = reported_error(data)
        if error:
            return f"error reported by the server: {self._mask_tokens(error)}"
        # An empty project is a valid answer, but an endpoint that lists no keys
        # may simply not know the query
        if data and isinstance(data, dict) and not pattern["requires_keys_stage"]:
            return None
        return "no test cases listed"

    def _detect_optimal_page_size(
        self,
        pattern: dict[str, Any],
        auth_strategy: dict[str, Any],
        project_ref: str | int | None,
    ) -> None:
        """Detect the optimal page size by iteratively testing different values."""
        for page_size in self.DEFAULT_PAGE_SIZES:
            headers = self._build_auth_headers(auth_strategy)
            test_url, params = self._build_probe_request(
                pattern,
                project_ref,
                page_size=page_size,
                fields="key" if pattern["supports_field_selection"] else None,
            )
            try:
                response = self._session.get(
                    test_url,
                    params=self._clean_params(params),
                    headers=headers,
                    timeout=10,
                    verify=self._verify_ssl,
                    allow_redirects=False,
                )
            except requests.RequestException as error:
                failure: str | None = self._describe_connection_error(error)
            else:
                failure = self._describe_unusable_answer(response, pattern)
            if failure is None:
                self._effective_page_size = page_size
                logger.debug("Detected optimal page size: %d", page_size)
                return
            logger.warning("Page size %d cannot be used: %s", page_size, failure)

        # Default to smallest page size if probing fails
        self._effective_page_size = self.DEFAULT_PAGE_SIZES[0]
        logger.warning("Using default page size: %d", self._effective_page_size)

    def _build_auth_headers(
        self, auth_strategy: dict[str, Any] | None
    ) -> dict[str, str]:
        """Construct authentication headers based on the specified strategy."""
        self._session.auth = None
        headers: dict[str, str] = {}

        if not auth_strategy:
            return headers

        strategy_type = auth_strategy["type"]

        if strategy_type == self.AuthType.BEARER:
            if self.tokens:
                headers[auth_strategy["header"]] = auth_strategy["format"].format(
                    self.tokens[0]
                )

        elif strategy_type == self.AuthType.API_KEY:
            headers[auth_strategy["header"]] = auth_strategy["format"]

        elif strategy_type == self.AuthType.BASIC:
            if self.user and self.tokens:
                self._session.auth = (self.user, self.tokens[0])
                credentials = f"{self.user}:{self.tokens[0]}".encode()
                headers["Authorization"] = "Basic " + base64.b64encode(
                    credentials
                ).decode("ascii")

        elif strategy_type == self.AuthType.DUAL_TOKEN:
            if len(self.tokens) >= 1:
                headers["Authorization"] = f"Bearer {self.tokens[0]}"
            if len(self.tokens) >= 2:
                headers["X-Authorization"] = self.tokens[1]

        headers["Accept"] = "application/json"
        return headers

    def _fetch_with_keys_stage(
        self, progress_cb: ProgressCallback
    ) -> Iterator[dict[str, Any]]:
        """Retrieve data using two-stage pattern: first keys, then their details."""
        if not self._discovered_pattern:
            return

        fetched = 0
        for key_batch in self._fetch_all_keys(progress_cb):
            details = self._fetch_details_for_keys(key_batch.keys)
            if not details:
                continue
            fetched += len(details)
            progress_cb(items=len(details), total=key_batch.total, page=key_batch.page)
            yield {
                "results": details,
                "total": fetched if key_batch.total is None else key_batch.total,
            }
        if fetched == 0:
            logger.warning("No test case keys found")

    def _fetch_direct_search(
        self, progress_cb: ProgressCallback
    ) -> Iterator[dict[str, Any]]:
        """Retrieve data directly using the search endpoint with pagination."""
        if not self._discovered_pattern:
            return

        params: dict[str, Any] = {}
        if self._discovered_pattern["supports_field_selection"]:
            params["fields"] = _DETAIL_FIELDS

        project_ref = self._project_value()
        if project_ref:
            params["query"] = f'testCase.projectKey IN ("{project_ref}")'
            if self._pattern_uses_project_param(self._discovered_pattern):
                params["projectKey"] = str(project_ref)

        pages = self._pages(self._discovered_pattern["testcase_search"], params)
        for page, (payload, results) in enumerate(pages, 1):
            progress_cb(
                items=len(results), total=self._extract_total(payload), page=page
            )
            yield payload

    def _fetch_all_keys(self, progress_cb: ProgressCallback) -> Iterator[_KeyBatch]:
        """Yield key batches for two-stage approach without buffering all keys."""
        if not self._discovered_pattern:
            return

        params = {
            "query": f'testCase.projectKey IN ("{self._project_value()}")',
            "fields": "key",
        }
        pages = self._pages(self._discovered_pattern["keys_search"], params)
        for page, (payload, results) in enumerate(pages, 1):
            batch_keys = [result["key"] for result in results if result.get("key")]
            if len(batch_keys) < len(results):
                raise APIResponseError(
                    f"Zephyr listed {len(results) - len(batch_keys)} test cases "
                    "without a key, so their details cannot be fetched"
                )
            total = self._extract_total(payload)
            # Items are counted when their details arrive
            progress_cb(items=0, total=total, page=page)
            yield _KeyBatch(batch_keys, total, page)

    def _fetch_details_for_keys(self, keys: list[str]) -> list[dict[str, Any]]:
        """Retrieve detailed information for a specific batch of keys."""
        if not self._discovered_pattern or not keys:
            return []

        # Format keys for query: "KEY1", "KEY2", "KEY3"
        formatted_keys = ", ".join(f'"{key}"' for key in keys)
        params = {"query": f"key IN ({formatted_keys})", "fields": _DETAIL_FIELDS}

        details: list[dict[str, Any]] = []
        for _, results in self._pages(
            self._discovered_pattern["details_search"], params, expected=len(keys)
        ):
            details.extend(results)
        delivered = {detail.get("key") for detail in details}
        missing = [key for key in keys if key not in delivered]
        if missing and not self._error_suppressed:
            shown = ", ".join(missing[:10]) + (", ..." if len(missing) > 10 else "")
            raise APIResponseError(
                f"Zephyr delivered details for only {len(keys) - len(missing)} of "
                f"{len(keys)} listed test cases (missing: {shown})"
            )
        return details

    def _pages(
        self, path: str, params: dict[str, Any], *, expected: int | None = None
    ) -> Iterator[tuple[Any, list[dict[str, Any]]]]:
        """Yield each page of a search with its results until none are left.

        Servers may return fewer rows than requested, so a short page is not
        taken as the last one. The search ends at the reported total, at an
        empty page, or at a page repeating rows already seen, which is how a
        server that ignores ``startAt`` shows itself.

        Args:
            path: Search endpoint.
            params: Query parameters without the paging ones.
            expected: Number of rows to stop at when it is known in advance. The
                caller then checks that they arrived.

        Raises:
            APIResponseError: If fewer rows arrive than the server reported.
        """
        url = self._build_pattern_url(path)
        seen: set[str] = set()
        total = expected
        offset = 0
        while True:
            payload = self._request_json(
                "GET",
                url,
                params={
                    **params,
                    "maxResults": expected or self._effective_page_size,
                    "startAt": offset,
                },
                headers=self._build_auth_headers(self._working_auth_strategy),
            )
            results = self._extract_results(payload)
            self._require_results(
                payload,
                "results",
                found=bool(results) or reported_error(payload) is None,
            )
            new = row_identities(results) - seen
            total = self._extract_total(payload, total)
            if new:
                seen |= new
                offset += len(results)
                yield payload, results
            elif results:
                logger.warning(
                    "Server repeated a page instead of advancing past %s rows", offset
                )
            if not new or (total is not None and offset >= total):
                break
        if expected is None:
            self._require_complete(len(seen), total, "test cases")


__all__ = ["ZephyrClient"]
