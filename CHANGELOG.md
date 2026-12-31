# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.5] - 2026-12-30

### Breaking Changes

- A step that cannot be converted, and a test without steps, now fail when
  the suite runs: `Fail    Step not converted: <text>`. They used to become
  `No Operation`, so a test that checked nothing was reported as passed.
  Search converted suites for `Step not converted` to find what is left.
- A check that something is absent stays one. "Verify the file does not exist"
  became `File Should Exist`, which passes when the product is broken. Steps
  that say what not to do, and denials that are not clear, now fail.
- Test data runs as a command only if it is one. The word `touch` in a sentence
  used to be enough.
- A step that opens a browser without naming an address opens `${URL}` instead
  of a login page on `localhost`, and buttons no longer get invented ids such
  as `id=submit_button`. Define `${URL}` before you run such a suite.
- Each test keeps its own tags. `Force Tags` used to give every test the tags
  of all the others, so `robot --include smoke` ran tests that were not
  tagged. It now holds only the tags of the suite.
- A fetch that delivers fewer cases than the server reported, or an answer
  that is not JSON, is an error. Nothing is saved.
- A `--robot-template` path that cannot be used stops the run, and so does a
  failed `--apply-suggestions`, which then writes nothing.
- `encryption_enabled` and unknown names in the storage configuration raise
  `ConfigurationError`. Encryption was accepted, but records were stored as
  plain text.
- The Bronze layer does not store data that fails validation.
- The severity of a quality result says how serious its problems are. Good
  data used to be reported as `HIGH`.
- The command validator rejects commands and arguments that are not text. At
  the strict level it no longer allows `awk`, `sed` and `tar`, which can start
  any program.
- `CredentialManager` derives the key from a passphrase with scrypt and a salt.
  Ciphertext made with a passphrase cannot be read by earlier versions.
- `importobot.config.APIIngestConfig` now uses keyword-only construction
  with a private `_SecureTokenListView` for `tokens`. Positional
  construction (`APIIngestConfig(fetch_format, api_url, tokens, …)`)
  and direct list mutation (`config.tokens.append(...)`,
  `config.tokens[i] = "new"`) no longer work. Use the keyword form
  (`APIIngestConfig(fetch_format=..., api_url=..., tokens=[...])`)
  and rebuild the config when tokens change.
- A `--robot-template` or `--input-schema` path that does not exist is an
  error. It used to be a warning, and the conversion went on without it.
- A batch continues after a bad file and ends with one `ConversionError`
  that names every file that failed. It used to stop at the first one.
- The JSON size limit (10 MB, `IMPORTOBOT_MAX_JSON_SIZE_MB`) also applies
  to files, as documented.
- Two inputs that would be written to the same suite, an output path equal
  to the input, and two kinds of input at once are errors.
- `SecureString` no longer normalises its text. Pass
  `normalization=UnicodeNormalization.NFC` to have it normalised.
- `--apply-suggestions` no longer writes a `.bak` file. It never changes
  its input.

#### API Client Module Structure
**Old import paths:**
```python
from importobot.integrations.clients import (
    BaseAPIClient,
    ZephyrClient,
    JiraXrayClient,
    TestRailClient,
    TestLinkClient,
)
```

**New import paths (still supported):**
```python
# Public API (recommended)
from importobot.integrations.clients import (
    APISource,
    BaseAPIClient,
    ZephyrClient,
    JiraXrayClient,
    TestRailClient,
    TestLinkClient,
    get_api_client,
)

# Or import from specific modules (advanced use)
from importobot.integrations.clients.base import BaseAPIClient, APISource
from importobot.integrations.clients.zephyr import ZephyrClient
from importobot.integrations.clients.jira_xray import JiraXrayClient
from importobot.integrations.clients.testrail import TestRailClient
from importobot.integrations.clients.testlink import TestLinkClient
```

**Migration:** No action required if importing from `importobot.integrations.clients` - the `__init__.py` re-exports all public APIs.

#### Logging API
**Before:**
```python
from importobot.utils.logging import setup_logger
logger = setup_logger(__name__)
```

**After:**
```python
from importobot.utils.logging import get_logger
logger = get_logger(__name__)
```

**Migration:** Replace all `setup_logger()` calls with `get_logger()`. Function signature is identical.

#### Cache Statistics API
**Before:**
```python
cache = LRUCache(...)
stats = cache.get_cache_stats()

perf_cache = PerformanceCache()
stats = perf_cache.get_cache_stats()

detection_cache = DetectionCache()
stats = detection_cache.get_cache_stats()
```

