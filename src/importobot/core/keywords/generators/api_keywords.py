"""API keyword generation for Robot Framework."""

import json
import re
from typing import Any

from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.step_meaning import (
    refused_step,
    unconverted_step,
)
from importobot.core.keywords.step_values import labelled_value, plain_value
from importobot.utils.step_processing import extract_step_information
from importobot.utils.validation import mark_imported_text, unmark_imported_text

_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
_METHOD = re.compile(rf"\b({'|'.join(_METHODS)})\b", re.IGNORECASE)
_REQUEST_LINE = re.compile(rf"\b({'|'.join(_METHODS)})\s+((?:/|https?://)\S*)")
_STATUS = re.compile(r"\b(?:status|code)\b\D{0,20}?(\d{3})\b|\b([1-5]\d\d)\b", re.I)
# Status Should Be compares to one status: "not 500" and "below 400" need another check
_NOT_EXACTLY = re.compile(
    r"(?:\bnot|n['\u2019]t|!=|\bother\s+than|[<>]=?|\b(?:below|under|above|over|than))"
    r"(?:\s+(?:be|equal|return))?\s*$",
    re.IGNORECASE,
)
_BODY = re.compile(r"\b(?:data|payload|body)\s*:\s*", re.IGNORECASE)
# Where a body ends that is not JSON. Other labels are part of it: "name: Bob, age: 3"
_AFTER_BODY = re.compile(
    r"\s*[,;\n]\s*(?:method|type|url|endpoint|path|session|alias|headers?|status"
    r"|expected|params|timeout|auth)\s*:",
    re.IGNORECASE,
)


def _find_body(text: str) -> str:
    """Return the request body in the text without the fields after it."""
    label = _BODY.search(text)
    if not label:
        return ""
    body = text[label.end() :].strip()
    if body.startswith(("{", "[")):
        plain = unmark_imported_text(body)
        try:
            _, end = json.JSONDecoder().raw_decode(plain)
        except ValueError:
            closing = "}" if body.startswith("{") else "]"
            return body[: body.rfind(closing) + 1] or body
        return mark_imported_text(plain[:end])
    return _AFTER_BODY.split(body, maxsplit=1)[0]


class APIKeywordGenerator(BaseKeywordGenerator):
    """Generate API/HTTP-related Robot Framework keywords."""

    def generate_request_keyword(self, test_data: str, description: str = "") -> str:
        """Generate API request keyword."""
        line = _REQUEST_LINE.search(test_data)
        named = labelled_value(test_data, "method", "type")
        spoken = _METHOD.search(description)
        method = (
            (line.group(1) if line else "")
            or (named.split()[0] if named else "")
            or (spoken.group(1) if spoken else "GET")
        ).upper()
        if method not in _METHODS:
            return f"Fail    Unsupported HTTP method: {method}"

        url = line.group(2).rstrip(",") if line else ""
        if not url:
            url = labelled_value(test_data, "url", "endpoint", "path")
        if not url and plain_value(test_data).startswith(("/", "http")):
            url = plain_value(test_data)
        session = labelled_value(test_data, "session", "alias") or "default_session"
        data = _find_body(test_data)
        arguments = [session, url or "${URL}", *([f"data={data}"] if data else [])]
        return "    ".join([f"{method} On Session", *arguments])

    def generate_session_keyword(self, test_data: str) -> str:
        """Generate API session keyword."""
        alias = (
            self._extract_pattern(test_data, r"(?:alias|name):\s*([^,\s]+)")
            or "default_session"
        )
        url = self._extract_pattern(test_data, r"(?:url|base.*url):\s*([^,\s]+)")

        if url:
            return f"Create Session    {alias}    {url}"
        # Create Session requires both alias and URL
        return f"Create Session    {alias}    ${{API_BASE_URL}}"

    def generate_response_keyword(
        self, test_data: str, expected: str = "", description: str = ""
    ) -> str:
        """Generate API response verification keyword."""
        status = _STATUS.search(test_data) or _STATUS.search(expected)
        if status:
            before = status.string[: status.start(status.lastindex or 0)]
            if _NOT_EXACTLY.search(before):
                return unconverted_step(description, expected, test_data)
            return f"Status Should Be    {status.group(1) or status.group(2)}"
        return "Request Should Be Successful"

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for an API-related step."""
        lines = []

        # Add standard step header comments
        lines.extend(self._generate_step_header_comments(step))

        # Extract step information for keyword generation
        description, test_data, _ = extract_step_information(step)

        # Generate Robot keyword based on step content
        combined = f"{description} {test_data}".lower()

        refusal = refused_step(description, test_data, negatable=False)
        if refusal:
            keyword = refusal
        elif "session" in combined or "create" in combined:
            keyword = self.generate_session_keyword(test_data)
        elif (
            "request" in combined
            or "post" in combined
            or "get" in combined
            or "put" in combined
            or "delete" in combined
        ):
            keyword = self.generate_request_keyword(test_data)
        elif "response" in combined or "status" in combined:
            keyword = self.generate_response_keyword(test_data)
        else:
            keyword = unconverted_step(description, test_data)

        lines.append(keyword)
        return lines

    def _extract_pattern(self, text: str, pattern: str) -> str:
        """Extract pattern from text."""
        match = re.search(pattern, text, re.IGNORECASE)
        return match.group(1) if match else ""
