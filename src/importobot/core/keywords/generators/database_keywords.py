"""Database keyword generation for Robot Framework."""

import re
from typing import Any
from urllib.parse import unquote

from importobot import exceptions
from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.step_meaning import (
    Count,
    Polarity,
    read_check,
    read_count,
    refused_step,
    unconverted_step,
)
from importobot.core.keywords.step_values import labelled_value
from importobot.utils.step_comments import generate_step_comments
from importobot.utils.step_processing import extract_step_information

# A statement ends at a semicolon, at the next label on its own line or at the end
_SQL_END = r"(?=;?\s*(?:\n\s*[A-Za-z_][\w ]*:|$))"
_LABELLED_SQL = re.compile(
    rf"\b(?:sql|query|statement):\s*(.+?){_SQL_END}", re.IGNORECASE | re.DOTALL
)
_SQL_STATEMENT = re.compile(
    rf"\b((?:SELECT|INSERT|UPDATE|DELETE)\s.+?){_SQL_END}", re.IGNORECASE | re.DOTALL
)
# Strict enough not to match English such as "select an item"
_CLEARLY_SQL = re.compile(
    r"\b(?:sql|query):|^\s*(?:SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s.+\sSET"
    r"|DELETE\s+FROM)\s",
    re.IGNORECASE | re.DOTALL,
)
_CONNECTION_FIELDS = (
    ("db_module", ("module", "driver")),
    ("db_name", ("database", "db ?name", "db")),
    ("db_user", ("user ?name", "user")),
    ("db_password", ("password", "pass")),
    ("db_host", ("host", "server")),
    ("db_port", ("port",)),
)
_CONNECTION_URL = re.compile(
    r"\b(?!https?:)(?P<scheme>[a-z][a-z0-9]*)(?:\+\w+)?://"
    r"(?:(?P<db_user>[^\s:/@]+)(?::(?P<db_password>[^\s/@]*))?@)?"
    r"(?P<db_host>[\w.-]+)?(?::(?P<db_port>\d+))?/(?P<db_name>[^\s?,;]+)",
    re.IGNORECASE,
)
_URL_MODULES = {
    "mssql": "pymssql",
    "mysql": "pymysql",
    "oracle": "oracledb",
    "postgres": "psycopg2",
    "postgresql": "psycopg2",
    "sqlite": "sqlite3",
}
# Only the URL's own separators: decoding a line break or "$" would let the value
# change the generated suite
_ENCODED_SEPARATOR = re.compile(r"%(?:2F|3A|3F|40)", re.IGNORECASE)


def _url_values(text: str) -> dict[str, str]:
    """Return the connection arguments held in a database URL."""
    match = _CONNECTION_URL.search(text)
    if not match:
        return {}
    values = {
        name: _ENCODED_SEPARATOR.sub(lambda part: unquote(part.group()), value)
        for name, value in match.groupdict().items()
        if value
    }
    module = _URL_MODULES.get(values.pop("scheme").lower())
    return {**values, "db_module": module} if module else values


def find_sql(text: str) -> str:
    """Return the SQL statement in the text after checking it."""
    match = _LABELLED_SQL.search(text) or _SQL_STATEMENT.search(text)
    return _validate_sql_query(match.group(1).strip()) if match else ""


def contains_sql(text: str) -> bool:
    """Tell SQL from text that only uses the same words."""
    return bool(_CLEARLY_SQL.search(text))


def _sanitize_identifier(name: str, default_value: str) -> str:
    """Allow only safe characters in SQL identifiers to avoid injection."""
    cleaned = re.sub(r"[^A-Za-z0-9_.]+", "", name)
    return cleaned or default_value