**After:**
```python
cache = LRUCache(...)
stats = cache.get_stats()

perf_cache = PerformanceCache()
stats = perf_cache.get_stats()

detection_cache = DetectionCache()
stats = detection_cache.get_stats()
```

**Migration:** Replace all `.get_cache_stats()` calls with `.get_stats()`. Return value structure is unchanged.

### Security

- Two different passphrases could give the same encryption key, because spaces
  and punctuation were dropped. Data encrypted with a passphrase by a
  development version of 0.1.5 can still be read. Encrypt it again to use the
  new key.
- `sort`, `zip`, `sed`, `awk` and `tar` arguments that start another program
  are reported, and rejected by the `BLOCK` policy.
- The parameter check no longer keeps passwords in the string cache.
- `su`, every file under `.ssh/`, and tokens of GitHub, GitLab and Slack are
  recognised.
- CI scans every change for secrets, also when only documentation changes.
- Imported text can no longer add keywords to a converted suite. A line
  break (including `\r`, `U+0085` and `U+2028`) in a step, test data,
  expected result, tag or metadata field, or a run of spaces in a test
  name, used to start a new keyword that ran with the suite. Earlier
  versions are affected: review suites converted from exports you do not
  trust, or convert them again.
- The `BLOCK` command policy checks every command in a chain. It only
  looked at the first word, so `ls ; rm -r /home/x` passed.
- Command and injection checks run before credentials are encrypted.
  Encrypting first left them nothing to check. Severities are lower case
  everywhere, so critical findings appear in the summary.
- The template scanner recognises EC, DSA and encrypted private keys and
  credentials in connection URLs, and reads `.resource` files. A missing
  folder no longer counts as clean, and long input no longer takes minutes.
- Secrets and command text stay out of audit logs, error messages and
  debug logs. Tokens in custom headers or request bodies no longer follow
  a redirect to another host.
- Secure memory returns text exactly as it was stored and is cleared when
  its pool closes. The key from the keyring is used; a random key used to
  replace it.
- Path checks compare whole folder names, and layer names and record ids
  cannot point outside the storage folder.
- `sanitize_error_message` hides passwords, tokens, API keys and credentials in
  URLs. It returned a message such as `Error: token=...` unchanged.
- An SSH log in a directory that every user can write to gives a warning.
- Dependencies in the lock file are updated to releases without known
  vulnerabilities. One pillow advisory has no fixed release yet. On
  Python 3.10, pillow, virtualenv and filelock stay at older releases,
  because the fixed ones need 3.11; only charts and development tools use
  them.
- Inline Python (`${{...}}`) and method calls (`${NAME.method()}`) in
  imported text are now literal. Robot Framework used to evaluate them
  when the converted suite ran. Plain `${NAME}` variables still work.
- `Get Variable Value` and the scoped `Set ... Variable` keywords now take
  the variable as `$name`. With `${name}`, Robot Framework evaluated the
  variable's value; a bare `name` was rejected as invalid.
- Values in generated SSH file commands are passed literally when they
  contain `%{ENV}`, `@{...}`, `&{...}`, automatic variables such as
  `${TEST NAME}`, or whitespace other than plain spaces.
- Whole-word safe-keyword matching: the credential scanner
  no longer suppresses real credential values whose names happen to
  contain dictionary substrings like `test`, `foo`, `bar`.
  `test`/`foo`/`bar`/`baz`/`qux`/`xxx`/`yyy`/`zzz` are removed from
  `SAFE_KEYWORDS`; `example`/`placeholder`/`demo`/`mock`/etc. remain.
- `SecurityError` consolidated to a single class in
  `importobot.exceptions`. Imports from
  `importobot.security`, `importobot.security.types`, and
  `importobot.services.security_gateway` now resolve to the same
  class - `except SecurityError` works regardless of import path.
- `SecurityValidator` and `CredentialManager` unified.
  `importobot.utils.security` and `importobot.utils.credential_manager`
  remain importable but now re-export the canonical classes from
  `importobot.security`.
- `SecureString.__eq__` uses `hmac.compare_digest`; `__hash__` returns
  an HMAC-SHA256 derived value under a process-local key.
- `SecureString` no longer keeps an unused second plaintext copy, and
  `zeroize()` clears `_normalized_value` so plaintext does not survive
  zeroization.
- Failed credential encryption now redacts the parameter value and
  raises a high-severity warning rather than leaving plaintext in the
  output.

### Added

