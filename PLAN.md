# Importobot Project Plan

Roadmap of upcoming features, parked items, and ideas requiring proof-of-concept development.
Shipped work is recorded in [CHANGELOG.md](CHANGELOG.md).

## Roadmap

### Q4 2025 — what we're working on

**Template learning improvements**: The current template system works well for basic patterns, but we need to handle more complex Robot Framework constructs like conditional logic (`IF/ELSE`), loops (`FOR`), and custom keyword usage. We have 2 customer Robot suites that use these patterns heavily.

**Schema integration**: The schema parser works, but it's a separate step from the conversion pipeline. We want to automatically apply organization-specific field mappings without requiring users to remember the `--input-schema` flag every time.

**Performance**: Template ingestion takes ~50ms per file, which becomes noticeable with 50+ template directories. We need to optimize the pattern matching algorithm and add better caching.

**MongoDB Library Modernization**: Replace the inadequate `robot-mongodb-library` with a proper Robot Framework-compatible MongoDB library. The current library causes warnings and provides standalone functions instead of proper keywords. GitHub issue #82 tracks this work.

**Specific customer requests**:
- Company A wants to convert TestRail custom fields that don't follow standard naming
- Company B needs better handling of TestLink test suite hierarchies
- Company C has Zephyr exports with embedded HTML that needs sanitization

### Q4 2025 – Q1 2026 — queued next
- REST surface for CI/CD. Request for a service wrapper instead of shell access, so prototype it once parsers are integrated.
- Plugin architecture research. The goal is to let us snap in new source formats without rewriting the core converter. Need to prove abstraction on a format other than Zephyr.
- Quality reporting. Lightweight analytics (success/error counts, skipped fields) so operations teams can spot regressions without perusing logs.

- TODO: Refactor `src/importobot/core/templates/blueprints/cli_builder.py` into smaller helper modules
  - Explore table-driven rendering / class-based builders after current release

### Later — stays on the backlog until we learn more
- Converters targeting frameworks beyond Robot Framework.
- ML-assisted suggestions that propose tag/step tweaks automatically.
- Cloud-hosted Importobot for customers who do not want to run the CLI themselves.

## Storage Backend Strategy

Only local filesystem backend has support with the current implementation. The abstractions for S3/Azure/GCP are in place but unimplemented; the code paths are exercised through unit tests with mocks such that cloud SDKs can later be added without rewriting callers.

Initial priority is S3 because one implementation covers several lookalike providers (AWS, MinIO, Wasabi, Backblaze, DigitalOcean Spaces) by swapping the endpoint URL. Azure and GCP remain queued until live deployments require them to move up in priority.

Configuration will follow the same pattern across providers:

```python
config = {
    "backend_type": "s3",
    "bucket_name": "my-medallion-data",
    "endpoint_url": "https://s3.wasabisys.com",  # Optional override
    "region_name": "us-east-1",
}
```

### Implementation Roadmap

**Phase 1: S3 backend (next up once roadmap items above land)**
- Implement `S3StorageBackend` with boto3, starting with upload/download/listing.
- Keep the optional dependency small: `pip install importobot[aws]` should bring in everything required.
- Make endpoint overrides first-class so the same code runs against MinIO and friends.

**Phase 2: Azure and GCP (i.e. when adopters request these to be added)**
- Mirror the same interface with `azure-storage-blob` and `google-cloud-storage`.
- Ship as optional extras (`importobot[azure]`, `importobot[gcp]`) to avoid inflating the base install.

**Phase 3: Nice-to-haves**
- Benchmark alternatives such as `obstore` if we hit performance walls.
- Revisit a generic fsspec shim only if external tooling needs it.

### Security & Best Practices

No backend ships without story-for-story coverage of authentication and encryption. For S3 that means IAM roles first, access keys only when necessary. Azure and GCP equivalents (Managed Identity, service accounts) will follow the same pattern. All traffic remains HTTPS and server-side encryption stays on by default; customer-managed keys will be required by enterprise users, so each backend needs a way to plug them in.

## Medallion Architecture Implementation

### Overview
Decision was made to layer Databricks-style Bronze → Silver → Gold design onto Importobot so that raw exports, curated models, and final Robot suites each have their own guardrails. This pipeline will quickly identify where and why data gets stuck.

### Implementation Roadmap

#### MR 1: Foundation & Bronze Layer (Core Infrastructure) [COMPLETED]
**Scope**: Establish Medallion foundation and implement Bronze layer for raw data ingestion

**Completed Tasks:**
- **Data Models & Interfaces** (`src/importobot/medallion/`)
  - Created `DataLayer` interface and `BronzeLayer`, `SilverLayer`, `GoldLayer` classes
  - Implemented `LayerMetadata` for lineage tracking (source, timestamp, version)
  - Added `DataQualityMetrics` for validation scoring across layers

- **Bronze Layer Implementation** (`src/importobot/medallion/bronze/`)
  - `RawDataProcessor` class for schema-aware JSON intake
  - Enhanced validation with format detection (Zephyr, TestRail, JIRA/Xray)
  - Immutable storage with versioning and audit metadata
  - Integration points with existing `GenericTestFileParser`

- **Configuration & Storage**
  - Added medallion settings to `importobot.config` (layer paths, retention policies)
  - Implemented storage abstraction for local/cloud deployment flexibility
  - Updated `pyproject.toml` with optional medallion dependencies

