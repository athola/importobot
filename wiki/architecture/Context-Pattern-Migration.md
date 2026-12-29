# Context Pattern Migration Guide

This guide shows how to move a module-level singleton into the application context. Read the [Application Context Implementation Guide](Application-Context-Implementation.md) first.

1.  Find the global: a module variable that a `get_*` helper fills on first use.
2.  Add a property for it to `ApplicationContext`, and clear it in `reset()`.
3.  Let the helper read the context:

    ```diff
    -_performance_cache: PerformanceCache | None = None
    -
    -def get_performance_cache() -> PerformanceCache:
    -    global _performance_cache
    -    if _performance_cache is None:
    -        _performance_cache = PerformanceCache()
    -    return _performance_cache
    +def get_performance_cache(
    +    context: ApplicationContext | None = None,
    +) -> PerformanceCache:
    +    return (context or get_context()).performance_cache
    ```

4.  Clear the context where a pooled thread finishes its job.
5.  In tests, pass a new `ApplicationContext()` instead of patching the module.
6.  Delete the global.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `AttributeError: 'ApplicationContext' object has no attribute ...` | The service has no property. | Add one to `ApplicationContext`. |
| `AttributeError` when a test assigns a service | The services are read-only. | Set the private attribute with `monkeypatch`. |
| State leaks between tests | The context is not cleared. | Add the fixture from the implementation guide. |
| A thread uses old services | The pooled thread keeps its context. | Call `clear_context()` in `finally`. |