- Python 3.13 and 3.14 are supported and tested.
- Nested suites convert with all their cases, and steps written as plain text
  are read.
- Jira Cloud results are fetched page by page with its page tokens.
- `importobot.exceptions.FileNotFound` is also a `FileNotFoundError`. A missing
  JSON file raises it.
- JSON files that start with a byte order mark can be read, and one file can be
  converted into an existing folder.
- `HYPOTHESIS_PROFILE` selects how thoroughly the invariant tests run.
- Packaged `src/importobot/data/intent_patterns.yaml` so
  the YAML ships inside installed wheels. The previous
  `<repo_root>/config/intent_patterns.yaml` location crashed
  `PatternMatcher()` with `FileNotFoundError` in production installs.
- Exports of TestRail cases, Jira/Xray issues, TestLink suites and Zephyr
  search results convert directly, whether saved by hand or fetched.
- `--output` works with a positional input and after a fetch.
- `with ApplicationContext()` activates the context and restores the
  previous one at the end.
- **Coverage Delta CI Job**: New `coverage-delta` workflow job measures test coverage on modified source files during PRs (60% minimum threshold)
- **Pre-commit**: Added `.pre-commit-config.yaml`, `pre-commit` dev dependency, and `.github/workflows/pre-commit.yml` CI workflow
- **Validate Target**: `make validate` now runs `pre-commit run --all-files` as a final check
- **Security Subsystem (`importobot.security`)**: New dedicated package consolidating credential management, scanner checks, secure memory pools, template scanning, and security validation. Replaces ad-hoc helpers previously scattered under `utils/`. Public surface includes `CredentialManager`, `TemplateSecurityScanner`, `SecurityValidator`, and `SecureString`.
- **Encrypted Credentials**: `CredentialManager` enforces Fernet encryption via the optional `security` extra (`pip install 'importobot[security]'`) and the `IMPORTOBOT_ENCRYPTION_KEY` environment variable. OS keyring storage supported via `IMPORTOBOT_KEYRING_SERVICE` / `IMPORTOBOT_KEYRING_USERNAME`.
- **Command Sanitization**: New `importobot.utils.command_security` module hardens shell command construction against injection.
- **International Token Support**: Token validation handles Unicode normalization (`IMPORTOBOT_MIN_TOKEN_LENGTH`).
- **Enterprise Add-ons (`importobot_enterprise`)**: Optional package via `pip install 'importobot[enterprise]'` exposing `InMemoryKeyStore`, `SIEMManager` with stub Splunk and Elastic sinks, `EnterpriseComplianceEngine` for scoring rules that you define, and `rotate_credentials()` for re-wrapping ciphertexts.
- **Wiki**: New [Key Rotation](wiki/Key-Rotation.md) and [SIEM Integration](wiki/SIEM-Integration.md) guides plus [ADR-0007](wiki/architecture/ADR-0007-secure-memory-pool-refactoring.md) covering the secure memory pool refactoring rationale.
- **Security Test Coverage**: 23 new test modules under `tests/unit/security/` and `tests/unit/enterprise/` covering credential patterns, scanner checks, secure memory, template scanning, SIEM forwarding, key rotation, and compliance scoring.

### Changed

- `importobot.caching` is deprecated and will be removed in 0.2.0. Importobot
  does not use it.
- `--input-schema` prints a warning, because the files do not change the
  conversion yet.
- Zephyr is asked with the given credentials on every endpoint before anonymous
  access is tried. If nothing works, the error lists the reasons.
- The security gateway accepts ordinary words such as "Select file: a.pdf" and
  "the system (staging)".
- A value that a step does not give becomes an undefined variable, so the
  suite fails when it runs. It used to become an invented value such as
  `testuser` or `SELECT 1`, and the test could pass without testing the
  case.
- Templates from `--robot-template` apply to suites of shell commands.
  Other suites convert as they do without a template, with a warning that
  names the test. Convert suites again that an earlier version made with
  this option: steps such as "Click login button" became log messages.
- Applying suggestions only fills gaps. It no longer rewords steps or
  invents expected results.
- Loading local files is rate limited only if
  `IMPORTOBOT_SECURITY_RATE_LIMIT` is set.
- The progress callback of `fetch_all()` is optional.
- Format detection gives the same answer at every size. Exports over
  50,000 characters went through a separate search that often returned
  "unknown".
- CI: the secret scan, bandit and the commit message check could not fail.
  They can now. pip-audit checks the lock file. Publishing runs the tests
  first and stops if the version or the token is missing.
