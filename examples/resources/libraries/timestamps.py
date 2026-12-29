"""Utilities for timestamp comparison in test suites.

Used in the ``touch.robot`` test suite to compare ``stat`` and ``date``.

``date``: date +"%Y-%m-%d %H:%M:%S.%N %z"
``stat``: stat -c %x ${filename}
"""

from datetime import datetime


def convert_timestamp(timestamp):
    """Convert "2025-01-31 10:20:30.123456789 +0100" to a time in UTC.

    The nanoseconds, which some devices omit, are dropped. A time without an
    offset is taken as UTC.
    """
    day, clock, *offset = timestamp.split()
    text = f"{day} {clock.split('.')[0]} {offset[0] if offset else '+0000'}"
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S %z")


def compare_timestamps(ts1, ts2, drift):
    """Compare two timestamps and ensure the difference does not exceed drift.

    Args:
        ts1 (str): timestamp one.
        ts2 (str): timestamp two.
        drift (int, str): max difference between ts1 and ts2.

    Returns:
        None (implicit), or raises a ValueError.
    """
    ts1_fmt = convert_timestamp(ts1)
    ts2_fmt = convert_timestamp(ts2)
    time_diff = abs(ts1_fmt - ts2_fmt).total_seconds()
    exception_msg = f"{drift} between {ts1} and {ts2} exceeded"
    # typecast to float due to total_seconds() returning
    # a float
    if time_diff > float(drift):
        raise ValueError(exception_msg)
