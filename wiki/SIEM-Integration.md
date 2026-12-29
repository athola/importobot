# SIEM Integration Guide

`importobot_enterprise.siem` passes security events from your code to the connectors you register. It does not ship a connector for any product: you write one, usually a single method. Importobot does not send events by itself either. Your code decides what to report.

## What is included

- **`SIEMManager`** adds an event type and a UTC timestamp to each event and hands it to every connector. If one connector fails, the error is logged and the others still receive the event.
- **`BaseSIEMConnector`** is the protocol a connector follows: one method, `send_event(event)`.
- **`LoggingSplunkSink`** and **`LoggingElasticSink`** write events to the local log and make no network calls. Use them to try out the wiring. `SplunkHECConnector` and `ElasticConnector` are old names for the same two classes and will be removed in 0.2.0.

There is no Microsoft Sentinel class, no queue and no retry. Delivery happens inside `emit_security_event`, so a slow connector slows its caller.

## Writing a connector

This example posts to a Splunk HTTP Event Collector:

```python
import os
from typing import Any

import requests

from importobot.security import SecureString
from importobot_enterprise.siem import SIEMManager


class SplunkConnector:
    """Send events to a Splunk HTTP Event Collector."""

    def __init__(self, url: str, token: SecureString) -> None:
        self.url = url
        self.token = token

    def send_event(self, event: dict[str, Any]) -> None:
        response = requests.post(
            f"{self.url}/services/collector/event",
            headers={"Authorization": f"Splunk {self.token.value}"},
            json={"event": event, "sourcetype": "importobot"},
            timeout=10,
        )
        response.raise_for_status()


siem = SIEMManager()
siem.add_connector(
    SplunkConnector(
        os.environ["SPLUNK_URL"], SecureString(os.environ["SPLUNK_HEC_TOKEN"])
    )
)
```

`raise_for_status()` matters: without it, a rejected event looks delivered.

## Sending events

Report what the template scanner finds before you convert:

```python
from importobot.security import TemplateSecurityScanner

report = TemplateSecurityScanner().scan_template_file("templates/login.robot")
for issue in report.issues:
    siem.emit_security_event(
        "template_issue",
        {"file": "templates/login.robot", "severity": issue.severity},
    )
```

Send the location and severity of a finding, not the text that triggered it, because that text may be the secret.

## Checklist

- Send a test event and confirm that it arrives in the SIEM. A successful call alone proves nothing with the logging sinks.
- Watch the Importobot log for `SIEM connector ... failed to deliver`. Failed events are not sent again.
- Keep tokens in environment variables or a secret store.