#### MR 2: Silver Layer (Data Standardization & Quality) - PLANNED
**Scope**: Implement curated data layer with standardization and enrichment

**Tasks:**
- **Standardization Engine** (`src/importobot/medallion/silver/`)
  - `TestCaseNormalizer` for cross-format standardization
  - `MetadataEnricher` for business rule application and traceability
  - `QualityValidator` with completeness, consistency, and referential integrity checks

- **Data Lineage & Versioning**
  - Implement change tracking between Bronze and Silver transformations
  - Add incremental processing capabilities for changed data only
  - Create rollback mechanisms for data quality issues

- **Enhanced API Integration**
  - Extend `importobot.api.validation` with medallion quality metrics
  - Add layer-specific validation endpoints for CI/CD integration

#### MR 3: Gold Layer (Business-Ready Output) - PLANNED
**Scope**: Implement consumption-ready layer with optimization and export capabilities

**Tasks:**
- **Gold Layer Engine** (`src/importobot/medallion/gold/`)
  - `OptimizedConverter` for faster Robot Framework generation without sacrificing readability
  - `SuiteOrganizer` to keep related tests together instead of dumping them alphabetically
  - `LibraryOptimizer` to trim redundant imports
  - Optimization benchmarking: start with gradient-descent-style tuning, compare against the current heuristic, and keep extra algorithms only if they perform well on real fixtures (small, medium, large suites drawn from Zephyr/TestRail/Xray regressions).

- **Export & Analytics**
  - Multiple output formats beyond Robot Framework (TestNG, pytest)
  - Conversion analytics and quality reporting dashboard
  - Integration with existing `GenericSuggestionEngine`
  - ADR & deployment documentation tracked in `wiki/architecture` and `wiki/Deployment-Guide.md`

#### MR 4: Enterprise Features & Scalability - PLANNED
**Scope**: Production-ready features for enterprise deployment

**Tasks:**
- **Parallel Processing Framework**
  - Implement concurrent processing across all layers
  - Add batch processing capabilities for large test suites
  - Resource management and performance monitoring

- **Advanced Analytics** (`src/importobot/medallion/analytics/`)
  - Test coverage analysis across the conversion pipeline
  - Performance metrics and bottleneck identification
  - Quality trend analysis and recommendations

### Technical Architecture

#### Layer Structure:
```
Bronze Layer (Raw): JSON ingestion → Schema validation → Audit metadata
Silver Layer (Curated): Normalization → Enrichment → Quality gates
Gold Layer (Consumption): Optimization → Organization → Export
```

#### Integration Strategy:
- **Backward Compatibility**: Existing `JsonToRobotConverter` API unchanged
- **Opt-in Enhancement**: Medallion features accessible via `importobot.api.medallion`
- **Progressive Migration**: Current users can adopt layers incrementally

#### Quality Gates:
- **Bronze**: Syntax validation, format detection, completeness checks
- **Silver**: Semantic validation, business rule compliance, data consistency
- **Gold**: Execution feasibility, performance optimization, export readiness

### Current Architecture Analysis

#### Current Data Flow:
1. **Input**: JSON test data files (various formats)
2. **Loading & Validation**: File I/O, JSON parsing, basic structure validation
3. **Parsing**: GenericTestFileParser finds test cases and steps
4. **Conversion**: GenericConversionEngine orchestrates transformation
5. **Library Detection**: Pattern matching for Robot Framework libraries
6. **Output Generation**: Assembles Robot Framework files
7. **Persistence**: Writes to .robot files

#### Medallion Enhancement Mapping:
- **Bronze Layer Enhancements**: Schema-aware ingestion with metadata capture, data lineage tracking, format-specific validation
- **Silver Layer Enhancements**: Standardized test case model, enhanced metadata extraction, data quality rules enforcement, business rule enrichment
- **Gold Layer Enhancements**: Optimized Robot Framework representation, library dependency resolution, test suite organization, performance optimization

## Missing Test Coverage

### Error Scenarios
- **Large file handling**: Tests for processing extremely large test files
- **Network timeouts**: Tests for handling network interruptions during remote file operations
- **Malformed templates**: Tests for handling corrupted or incorrectly formatted template files

### Security Tests
- **Path traversal attempts**: Tests to prevent directory traversal attacks in file operations
- **Malicious JSON**: Tests for handling intentionally malformed or dangerous JSON inputs
- **Command injection**: Tests to prevent shell command injection through test parameters

### Performance Tests
- **Load testing for large-scale generation**: Tests to verify performance when generating thousands of test cases
- **Memory usage monitoring**: Tests to track memory consumption during large conversions
- **Concurrent processing**: Tests for handling multiple simultaneous conversion requests

## Test Suite Quality Improvements

- Use the `tmp_path` fixture instead of manual `tempfile.TemporaryDirectory()`.
- Parametrize the near-identical security and distribution tests.
- Add failure messages to assertions whose default output is unhelpful.

## Open Items From the PR #90 Review

- **N4**: `src/importobot/security/` splits related concerns across many files.
  Group them into `scanner/`, `credentials/`, and `memory/` sub-packages.
- **N7**: Several `test_scanner_checks.py` tests only assert empty results, so
  they pass against a no-op scanner. Pair each with a positive assertion.
- Publish SIEM connection examples for Splunk, Elastic, and Sentinel.
