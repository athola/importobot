# Blueprint Learning Pipeline

Importobot analyzes existing Robot Framework suites to ensure that new conversions remain consistent with established patterns. The learning subsystem, located in `importobot.core.templates.blueprints.registry`, comprises three collaborating stores:

-   **TemplateRegistry**: An in-memory map of template keys to sanitized `SandboxedTemplate` objects. Keys are normalized variants of the original file stem (e.g., `foo`, `Foo`, `foo_bar`).
-   **KnowledgeBase**: A categorized store of `StepPattern` instances, keyed by location (`cli`, `target`, `host`) and command tokens.
-   **ResourceImports**: A list of resource references discovered during template parsing, used to generate deterministic `Resource` statements in the final suites.

## Processing Stages

1.  **Ingestion**:
    -   `configure_template_sources` clears all registries, resolves user-supplied paths (supporting `NAME=path` overrides), enforces CWD confinement, and imposes file-count and file-size limits (`MAX_TEMPLATE_FILES`, `MAX_TEMPLATE_FILE_SIZE_BYTES`).
    -   `_ingest_source_file` normalizes line endings, strips BOMs, and rejects binary samples. Resources follow the same sanitization path. Python helpers beside the templates are allowed, but nothing is learned from them.
2.  **Pattern Extraction**:
    -   `_learn_from_template` iterates through Robot blocks beginning with `Switch Connection`, isolates the command token from subsequent `Write` or `Execute Command` statements, and generates a placeholder-aware `StepPattern`.
3.  **Knowledge Base Refresh**:
    -   Cleaned templates are registered under every derived key, patterns are stored in the knowledge base, and resource imports are deduplicated via `_format_resource_reference` to ensure stable relative paths when the blueprint directory is moved.
4.  **Conversion**:
    -   When the converter encounters a JSON step, it calls `find_step_pattern`. The knowledge base returns the best match for the command token, using generic patterns as a secondary option if requested. The sequencer then emits the stored line skeleton with context-specific substitutions. If no pattern is found, Importobot uses the deterministic renderer as a default.

The pipeline is intentionally stateless between invocations; callers should initialize templates once at the start of the process. Repeated calls to `configure_template_sources` are supported (they rebuild the registry) but incur a proportional ingestion cost.

## Error Handling

-   Unreadable templates or resources raise a `TemplateIngestionError`, and a file found in a directory is skipped with a warning. A path that you name yourself stops the run. Tests cover unreadable files, symlinks, oversized payloads, and directory traversal attempts.
-   Templates and resources with disallowed content (placeholders, inline `Evaluate`, etc.) trigger a `TemplateIngestionError` and do not corrupt the registry.
-   A path given to `--robot-template` that cannot be used, or a directory without a usable template, ends the run with an error. Suites that no template matches are converted by the default renderers.

## Troubleshooting

-   Run Importobot with `--robot-template` to load custom suites and check the logs for warnings about skipped files.
-   Ensure that helper Python modules compile cleanly and expose Robot-friendly keywords.
-   Use the performance benchmarks (`make perf-test`) to verify that lazy-loading improvements remain effective after template changes.

## Testing Strategy

-   Property-based tests (`tests/generative/test_blueprint_learning_generative.py`) generate Robot templates with varied encodings, placeholders, and command shapes to ensure that ingestion, sanitization, and pattern learning remain resilient.
-   Unit tests in `tests/unit/templates/test_blueprint_registry.py` validate security and robustness measures (e.g., size limits, traversal prevention, BOM stripping, unreadable files, disallowed placeholders).
-   Integration tests (`tests/integration/test_cli_task_blueprint.py`, `test_cli_task_cross_template.py`) verify that learned patterns correctly influence end-to-end conversions.
