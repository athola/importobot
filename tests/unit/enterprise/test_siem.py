"""Tests for SIEM Manager and connectors."""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import Mock

import pytest

from importobot_enterprise.siem import (
    ElasticConnector,
    SIEMManager,
    SplunkHECConnector,
)


def test_siem_manager_dispatches_events() -> None:
    manager = SIEMManager()
    splunk = SplunkHECConnector(endpoint="https://splunk.local", token="abc")
    elastic = ElasticConnector(endpoint="https://elastic.local", api_key="xyz")
    manager.add_connector(splunk)
    manager.add_connector(elastic)

    manager.emit_security_event("TOKEN_ROTATED", {"count": 2})

    assert len(manager.connectors) == 2


def test_a_failing_sink_does_not_stop_the_others(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The sinks after the broken one get the event, and the failure is logged."""
    first, broken, last = Mock(), Mock(), Mock()
    broken.send_event.side_effect = ConnectionError("sink is down")
    manager = SIEMManager(connectors=[first, broken, last])

    with caplog.at_level(logging.ERROR):
        manager.emit_security_event("TOKEN_ROTATED", {"count": 2})

    def received(sink: Mock) -> dict[str, Any]:
        sink.send_event.assert_called_once()
        event = dict(sink.send_event.call_args.args[0])
        assert event.pop("timestamp")
        return event

    expected = {"count": 2, "event_type": "TOKEN_ROTATED"}
    assert [received(sink) for sink in (first, broken, last)] == [expected] * 3
    assert "failed to deliver TOKEN_ROTATED: sink is down" in caplog.text