- SIEM stub connectors renamed to `LoggingSplunkSink` /
  `LoggingElasticSink` to make the simulated nature explicit. Old `SplunkHECConnector` / `ElasticConnector` names
  remain as aliases through 0.1.x and are scheduled for removal in
  0.2.0. Per-connector failures are now caught and logged so a single
  broken sink no longer prevents later sinks from receiving events.
- `SoftwareHSM` renamed to `InMemoryKeyStore` with explicit
  "NOT A REAL HSM" guidance and per-operation mutex.
  `SoftwareHSM` remains as an alias through 0.1.x.
- **Client Module Refactoring**: Split `importobot.integrations.clients` into focused modules for better maintainability
  - `base.py` - Shared API client functionality (BaseAPIClient, APISource protocol)
  - `jira_xray.py` - JIRA/Xray platform client
  - `testlink.py` - TestLink platform client
  - `testrail.py` - TestRail platform client
  - `zephyr.py` - Zephyr platform client
- **API Client Modularity**: Implemented lazy loading for API clients, resulting in a 3x improvement in import speed while preserving all existing import paths.
- **Test Quality Improvements**:
  - Added 55 named constants in `tests/test_constants.py` to eliminate magic numbers, organized into 9 logical categories with clear section markers
  - Replaced `tempfile` usage with pytest's `tmp_path` fixture (modern pattern)
  - Added type annotations (`-> None`) to all test functions
  - Added Arrange-Act-Assert comments to integration tests for clarity
  - Documented growth strategy: single-file approach until 200 constants, then split into sub-modules
- **Type Safety**: Removed mypy test override to enforce type checking across entire test suite
- **Documentation Cleanup**: Removed subjective marketing terms ("enterprise", "professional") in favor of factual descriptions
- **CI/CD Modernization**: Upgraded all workflows from `actions/checkout@v5` to `@v6`, added `config/**` to trigger paths
- **Security Workflow**: Migrated from pip to uv with top-level permissions block
- **Lint Target**: `make lint` now runs `ruff format --check` in addition to `ruff check` and `pydocstyle`

### Removed

- The `importobot/__init__.pyi` stub. Type checkers read the annotated source.
- `IndependentBayesianParameters`, `use_uncertainty` and the `parameters`
  argument of the scorer, which had no effect.
- `DataExtractor`, `LibraryMapping`, `configure_defaults`, the metrics and
  integrity checks of the keyword registry, and other internal code that
  nothing used.
- `temporary_json_file`, `convert_with_temp_file`, `ConversionContext` and other
  helpers that only tests used.
- `pyright` removed from dev dependencies. `make typecheck`
  uses `ty` + `mypy`; install pyright manually if you want to run it
  ad-hoc.
- `asv` no longer a production install dependency. It now
  lives only in the `dev` group.
- Dead code: about 4,000 lines of unreferenced modules, functions, and
  tests that only exercised them. Includes `core.conversion_strategies`
  (a duplicate of `cli.handlers`), `utils.error_handling`,
  `utils.data_extraction`, `utils.runtime_paths`, the unused bronze
  `evidence_evaluator` and `context_searcher`, and the stub SSH test
  generators. None were part of the documented public API.
- More code without callers: the Zephyr parsers, the context analyzer, the
  validation decorator, context and pipeline, the progress decorators, the
  JSON backup helpers, a second `StorageBackend`, and the field-type and
  command generators.
- `LazyDataLoader.load_templates` no longer runs a simulated
  preprocessing loop that only burned CPU, and no longer adds
  `__index__`/`__precomputed__` keys to its result.
- `core.keyword_loader` and `data/keywords/*.json`, which only tests used.
  The 19 real SSH keywords that were missing from `keywords_registry`
  moved there first, along with the login security guidance.
- `PerformanceCache` object cache, which nothing wrote to. Its
  `object_cache_size` field, always 0, is gone from `get_stats()` and
  from the telemetry extras.
- Dev dependencies `black`, `pycodestyle`, `seaborn`, and the
  `importobot-mcp` script entry, which pointed at a missing module.
- The `pandas` dependency, which no code imports. The extras keep their names.
- **Backwards Compatibility Code** (0.1.x has no external users):
  - Removed `importlib_metadata` fallback for Python < 3.8 (project requires Python 3.10+)
  - Removed `setup_logger()` function - use `get_logger()` instead
  - Removed `get_cache_stats()` alias - use `get_stats()` instead

### Fixed

