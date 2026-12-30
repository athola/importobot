"""Base API client with shared functionality for all platform clients.

This module provides BaseAPIClient with retry logic, circuit breaker, rate limiting,
and error handling hooks used by all platform-specific API clients.
"""

from __future__ import annotations

import time
import warnings
from collections.abc import Callable, Iterable, Iterator
from http import HTTPStatus
from importlib import metadata
from typing import Any, ClassVar, NamedTuple, Protocol, runtime_checkable
from urllib.parse import urljoin, urlparse

import requests

from importobot.exceptions import ImportobotError
from importobot.utils.logging import get_logger
from importobot.utils.rate_limiter import RateLimiter

logger = get_logger()

BACKOFF_BASE = 2.0
MAX_RETRY_DELAY_SECONDS = 30.0
# Longest wait accepted from a server's Retry-After header
MAX_RETRY_AFTER_SECONDS = 300.0
# Connect and read timeouts
REQUEST_TIMEOUT_SECONDS = (10, 60)
MAX_REDIRECTS = 5
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


ProgressCallback = Callable[..., None]


def ignore_progress(**_info: Any) -> None:
    """Report progress to nobody."""


class APIResponseError(ImportobotError, RuntimeError):
    """A server's answer is incomplete, or is not the test data asked for.

    It is also a ``RuntimeError`` because that is what the clients raise for
    failed requests, so callers can catch both in one place.
    """


def readable_url(url: str) -> str:
    """Return the address without the parts that may hold a secret.

    Query parameters are dropped, except for the endpoint that TestRail puts
    where the query belongs (``index.php?/api/v2/get_cases/1``).
    """
    parsed = urlparse(url)
    endpoint = parsed.query.split("&")[0] if parsed.query.startswith("/") else ""
    host = parsed.netloc.rpartition("@")[2]
    return parsed._replace(netloc=host, query=endpoint, fragment="").geturl()


def row_identities(rows: Iterable[Any]) -> set[str]:
    """Return what tells the rows of a search result apart."""
    return {
        str((row.get("key") or row.get("id") if isinstance(row, dict) else None) or row)
        for row in rows
    }


def reported_error(payload: Any) -> str | None:
    """Return the message of an error that was sent as a successful answer."""
    # TestLink wraps its errors in a list
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if not isinstance(payload, dict):
        return None
    error = (
        payload.get("errorMessages")
        or payload.get("error")
        or payload.get("errors")
        # A message on its own may be good news
        or ("code" in payload and payload.get("message"))
    )
    if not error:
        return None
    return "; ".join(map(str, error)) if isinstance(error, list) else str(error)


class _KeyBatch(NamedTuple):
    """Container for key batches in Zephyr two-stage fetches."""

    keys: list[str]
    total: int | None
    page: int


def _default_user_agent() -> str:
    """Generate a descriptive User-Agent string for outbound API calls."""
    try:
        version = metadata.version("importobot")
    except metadata.PackageNotFoundError:
        version = "dev"
    return f"importobot-client/{version}"


@runtime_checkable
class APISource(Protocol):
    """Defines the protocol for platform-specific API clients."""

    def fetch_all(
        self, progress_cb: ProgressCallback = ignore_progress
    ) -> Iterator[dict[str, Any]]:
        """Retrieve paginated payloads while reporting progress."""
        ...