def _validate_sql_query(sql: str) -> str:
    """Validate SQL query for dangerous patterns.

    Args:
        sql: SQL query to validate

    Returns:
        Validated SQL query

    Raises:
        ValidationError: If dangerous SQL patterns detected

    Note:
        This validation provides defense-in-depth for test automation code.
        Robot Framework's DatabaseLibrary should be configured with
        appropriate database user permissions as primary security control.
    """
    # Dangerous SQL patterns that could indicate injection attempts
    dangerous_patterns = [
        (
            r";.*(?:DROP|DELETE|UPDATE|INSERT|CREATE|ALTER|TRUNCATE)",
            "Chained SQL commands",
        ),
        (r"--", "SQL line comments"),
        (r"/\*.*\*/", "SQL block comments"),
        (r"UNION\s+SELECT", "UNION-based injection"),
        (r"\bexec\s*\(", "Stored procedure execution"),
        (r"\bxp_", "Extended stored procedures"),
        (r"\bsp_", "System stored procedures"),
        (r";.*shutdown", "Shutdown commands"),
    ]

    for pattern, description in dangerous_patterns:
        if re.search(pattern, sql, re.IGNORECASE):
            message = (
                "Potentially dangerous SQL pattern detected: "
                f"{description}. Pattern: {pattern}."
            )
            raise exceptions.ValidationError(message)

    return sql


class DatabaseKeywordGenerator(BaseKeywordGenerator):
    """Generate database-related Robot Framework keywords."""

    def generate_connect_keyword(self, test_data: str) -> str:
        """Generate database connection keyword."""
        # Named, because a missing value would shift the ones after it
        from_url = _url_values(test_data)
        args = [
            f"{argument}={value}"
            for argument, labels in _CONNECTION_FIELDS
            if (value := from_url.get(argument) or labelled_value(test_data, *labels))
        ]
        return "    ".join(["Connect To Database", *(args or ["db_name=${DB_NAME}"])])

    def generate_query_keyword(self, test_data: str) -> str:
        """Generate database query keyword."""
        sql = find_sql(test_data) or "${SQL}"
        return f"Execute Sql String    {sql}"

    def generate_modify_keyword(self, test_data: str) -> str:
        """Generate database modification keyword."""
        return self.generate_query_keyword(test_data)

    def generate_row_count_keyword(
        self, test_data: str, expected: str = "", description: str = ""
    ) -> str:
        """Generate database row count verification keyword."""
        sql = find_sql(test_data)
        table = labelled_value(test_data, "table", "from")
        source = _sanitize_identifier(table.split()[0], "${TABLE}") if table else ""
        source = source or "${TABLE}"
        stated = labelled_value(test_data, "count", "rows?", "records?")
        count = read_count(expected) or read_count(stated)
        outcome = read_check(expected)
        if not count and outcome.is_negative and outcome.kind in ("exist", "present"):
            count = Count("==", "0")
        elif not count and outcome.polarity is not Polarity.POSITIVE:
            return unconverted_step(description, expected)
        if count and not count.operator:
            return unconverted_step(description, expected, test_data)
        if count:
            statement = sql or f"SELECT * FROM {source}"  # nosec B608
            condition = f"{count.operator}    {count.number}"
            return f"Check Row Count    {statement}    {condition}"
        return f"Query    {sql or f'SELECT COUNT(*) FROM {source}'}"  # nosec B608

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for a database-related step."""
        lines = []

        # Add traceability comments
        lines.extend(generate_step_comments(step))

        # Extract step information for keyword generation
        description, test_data, _ = extract_step_information(step)

        # Generate Robot keyword based on step content
        combined = f"{description} {test_data}".lower()

        refusal = refused_step(description, test_data, negatable=False)
        if refusal:
            keyword = refusal
        elif "connect" in combined or "database" in combined:
            keyword = self.generate_connect_keyword(test_data)
        elif "query" in combined or "select" in combined:
            keyword = self.generate_query_keyword(test_data)
        elif "disconnect" in combined:
            keyword = "Disconnect From Database"
        elif "modify" in combined or "update" in combined or "insert" in combined:
            keyword = self.generate_modify_keyword(test_data)
        elif "count" in combined or "row" in combined:
            keyword = self.generate_row_count_keyword(test_data)
        else:
            keyword = unconverted_step(description, test_data)

        lines.append(keyword)
        return lines
