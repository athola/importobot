"""Shared query filtering utilities for medallion layers."""

from datetime import datetime
from typing import Any

from importobot.medallion.interfaces.data_models import LayerMetadata, LayerQuery


def as_local_time(moment: datetime) -> datetime:
    """Return a time that can be compared with any other one.

    Records are stamped with naive local time by default, while callers and
    imported files may use offsets. Python refuses to compare the two kinds.
    """
    if moment.tzinfo is None:
        return moment
    return moment.astimezone().replace(tzinfo=None)


def matches_field_filters(record: dict[str, Any], query: LayerQuery) -> bool:
    """Check that a record has every field value the query asks for."""
    return all(
        key in record and record[key] == expected
        for key, expected in query.filters.items()
    )


def matches_query_filters(
    data_id: str, metadata: LayerMetadata, query: LayerQuery
) -> bool:
    """Check if data matches query filters.

    Args:
        data_id: Identifier for the data
        metadata: Data metadata to check
        query: Query with filter criteria

    Returns:
        True if data matches all query filters
    """
    # Apply ID filter
    if query.data_ids and data_id not in query.data_ids:
        return False

    # Apply format type filter
    if query.format_types and metadata.format_type not in query.format_types:
        return False

    # Apply date range filter
    if query.date_range:
        start_date, end_date = map(as_local_time, query.date_range)
        if not start_date <= as_local_time(metadata.ingestion_timestamp) <= end_date:
            return False

    return True