- Backslashes in imported text are kept: `C:\temp\new.txt` no longer becomes a
  tab and a line break.
- Locators, ports and paths that a step gives are used. `/home`, `/etc` and
  `/tmp` are read as remote only in tests that use SSH.
- Test data given as an object or a list converts like the same data written as
  text.
- Row counts follow the words of the step: "at least 3", "at most 3", "no rows".
- An expected result such as "Page contains 'Welcome'" checks for `Welcome`. The
  converter used to look for the whole sentence, so the check could not pass.
  `'A' and 'B'` gives one check for each text.
- Request bodies are sent whole, and "does not contain" is checked as such.
- `Create List` and `Create Dictionary` get one argument for each item.
- Text that a step expects on a page is not run as a command when templates are
  used.
- One damaged record in the storage no longer hides the others.
- The Bronze layer keeps copies, so changing the data later does not change a
  record.
- `from importobot.utils import <module>` works, also for the other internal
  packages.
- A context that is entered twice stays active until the outer block ends.
- `.meta.json` files that are saved beside fetched data are not converted.
- Long lists, objectives and summaries of a test are kept in its documentation.
- A server error during a Zephyr fetch is reported. The client used to save
  part of the suite and report success. It also stopped early on short
  pages. `Retry-After` is honoured, requests have a timeout, and a rejected
  token is reported as such.
- Restoring a backup checks and copies it before replacing the layer, and a
  failed write keeps the previous record. The bronze layer returns stored
  records as well as those in memory.
- Database, API and web steps use keywords and arguments that the installed
  libraries accept. `#`, tabs and repeated spaces in imported text stay
  part of the value.
- Suggestions no longer ask for steps that a test has, or take a list such
  as `[1, 2, 3]` for a missing parameter.
- A telemetry exporter can no longer change what the next one receives.
- Durations are no longer negative after the system clock is set back.
- `BronzeLayer` no longer warns about its own default lifetime.
- SSH configuration steps pass their options by name (`timeout=30`).
  SSHLibrary rejected the old form. "Set default SSH configuration" steps now
  use `Set Default Configuration`.
- Templates from `--robot-template` no longer affect later calls to the
  CLI entry point in the same process.
- `pip install importobot` now works without dev dependencies: `pyyaml`,
  `requests`, and `typing-extensions` are imported at runtime but were
  not declared, so `import importobot` raised `ModuleNotFoundError`.
- Template JSON files now ship in the wheel.
- The SSH keyword registry listed `Create Directory` and `Enable Logging`,
  which SSHLibrary does not have. Logging now maps to `Enable Ssh Logging`
  and directory creation to `Execute Command`. A test compares the SSH
  entries with the installed library.
- Converted SSH steps now run on the remote host. The converter wrote
  `Create Directory`, `Remove Directory`, `Create File`, and `Remove File`,
  which SSHLibrary does not have, so Robot Framework used the
  OperatingSystem keywords and changed the local machine. They are now
  `Execute Command` calls followed by an SSHLibrary check.
- SSH logins now use `Open Connection` followed by `Login`. The password
  used to be passed as the port, which raised `ValueError`. A username
  without a password is no longer passed as the connection alias.
- The converter no longer emits `Disable Ssh Logging`, which does not exist.
- `make bench` and `make perf-test` called a benchmark module that does
  not exist. `perf-test` now runs only the `tests/performance` suite.
- Nine positional-argument tests were misnamed and never collected.
- Fixed environmental test failure in `test_resource_manager.py` by using pytest's `tmp_path` fixture instead of `/tmp`
- `make bench`, `make enterprise-demo` and the demo targets work after
  `uv sync --dev`. They needed `make init` before.
- The interactive demo ends with a message when there is no terminal.
- A context cleanup that takes no measurable time counts as the shortest one.
- "Move file on SSH server" and "Copy file on SSH server" stay on the server,
  with `mv` or `cp` and a check. They became `Put File`, which uploads a file
  from the machine that runs the tests. Asking for the size or the permissions
  of a file no longer downloads it: the step fails as not converted.
- "Verify directory exists" with a path becomes `Directory Should Exist`,
  remote in SSH steps. It used to look for the text on a web page.
- SSH steps are chosen by their wording, not by parts of words or by values.
  `systemctl restart nginx` became `Start Command`, which does not wait for the
  command or notice that it failed. A password login to a host called `monkey`,
  or with "key" in the password, became a login with a public key. Closing the
  connection to a firewall closed all connections. Convert such suites again.
