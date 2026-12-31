"""Centralized validation service consolidating scattered validation logic.

The ValidationService provides:
- Unified validation patterns
- Centralized error handling
- Domain-specific validation strategies
- Performance optimization through caching
"""

from __future__ import annotations

from typing import Any, Protocol

from importobot.services.security_types import SecurityLevel
from importobot.services.strategies import (
    FileValidationStrategy,
    FormatValidationStrategy,
    JsonValidationStrategy,
)
from importobot.utils.validation_models import ValidationResult, ValidationSeverity


class ValidationStrategy(Protocol):
    """Protocol for domain-specific validation strategies."""

    def validate(self, data: Any, context: dict[str, Any]) -> ValidationResult:
        """Validate data according to strategy."""
        ...  # pylint: disable=unnecessary-ellipsis


class ValidationService:
    """Centralized validation service for all Importobot operations.

    Provides:
    - Consistent validation patterns
    - Centralized error handling
    - Performance optimization through strategy caching
    - Domain-specific validation
    """

    def __init__(
        self, security_level: SecurityLevel | str = SecurityLevel.STANDARD
    ) -> None:
        """Initialize validation service.

        Args:
            security_level: Security level for validation (enum or string alias)
        """
        if isinstance(security_level, SecurityLevel):
            self.security_level: SecurityLevel = security_level
        else:
            self.security_level = SecurityLevel.from_string(security_level)
        self._strategy_cache: dict[str, ValidationStrategy] = {}
        self._register_default_strategies()

    def _register_default_strategies(self) -> None:
        """Register default validation strategies."""
        self._strategy_cache.update(
            {
                "json": JsonValidationStrategy(),
                "file": FileValidationStrategy(self.security_level),
                "format": FormatValidationStrategy(),
            }
        )

    def validate(
        self,
        data: Any,
        strategy_name: str = "json",
        context: dict[str, Any] | None = None,
    ) -> ValidationResult:
        """Perform validation using specified strategy.

        Args:
            data: Data to validate
            strategy_name: Name of validation strategy to use
            context: Additional context for validation

        Returns:
            ValidationResult with detailed validation information
        """
        context = context or {}

        if strategy_name not in self._strategy_cache:
            return ValidationResult(
                is_valid=False,
                severity=ValidationSeverity.ERROR,
                messages=[f"Unknown validation strategy: {strategy_name}"],
                context=context,
            )

        strategy = self._strategy_cache[strategy_name]
        return strategy.validate(data, context)

    def is_valid(
        self,
        data: Any,
        strategy_name: str = "json",
        context: dict[str, Any] | None = None,
    ) -> bool:
        """Quick validation check returning boolean result."""
        result = self.validate(data, strategy_name, context)
        return result.is_valid