class BaseAPIClient:
    """Provides shared functionality for API clients.

    **Retry Behavior**:
        - Maximum retries: 3 attempts per request.
        - Backoff strategy: Exponential with base 2.0.
        - Maximum retry delay: 30 seconds.
        - Respects `Retry-After` headers from the server, up to 5 minutes.
        - Client errors (4xx other than 429) are not retried.

    **Circuit Breaker**:
        - Failure threshold: 5 consecutive failed requests, not counting retries.
        - Half-open timeout: 60 seconds.
        - Resets upon a successful request.

    **Error Handler Hooks**:
        - Custom error handlers can be registered via `set_error_handler()`.
        - Handlers receive error context (URL, attempt, status code, timestamp).
        - Handlers can suppress exceptions by returning `True`.
    """

    _max_retries = 3
    _circuit_breaker_threshold = 5  # Open circuit after 5 consecutive failures
    _circuit_breaker_timeout = 60.0  # Half-open state after 60 seconds

    def __init__(
        self,
        *,
        api_url: str,
        tokens: list[str],
        user: str | None,
        project_name: str | None,
        project_id: int | None,
        max_concurrency: int | None,
        verify_ssl: bool,
    ) -> None:
        """Initialize the BaseAPIClient with API connection parameters."""
        self.api_url = api_url
        self.tokens = tokens
        self.user = user
        self.project_name = project_name
        self.project_id = project_id
        self.max_concurrency = max_concurrency
        self._verify_ssl = verify_ssl
        self._session = requests.Session()
        self._session.verify = verify_ssl
        headers = getattr(self._session, "headers", None)
        if headers and hasattr(headers, "update"):
            headers.clear()
            headers.update(
                {
                    "User-Agent": _default_user_agent(),
                    "Accept": "application/json",
                }
            )
        if not verify_ssl:
            warning_msg = (
                f"TLS certificate verification disabled for API client "
                f"targeting {api_url}. This is insecure and should only be "
                "used in development/testing. Set verify_ssl=True or fix "
                "certificate issues in production."
            )
            # Use Python warnings to ensure visibility even without logger configuration
            # UserWarning is the standard category for security-related user warnings
            warnings.warn(warning_msg, category=UserWarning, stacklevel=2)
            # Also log for those who have logging configured
            logger.warning(
                "TLS certificate verification disabled for client targeting %s",
                api_url,
            )
        self._rate_limiter = RateLimiter(max_calls=100, time_window=60.0)

        # Circuit breaker state
        self._circuit_failure_count = 0
        self._circuit_last_failure_time: float | None = None
        self._circuit_open = False

        # Error handler hook
        self._error_handler: Callable[[dict[str, Any]], bool | None] | None = None
        # Set once the handler accepted that a page is missing from this fetch
        self._error_suppressed = False

    def set_error_handler(
        self, handler: Callable[[dict[str, Any]], bool | None]
    ) -> None:
        """Register a custom error handler.

        The handler receives error context and can optionally suppress exceptions.

        Args:
            handler: Callable receiving `error_info` dictionary with following fields:
                - `url`: The request URL.
                - `status_code`: The HTTP status code.
                - `error`: The error message or payload.
                - `attempt`: The current retry attempt number.
                - `timestamp`: The error timestamp.

        Returns:
            `None` if the exception should be raised, `True` to suppress the exception.

        Example:
            ```python
            from http import HTTPStatus

            def log_and_suppress_503(error_info):
                if error_info['status_code'] == HTTPStatus.SERVICE_UNAVAILABLE:
                    logger.warning("Service unavailable, gracefully degrading")
                    return True  # Suppress exception
                return None  # Let exception propagate

            client.set_error_handler(log_and_suppress_503)
            ```
        """
        self._error_handler = handler

    def _check_circuit_breaker(self) -> None:
        """Check circuit-breaker state and raises exception if circuit is open."""
        if not self._circuit_open:
            return

        # Check if we should transition to half-open state
        if self._circuit_last_failure_time is not None:
            elapsed = time.time() - self._circuit_last_failure_time
            if elapsed >= self._circuit_breaker_timeout:
                # Transition to half-open - allow one probe request
                logger.info(
                    "Circuit breaker entering half-open state after %.1fs timeout",
                    elapsed,
                )
                self._circuit_open = False
                return

        # Circuit is still open - reject request
        raise RuntimeError(
            f"Circuit breaker is open for {self.api_url} after "
            f"{self._circuit_failure_count} consecutive failures. "
            f"Will retry after timeout."
        )

    def _record_failure(self) -> None:
        """Record a failure for circuit breaker tracking."""
        self._circuit_failure_count += 1
        self._circuit_last_failure_time = time.time()

        if self._circuit_failure_count >= self._circuit_breaker_threshold:
            self._circuit_open = True
            logger.warning(
                "Circuit breaker opened for %s after %d failures",
                self.api_url,
                self._circuit_failure_count,
            )

    def _record_success(self) -> None:
        """Record a successful request, which resets the circuit breaker."""
        if self._circuit_failure_count > 0:
            logger.debug(
                "Resetting circuit breaker after successful request (had %d failures)",
                self._circuit_failure_count,
            )
        self._circuit_failure_count = 0
        self._circuit_open = False
        self._circuit_last_failure_time = None

    def _auth_headers(self) -> dict[str, str]:
        """Return the default authorization headers."""
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.tokens:
            headers["Authorization"] = f"Bearer {self.tokens[0]}"
        return headers

    def _compute_retry_delay(
        self, response: requests.Response | None, attempt: int
    ) -> float:
        """Determine retry delay using Retry-After header or exponential backoff.

        Args:
            response: HTTP response (or `None` if request failed before response).
            attempt: The current retry attempt number.

        Returns:
            The delay in seconds before the next retry.
        """
        # Not a truth test: requests treats every 4xx and 5xx response as false.
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    value = float(retry_after)
                    if value >= 0:
                        return min(value, MAX_RETRY_AFTER_SECONDS)
                except ValueError:
                    logger.debug("Invalid Retry-After header %s", retry_after)
        return float(min(BACKOFF_BASE**attempt, MAX_RETRY_DELAY_SECONDS))

    def _sleep(self, seconds: float) -> None:
        """Pauses execution for the specified number of seconds.

        Args:
            seconds: The number of seconds to sleep.
        """
        time.sleep(seconds)

    def _project_value(self) -> str | int | None:
        """Return the preferred project identifier."""
        if self.project_name:
            return self.project_name
        if self.project_id is not None:
            return str(self.project_id)
        return None

    def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> requests.Response:
        """Perform HTTP request with retry, circuit breaker, and error handling."""
        shown_url = readable_url(url)
        # Check circuit breaker before attempting request
        self._check_circuit_breaker()

        error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            response: requests.Response | None = None
            try:
                response = self._dispatch_request(
                    method, url, params=params, headers=headers or {}, json=json
                )
            except requests.RequestException as err:
                error = err
            else:
                status = response.status_code
                if status < HTTPStatus.BAD_REQUEST:
                    self._record_success()
                    return response

                if status == HTTPStatus.TOO_MANY_REQUESTS:
                    error = RuntimeError(f"Exceeded retry budget for {shown_url}")
                elif self._error_is_suppressed(response, url, attempt):
                    self._error_suppressed = True
                    return self._create_empty_response()
                else:
                    error = RuntimeError(
                        f"Request to {shown_url} failed with HTTP {status}"
                    )
                    # The same request would be rejected again
                    if status < HTTPStatus.INTERNAL_SERVER_ERROR:
                        break

            if attempt < self._max_retries:
                delay = self._compute_retry_delay(response, attempt)
                logger.warning(
                    "Request to %s failed (attempt %s/%s): %s; retrying in %.2fs",
                    shown_url,
                    attempt + 1,
                    self._max_retries + 1,
                    error if response is None else f"HTTP {response.status_code}",
                    delay,
                )
                self._sleep(delay)

        # One request counts as one failure, however often it was retried
        self._record_failure()
        raise error or RuntimeError(f"Request to {shown_url} failed")

    def _request_json(self, method: str, url: str, **options: Any) -> Any:
        """Perform a request and return the decoded JSON body."""
        response = self._request(method, url, **options)
        try:
            return response.json()
        except ValueError as error:
            content_type = response.headers.get("Content-Type", "no content type")
            raise APIResponseError(
                f"{readable_url(url)} did not return JSON (HTTP "
                f"{response.status_code}, {content_type}). "
                "Check the API URL and the credentials."
            ) from error

    def _require_results(self, payload: Any, field: str, *, found: bool) -> None:
        """Raise unless the results were found, giving the server's own reason.

        Args:
            payload: Decoded answer.
            field: Name of the list the results are expected in.
            found: Whether the answer holds results, even if there are none.
        """
        if found or self._error_suppressed:
            return
        url = readable_url(self.api_url)
        error = reported_error(payload)
        if error is None:
            raise APIResponseError(
                f"{url} returned no '{field}' list. Check that the API URL is the "
                "endpoint that lists the tests."
            )
        raise APIResponseError(f"{url} reported an error: {self._mask_tokens(error)}")

    def _mask_tokens(self, text: str) -> str:
        """Remove credentials that a server repeats in its error messages."""
        for token in filter(None, self.tokens):
            text = text.replace(token, "***")
        return text

    def _require_complete(self, arrived: int, total: Any, kind: str) -> None:
        """Raise if the server reported more items than it delivered.

        Saving the part that arrived would look like the whole project.
        """
        if self._error_suppressed or not isinstance(total, int) or arrived >= total:
            return
        raise APIResponseError(
            f"{readable_url(self.api_url)} reported {total} {kind} but only {arrived} "
            "arrived. Nothing was kept; run the fetch again, and check the server's "
            "paging if it keeps happening."
        )

    def _error_is_suppressed(
        self, response: requests.Response, url: str, attempt: int
    ) -> bool:
        """Report an HTTP error to the registered handler, if any.

        Returns `True` if the handler asked to continue with an empty response.
        """
        if self._error_handler is None:
            return False
        return (
            self._error_handler(
                {
                    "url": url,
                    "status_code": response.status_code,
                    "error": response.text,
                    "attempt": attempt,
                    "timestamp": time.time(),
                }
            )
            is True
        )

    def _create_empty_response(self) -> requests.Response:
        """Create an empty response object to facilitate graceful degradation."""

        class EmptyResponse:
            status_code = 0  # Non-standard: indicates suppressed/empty response
            headers: ClassVar[dict[str, str]] = {}

            def json(self) -> dict[str, Any]:
                return {}

        return EmptyResponse()  # type: ignore

    def _dispatch_request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None,
        headers: dict[str, str],
        json: dict[str, Any] | None,
    ) -> requests.Response:
        """Dispatch the HTTP request using the underlying session."""
        method = method.upper()
        if method not in ("GET", "POST"):
            raise ValueError(f'Unsupported HTTP method "{method}"')

        for _ in range(MAX_REDIRECTS + 1):
            self._rate_limiter.acquire()
            options: dict[str, Any] = {
                "headers": headers,
                "timeout": REQUEST_TIMEOUT_SECONDS,
                "verify": self._verify_ssl,
                "allow_redirects": False,
            }
            if method == "GET":
                response = self._session.get(url, params=params or {}, **options)
            else:
                response = self._session.post(url, json=json or {}, **options)

            location = response.headers.get("Location")
            if response.status_code not in _REDIRECT_STATUSES or not location:
                return response
            url, params = self._same_server_redirect(url, location), None
        raise RuntimeError(f"Too many redirects from {self.api_url}")

    @staticmethod
    def _same_server_redirect(url: str, location: str) -> str:
        """Return the redirect target, refusing one on another server.

        ``requests`` drops the Authorization header when the host changes, but
        not custom token headers or tokens sent in the request body.
        """
        target = urljoin(url, location)
        source, destination = urlparse(url), urlparse(target)
        same_host = source.hostname == destination.hostname
        upgraded = (source.scheme, destination.scheme) == ("http", "https")
        if same_host and (upgraded or source[:2] == destination[:2]):
            return target
        raise RuntimeError(
            f"{url} redirects to another server ({destination.netloc}). Credentials "
            "were not sent there; use that address as the API URL if it is correct."
        )


__all__ = [
    "BACKOFF_BASE",
    "MAX_RETRY_AFTER_SECONDS",
    "MAX_RETRY_DELAY_SECONDS",
    "APIResponseError",
    "APISource",
    "BaseAPIClient",
    "ProgressCallback",
    "_KeyBatch",
    "_default_user_agent",
    "ignore_progress",
    "readable_url",
    "reported_error",
    "row_identities",
]