- A step that executes a command and reads its output runs the command. It used
  to become `Read Command Output` alone.
- A transfer from the remote machine is a download. "Transfer file via ssh" with
  a remote and a local path used to upload, and so did "from the server"; "to
  the target server" used to download.
- "Transfer file" with two local paths copies the file. It was only read.
- `Create File` gets the path and the content in the right order when a step
  names the content first, and it uses a variable called `${content}`.
- Suggested comparison steps compare the outputs of the same command only. A
  SHA-256 hash was compared with an MD5 hash. Applying suggestions twice adds
  nothing the second time.
- Parameters that Zephyr keeps inside an object count as defined, and the
  suggested default of `report_name` is no longer a port number.
- `PerformanceCache` does not return the text of `1` for `True`, and the file
  cache counts a changed file as a miss.

### Technical Details

- Blueprint storage classes moved to `blueprints/storage.py` (StepPattern, SuiteSettings, etc.)
- Mypy enforcement now applies to tests (removed `[[tool.mypy.overrides]]` for `tests.*`)
- Architecture Decision Record: `wiki/architecture/ADR-0006-client-module-refactoring.md`
- Performance validation: No regression detected, lazy loading provides 3x import speed improvement

## [0.1.4] - 2025-11-11

### Fixed
- **MongoDB Library Integration**: Replaced broken `robotframework-mongodblibrary` with modern `robot-mongodb-library` to resolve `ModuleNotFoundError: No module named 'mongo_connection_manager'`
- **Type Safety**: Fixed type checking errors in `base_generator.py` and `helpers.py` by properly converting `RobotFrameworkLibrary` enums to string values
- **Code Quality**: Fixed line length violation in `keywords_registry.py` by breaking long description string into multiple lines
- **Multi-Step Parsing**: Fixed 5 failing tests by updating filter patterns to include `SeleniumLibrary.*` prefixes, enabling proper parsing of library-prefixed commands
- **Unicode Compatibility**: Removed all non-ASCII characters from output messages and scripts, replacing Unicode symbols with ASCII alternatives for maximum compatibility

### Changed
- **Library Generation**: Updated codebase generation mechanism to use `RobotMongoDBLibrary` instead of legacy `MongoDBLibrary` across pattern matcher and keyword registry
- **Keywords Registry**: Updated MongoDB function mappings to reflect actual available functions in the new library (`InsertOne`, `FindOneByID`, `Find`, `Update`, `DeleteOne`, `DeleteOneByID`)
- **Project Configuration**: Added `BENCHMARKS_DIR` constant to `importobot.config` for clean path management, replacing hacky `Path.parent.parent.parent.parent` patterns
- **Documentation Standards**: Enhanced TestRail client documentation with comprehensive docstring explaining Basic authentication vs Bearer token patterns
- **Test Data Quality**: Converted code notes to actionable TODO comments with GitHub issue references for traceability

### Added
- **Task Management**: Created GitHub issue #83 for implementing proper test data feeding system for P(E|¬H) learning pipeline
- **Cross-Reference Links**: Added clickable link to ADR-0006 in performance validation documentation
- **ASCII Output Standards**: Standardized all CLI output and script messages to use ASCII-only characters for cross-platform compatibility

## [0.1.3] - 2025-10-23

### Added
- Security regression tests (`tests/unit/test_api_security.py`) for API token masking, TLS flag handling, request verb injection, and rate limiter bypass.
- Hash/checksum steps now automatically generate Robot-friendly comparison commands, including multi-command expansion.
- Example `examples/json/hash_compare.json` demonstrating automatic comparison step generation via `--apply-suggestions`.
- `EvidenceMetrics` dataclass and regression coverage for the independent Bayesian scorer, validating ambiguity cap and posterior normalization.
- Benchmark artifacts (`wiki/benchmarks/`) for format-detection accuracy, latency, and regex cache performance.
- Environment flags (`IMPORTOBOT_SECURITY_RATE_MAX_QUEUE`, `IMPORTOBOT_SECURITY_RATE_BACKOFF_BASE`, `IMPORTOBOT_SECURITY_RATE_BACKOFF_MAX`) to tune the security gateway rate limiter.
- `wiki/architecture/Blueprint-Learning.md` documenting the blueprint learning pipeline and debugging tips.
- Configuration terminology guide in the README, clarifying the shift from "fallback" to "default/secondary" helpers.
- Pyright static analysis in CI for cross-checking mypy/ty results.
- **API Retrieval Integration** for Zephyr, TestRail, JIRA/Xray, and TestLink platforms, featuring:
  - An enhanced Zephyr client with automatic API discovery and adaptive authentication.
  - Multi-platform support for various APIs.
  - Flexible authentication (Bearer, API keys, Basic auth, dual-token).
  - Adaptive pagination with auto-detection of optimal page sizes.
  - Robust payload handling for diverse endpoint response structures.
  - Detailed progress reporting during large fetch operations.
  - Environment variable configuration for format-specific credentials.
  - Container and Kubernetes deployment examples.
  - Documentation on security best practices for API token management.

