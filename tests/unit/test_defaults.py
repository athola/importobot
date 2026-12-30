"""Tests for default values and configuration constants."""

import os

from importobot.utils.defaults import (
    KEYWORD_PATTERNS,
    PROGRESS_CONFIG,
    TEST_DATA_DEFAULTS,
    DataDefaults,
    KeywordPatterns,
    ProgressReportingConfig,
    get_default_value,
)


class TestDataDefaults:
    """Test DataDefaults dataclass."""

    def test_default_values(self) -> None:
        """Test that DataDefaults has expected default values."""
        defaults = DataDefaults()

        # Web automation defaults
        assert defaults.web.url == "https://example.com"
        assert defaults.web.browser == "chrome"
        assert defaults.web.locator == "id:element"
        assert defaults.web.timeout == "30s"

        # User credentials defaults
        assert defaults.user.username == "testuser"
        assert defaults.user.password == "testpass"

        # SSH defaults
        assert defaults.ssh.host == "localhost"
        assert defaults.ssh.port == 22

        # Database defaults
        assert defaults.database.query == "SELECT * FROM test_table"
        assert defaults.database.connection == "default"
        assert defaults.database.host == "localhost"
        assert defaults.database.port == 5432

        # API defaults
        assert defaults.api.endpoint == "/api/test"
        assert defaults.api.method == "GET"
        assert defaults.api.session == "default_session"

        # File defaults
        expected_path = os.path.join(
            os.path.expanduser("~"),
            "importobot",
            "test_file.txt",
        )
        assert defaults.file.path == expected_path
        assert defaults.file.content == "test content"


class TestProgressReportingConfig:
    """Test ProgressReportingConfig dataclass."""

    def test_default_values(self) -> None:
        """Test that ProgressReportingConfig has expected default values."""
        config = ProgressReportingConfig()

        assert config.progress_report_percentage == 10
        assert config.file_write_batch_size == 25
        assert config.file_write_progress_threshold == 50
        assert config.file_write_progress_interval == 20

        assert config.intent_cache_limit == 512
        assert config.intent_cache_cleanup_threshold == 1024
        assert config.pattern_cache_limit == 256

    def test_custom_values(self) -> None:
        """Test that ProgressReportingConfig can be customized."""
        config = ProgressReportingConfig(
            progress_report_percentage=5,
            file_write_batch_size=50,
        )

        assert config.progress_report_percentage == 5
        assert config.file_write_batch_size == 50

        # Other values should remain default
        assert config.file_write_progress_threshold == 50
        assert config.intent_cache_limit == 512


class TestKeywordPatterns:
    """Test KeywordPatterns dataclass."""

    def test_default_values(self) -> None:
        """Test that KeywordPatterns has expected default values."""
        patterns = KeywordPatterns()

        assert "Open Browser" in patterns.browser_patterns
        assert "Input Text" in patterns.input_patterns
        assert "Click" in patterns.click_patterns
        assert "Wait" in patterns.wait_patterns
        assert "Should Be Equal" in patterns.verification_patterns
        assert "SSH" in patterns.ssh_patterns
        assert "Database" in patterns.database_patterns
        assert "API" in patterns.api_patterns


class TestGetDefaultValue:
    """Test get_default_value function."""

    def test_get_existing_values(self) -> None:
        """Test getting existing default values."""
        assert get_default_value("web", "url") == "https://example.com"
        assert get_default_value("user", "username") == "testuser"
        assert get_default_value("ssh", "host") == "localhost"
        assert get_default_value("ssh", "port") == "22"  # Note: converted to string

    def test_get_nonexistent_values(self) -> None:
        """Test getting non-existent default values."""
        assert (
            get_default_value(
                "nonexistent", "nonexistent", default_value="custom_default"
            )
            == "custom_default"
        )
        assert get_default_value("web", "nonexistent") == ""
        assert get_default_value("nonexistent", "url") == ""


class TestGlobalInstances:
    """Test global configuration instances."""

    def test_global_instances_exist(self) -> None:
        """Test that global instances are created."""
        assert isinstance(TEST_DATA_DEFAULTS, DataDefaults)
        assert isinstance(PROGRESS_CONFIG, ProgressReportingConfig)
        assert isinstance(KEYWORD_PATTERNS, KeywordPatterns)

    def test_global_instances_have_default_values(self) -> None:
        """Test that global instances have expected default values."""
        assert TEST_DATA_DEFAULTS.web.browser == "chrome"
        assert TEST_DATA_DEFAULTS.database.port == 5432
