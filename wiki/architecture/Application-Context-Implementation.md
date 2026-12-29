# Application Context Implementation Guide

This guide shows how to use the application context adopted in [ADR-0004](ADR-0004-application-context-pattern.md). The code is in `src/importobot/context.py`.

## What it holds

Each thread has its own `ApplicationContext` with two services, created on first use:

- `performance_cache`
- `telemetry_client`, which is the global client when telemetry is set up

Everything else is shared by the whole process, in particular the blueprint templates and the field schemas. Do not configure different templates in two threads.

## Use a service

```python
from importobot.context import get_context

cache = get_context().performance_cache
```

`get_context()` creates a context if the thread has none.

## Work in a separate context

```python
from importobot.context import ApplicationContext, get_context

with ApplicationContext() as context:
    assert get_context() is context
    cache = context.performance_cache
```

The block makes the new context the active one. When it ends, also through an exception, the new context is emptied and the previous one is active again. Blocks can be nested.

## Clean up in threads

A thread in a pool lives on after a job, and so does its context. Use a `with` block as above, or clear it:

```python
from importobot.context import clear_context, get_context

def run_worker(text: str) -> str:
    try:
        return get_context().performance_cache.get_cached_string_lower(text)
    finally:
        clear_context()
```

`cleanup_stale_contexts()` removes the contexts of threads that have ended. `IMPORTOBOT_CONTEXT_CLEANUP_INTERVAL` (seconds, off by default) does that automatically. A warning is logged when more than `IMPORTOBOT_CONTEXT_MAX_SIZE` contexts exist (100 by default).

## Tests

```python
import pytest
from importobot.context import clear_context

@pytest.fixture(autouse=True)
def clean_context():
    clear_context()
    yield
    clear_context()
```

The services are read-only properties. To replace one, set the private attribute with `monkeypatch.setattr(context, "_performance_cache", fake)`.

## Size limits

- **Schemas**: `IMPORTOBOT_MAX_SCHEMA_BYTES`, 1 MB by default.
- **Templates**: `IMPORTOBOT_MAX_TEMPLATE_BYTES`, 2 MB by default.
- **Detection cache entries**: `IMPORTOBOT_MAX_CACHE_CONTENT_BYTES`, 50 KB by default. Larger payloads are detected again each time, which `rejected_large_content` in the cache statistics counts.