### Changed
- Blueprint registry now caches sanitized templates to disk and logs ingestion progress, preventing startup stalls with large template sets.
- LRU cache eviction improved with measured batches, warnings for pathological inserts, and prevention of unbounded eviction loops.
- Project ID validation now enforces signed 64-bit limits, raising `ConfigurationError` on overflow.
- `update_medallion_config` now lazily imports Medallion dependencies, avoiding circular imports and providing clear errors if the optional component is missing.
- CLI conversions no longer use blueprints by default; `--robot-template` must be supplied.
- Replaced the weighted evidence scorer with an independent Bayesian pipeline, capping ambiguous data at a 1.5:1 likelihood ratio.
- Hardened the rate limiter with queue caps and exponential backoff.
- Documentation updated to explain the removal of the `robot.utils` shim and to show empirical results from the new scorer.
- **CLI Interface**: Enhanced with `--fetch-format` and shared credential flags for API integration.
- **Documentation**: Improved across README.md, User Guide, and Deployment Guide with API integration examples.
- **Public API**: Extended with programmatic access to platform clients via `importobot.integrations.clients`.
- The locked dependencies are up to date and tested with Robot Framework 7.5,
  pandas 3 and NumPy 2.5. The oldest supported versions stay the same, and
  Python 3.10 stays on pandas 2.3.
- Split `blueprints.py` into modular components (`registry.py`, `models.py`, `utils.py`, `cli_builder.py`, `render.py`) with improved error reporting.
- Renamed helper APIs from "fallback" to "default/secondary" for consistent terminology.

### Removed
- Legacy `WeightedEvidenceBayesianScorer` entry points and their associated analysis scripts.

## [0.1.2] - 2025-10-21

### Added
- **Application Context**: Replaced global variables with a thread-local context for improved test isolation and dependency management.
- **Unified Caching**: Introduced `importobot.caching` module with LRU cache and security policies.
- **CLI Task Templates**: Implemented a cross-template learning system for extracting patterns from existing Robot files.
- **Schema Parser**: Added `importobot.core.schema_parser` for extracting field definitions from documentation.
- **File Operations Examples**: JSON examples for system administration tasks (hashing, config validation, security scanning).
- **API Examples**: New `wiki/API-Examples.md` with detailed usage patterns.
- **Architecture**: Added ADR-0004 for the Application Context Pattern.

### Fixed
- **Configuration Resilience**: Enhanced `_parse_project_identifier()` to handle control characters and whitespace-only inputs.
- **Project Resolution Defaults**: Improved default-selection logic so CLI arguments that don't parse to valid identifiers use environment variables instead.
- **Blueprint Learning Tests**: Fixed test issues with blueprint template system.
- **Test Coverage**: Achieved 1,946 tests passing with 0 skips after rewriting Zephyr client discovery test.

### Changed
- **Pylint Removal**: Dropped Pylint in favor of Ruff and Mypy for streamlined linting.
- **Documentation**: Rewrote 5 wiki files, replacing formulaic language and marketing terms with specific technical details and measured outcomes.
- **Bayesian Scoring**: Replaced the weighted evidence heuristic with proper Bayesian inference, capping ambiguous inputs at a 1.5:1 ratio based on ROC analysis.
- **Dependencies**: Removed `robot.utils` compatibility shim following Robot Framework updates.
- **Configuration Terminology**: Changed "fallback" to "default/secondary" helpers for consistency.

### Technical Details
- Added `raw.isspace()` check in configuration parsing for improved whitespace handling.
- Implemented thread-local context storage for concurrent instance support.
- Created a three-tier caching system with LRU cache for patterns, disk cache for templates, and session cache for API calls.
- Enhanced blueprint learning with cross-template pattern recognition.


## [0.1.1] - 2025-09-29

### Added
- **Medallion Architecture**: Implemented with bronze layer data processing for JSON ingestion, validation, and enrichment.
- **Advanced Bayesian Confidence Scoring**: For format detection, including mathematical foundations.
- **Multi-Format Support**: For Zephyr, Xray, TestLink, TestRail, and Generic test formats.
- **Validation Service**: With quality assessment and security gateway.
- **Invariant Testing**: Framework with 34 property-based tests using Hypothesis.
- **Performance Optimization**: Including caching and large-scale benchmarking.
- **Example Scripts**: For advanced features and CLI usage demonstrations.
- **MVLP Bayesian Confidence Scorer Test Suite**: 46 new tests achieving 78% coverage, including unit, integration, and property-based tests.

### Infrastructure
- Expanded test suite to 1539 tests (from 1493) covering format detection, confidence scoring, and API integration.
- Added mathematical foundations documentation for confidence algorithms.
- Enhanced CI/CD with improved GitHub Packages integration.
- Added performance benchmarking and demo capabilities.

### Changed
- Improved type annotations for better Mypy compatibility:
  - Fixed `complexity_analyzer.py` parameter type annotations (`int | None`).
  - Enhanced `confidence_calculator.py` type mapping for `isinstance` checks.
  - Updated `test_optimization.py` to use float types consistently.

### Fixed
- Fixed flaky `test_format_detection_scalability_invariant` by using `time.perf_counter()` instead of `time.time()`.
- Fixed type checking errors in MVLP Bayesian confidence implementation.
- Resolved 8 Mypy errors across 3 files.

### Removed
- **Internal Refactoring**: Removed unused `bayesian_confidence.py` (287 lines) in favor of `mvlp_bayesian_confidence.py`. This change had no public API impact, as the file was not part of the public API. `mvlp_bayesian_confidence.py` provides more sophisticated SciPy-based optimization, with active production use confirmed in `evidence_accumulator.py`.

### Quality Improvements
- Achieved a 10.00/10 Pylint score across the entire codebase.
- Fixed all validation issues, including `AttributeError` for non-string dictionary keys.
- Added type checking with Mypy (243 files clean).
- Implemented fail-fast principles throughout the architecture.
- Added shared test data structures to eliminate code duplication.

### Documentation
- Enhanced migration guide with clear breaking change documentation.
- Added API documentation following Pandas-inspired design patterns.
- Updated mathematical foundations documentation.

### Breaking Changes
- **Medallion Architecture**: Introduced with bronze/silver/gold layer separation. All data processing must now go through these medallion layers. There is no backward compatibility with pre-0.1.1 internal implementations, though the public API (`JsonToRobotConverter`, CLI) remains stable.
- **New Service Layer**: Implemented a new service layer for validation, security, and format detection. The security gateway is now required for all input validation, and the validation service provides unified quality assessment.
- **Internal API Surface**: Enhanced with new capabilities. Private modules (`importobot.core.*`, `importobot.medallion.*`) may change between minor versions; only public API modules are guaranteed stable.

## [0.1.0] - 2025-09-23

### Added
- **Initial release** of Importobot - a Test Framework Converter.
- **Core conversion engine** for transforming JSON test cases to Robot Framework.
- **Automated bulk processing** for hundreds or thousands of test cases.
- **Intelligent field mapping** with automatic detection of test steps, results, tags, and priorities.
- **Pandas-inspired API** with `JsonToRobotConverter` as the primary interface.
- **Toolkit** via `importobot.api` for validation, converters, and suggestions.
- **CLI interface** with the `importobot` command-line tool.
- **Security validation** including SSH parameter extraction and compliance checks.
- **Interactive demo system** with business case visualization and ROI calculations.
- **Performance benchmarking** infrastructure for large-scale validation.
- **Modular architecture** with an extensible design for new input formats.
- **Quality assurance** with 1153+ tests achieving complete coverage.
- **Documentation** with a complete API reference and usage examples.

### Technical Features
- **Multi-format support** for Zephyr, JIRA/Xray, and TestLink.
- **Error handling** with fail-fast principles, validation, and security checks for SSH parameters.
- **Type safety** with full Mypy compliance and runtime type checking.
- **Code quality** achieving a 10.00/10.00 Pylint score with complete linting.
- **CI/CD integration** with GitHub Actions for automated testing and quality checks.
- **Package management** using modern `uv` tooling with lock file dependency management.

### Dependencies
- **Core**: Robot Framework ecosystem (SeleniumLibrary, SSHLibrary, RequestsLibrary, DatabaseLibrary).
- **Optional**: matplotlib, numpy, pandas for analytics and visualization features.
- **Development**: Testing and linting toolchain.
