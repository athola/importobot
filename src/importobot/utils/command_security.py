"""Robust command security validation and sanitization utilities.

This module provides enterprise-grade security for command execution with:
- Whitelist-based command validation
- Parameter validation and sanitization
- Context-aware security levels
- Comprehensive audit logging
- Built-in security policies for different environments
"""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Iterable
from enum import Enum
from typing import Any, ClassVar

from importobot.services.security_types import SecurityLevel, SecurityPolicy
from importobot.utils.logging import get_logger

logger = get_logger(__name__)

# Characters and openers that a shell does not take literally.
DANGEROUS_CHARACTERS = ("|", "&", ";", "$(", "`", ">", "<", "*", "?", "[", "]")


def escape_shell_characters(command: str, characters: Iterable[str]) -> str:
    """Put a backslash before each of ``characters``.

    Backslashes already in the text are doubled first, because one in front of
    a dangerous character would cancel the one added here. A line break starts
    a new command and cannot be escaped, so it becomes a space.
    """
    escaped = " ".join(command.splitlines()).replace("\\", "\\\\")
    for character in characters:
        escaped = escaped.replace(character, f"\\{character}")
    return escaped


class CommandValidationResult(Enum):
    """Result of command security validation."""

    ALLOWED = "allowed"
    """Command is safe to execute."""

    REJECTED = "rejected"
    """Command is dangerous and must be blocked."""

    MODIFIED = "modified"
    """Command was sanitized and can be executed with caution."""


class CommandWhitelist:
    """Whitelist of allowed commands and patterns by security level."""

    # Default safe commands for all environments
    UNIVERSALLY_SAFE_COMMANDS: ClassVar[set[str]] = {
        # Basic file operations
        "ls",
        "dir",
        "cd",
        "pwd",
        # File information
        "file",
        "stat",
        "wc",
        "head",
        "tail",
        # Text processing
        "cat",
        "grep",
        "sort",
        "uniq",
        "cut",
        # Compression
        "gzip",
        "gunzip",
        "zip",
        "unzip",
        # Network diagnostics (read-only)
        "ping",
        "traceroute",
        "nslookup",
        "dig",
        # System information (read-only)
        "uname",
        "whoami",
        "id",
        "date",
        "uptime",
    }

    # Harmless in everyday use, but able to start any program. Checking their
    # arguments cannot catch every way to do that, so STRICT leaves them out.
    SCRIPTABLE_COMMANDS: ClassVar[set[str]] = {"awk", "sed", "tar"}

    # Arguments that make an allowed command run another program. They are
    # matched after quotes and backslashes are removed, as a shell does.
    RUNS_PROGRAM: ClassVar[dict[str, re.Pattern[str]]] = {
        "awk": re.compile(
            r"\bsystem\s*\(|@\s*\w+\s*\("
            r"|\s-(?![vF])[A-Za-z]*[fEil]|\s--(?:fil|exe|inc|loa)"
        ),
        # The "e" command, the "e" flag of "s", and script files
        "sed": re.compile(
            r"(?:[^\w-]|\d)[gpiImM\d]{0,20}e[gpiImM\d]{0,20}(?=[\s;}]|$)"
            r"|(?<![\w/])[\d$][\d,$~+!\s]{0,20}e|\s-[A-Za-z]*f|\s--fi"
        ),
        "sort": re.compile(r"\s--co"),
        # GNU tar accepts any unambiguous start of a long option.
        "tar": re.compile(
            r"\s--(?:checkpoint-|to-c|us|rs|rmt|inf|new-v)"
            r"|(?:^\S+\s+-?|\s-)[A-Za-z]*[IF]"
        ),
        "zip": re.compile(r"\s-[A-Za-z]*TT|\s--unz"),
    }

    # Development environment commands
    DEVELOPMENT_COMMANDS: ClassVar[set[str]] = {
        # Build tools
        "make",
        "cmake",
        "gcc",
        "g++",
        "python",
        "python3",
        "node",
        "npm",
        # Version control
        "git",
        "svn",
        "hg",
        # Testing
        "pytest",
        "jest",
        "mocha",
        "cargo test",
        # Development utilities
        "curl",
        "wget",
        "ssh",
        "scp",
        "rsync",
    }

    # Production environment commands (restricted)
    PRODUCTION_COMMANDS: ClassVar[set[str]] = {
        # System monitoring (read-only)
        "ps",
        "top",
        "htop",
        "df",
        "du",
        "free",
        "netstat",
        # Service status (read-only)
        "systemctl status",
        "service status",
    }

    # Dangerous command patterns to always block
    BLOCKED_PATTERNS: ClassVar[list[re.Pattern[str]]] = [
        # File system destruction
        re.compile(r"rm\s+-rf\s+/"),
        re.compile(r"dd\s+if=/dev/zero"),
        re.compile(r"mkfs\."),
        re.compile(r"fdisk\s"),
        # System compromise
        re.compile(r":\(\)\{.*:\|:&.*\}:"),  # Fork bomb
        re.compile(r"chmod\s+777\s+/"),
        re.compile(r"chown\s+.*\s+/"),
        # Information disclosure
        re.compile(r"cat\s+/etc/(shadow|passwd|master\.passwd)"),
        re.compile(r"cat\s+/proc/(version|cpuinfo|meminfo)"),
        # Network attacks
        re.compile(r"nc\s+-l\s+-p"),  # Netcat listener
        re.compile(r"iptables\s+-F"),  # Flush firewall rules
        # Command injection patterns
        re.compile(r"\$\([^)]*\)"),  # Command substitution
        re.compile(r"`[^`]*`"),  # Backtick substitution
        re.compile(r"\|\s*sh"),
        re.compile(r"\|\s*bash"),
        re.compile(r"&&\s*(rm|dd|mkfs|chmod\s+777)"),
        re.compile(r"--checkpoint-action"),  # tar runs the program it names
        # A bare ``&&`` is not listed, because ``make && make test`` is fine.
        # The BLOCK policy checks each command of such a chain instead.
    ]
    # Ends one command and starts the next. Quotes are ignored on purpose: a
    # quoted separator can only cause a rejection, never an unchecked command.
    COMMAND_SEPARATOR: ClassVar[re.Pattern[str]] = re.compile(r"[;&|\r\n]+")
    # Writes a file or runs a command whose output is read as a file
    REDIRECTION: ClassVar[re.Pattern[str]] = re.compile(r">|<\(")

    # Suspicious parameter keywords and ports
    SENSITIVE_PARAM_PREFIXES: ClassVar[tuple[str, ...]] = ("password", "pwd", "pass")
    CREDENTIAL_PARAM_PREFIXES: ClassVar[tuple[str, ...]] = (
        "api_key",
        "apikey",
        "token",
        "secret",
    )
    SUSPICIOUS_PORTS: ClassVar[tuple[str, ...]] = (
        "4444",
        "5555",
        "6666",
        "7777",
        "8888",
        "9999",
        "1337",
        "31337",
    )

    @classmethod
    def get_allowed_commands(cls, security_level: SecurityLevel) -> set[str]:
        """Get allowed commands based on security level."""
        base_commands = cls.UNIVERSALLY_SAFE_COMMANDS.copy()
        base_commands.update(cls.PRODUCTION_COMMANDS)

        if security_level == SecurityLevel.PERMISSIVE:
            base_commands.update(cls.DEVELOPMENT_COMMANDS)
        elif security_level == SecurityLevel.STANDARD:
            base_commands.update(
                {"git", "curl", "wget", "python", "python3", "make", "cmake"}
            )
        # STRICT uses base + production only

        if security_level != SecurityLevel.STRICT:
            base_commands.update(cls.SCRIPTABLE_COMMANDS)

        return base_commands

    @classmethod
    def is_command_allowed(cls, command: str, security_level: SecurityLevel) -> bool:
        """Check if a command is in the allowed list."""
        # Extract base command (first word)
        base_command = command.split(maxsplit=1)[0] if command.split() else ""

        # Check against allowed commands
        allowed_commands = cls.get_allowed_commands(security_level)
        return base_command in allowed_commands

    @classmethod
    def has_blocked_pattern(cls, command: str) -> tuple[bool, re.Pattern[str] | None]:
        """Check if command contains blocked patterns."""
        for pattern in cls.BLOCKED_PATTERNS:
            if pattern.search(command):
                return True, pattern
        return False, None

    @classmethod
    def runs_program(cls, command: str) -> bool:
        """Check if the arguments make an allowed command run another program."""
        plain = command.translate(str.maketrans("", "", "\"'\\"))
        words = plain.split(maxsplit=1)
        pattern = cls.RUNS_PROGRAM.get(words[0]) if words else None
        return pattern is not None and pattern.search(plain.strip()) is not None

    @classmethod
    def has_suspicious_params(cls, command: str) -> list[str]:
        """Check if command has suspicious parameters."""
        findings: list[str] = []
        lowered = command.lower()

        findings.extend(
            f"{prefix} parameter"
            for prefix in cls.SENSITIVE_PARAM_PREFIXES
            if f"{prefix}=" in lowered
        )

        if any(f"{prefix}=" in lowered for prefix in cls.CREDENTIAL_PARAM_PREFIXES):
            findings.append("credential parameter")

        if "../" in command:
            findings.append("path traversal sequence")

        if "/etc/" in lowered and any(symbol in command for symbol in (";", "|", "&")):
            findings.append("sensitive path chained execution")

        if "/proc/" in lowered and any(symbol in command for symbol in ("|", "&")):
            findings.append("/proc access with piping")

        for port in cls.SUSPICIOUS_PORTS:
            if f":{port}" in lowered or f" {port}" in lowered:
                findings.append(f"suspicious port {port}")
                break

        return findings


class CommandValidator:
    """Enterprise-grade command security validator."""

    def __init__(
        self,
        security_level: SecurityLevel = SecurityLevel.STANDARD,
        policy: SecurityPolicy = SecurityPolicy.BLOCK,
        custom_whitelist: set[str] | None = None,
        enable_audit_logging: bool = True,
    ):
        """Initialize command validator.

        Args:
            security_level: Security level determining validation strictness
            policy: Security policy for handling dangerous commands
            custom_whitelist: Additional allowed commands beyond defaults
            enable_audit_logging: Enable detailed audit logging
        """
        self.security_level = security_level
        self.policy = policy
        self.custom_whitelist = custom_whitelist or set()
        self.enable_audit_logging = enable_audit_logging

        # Initialize whitelist
        self.allowed_commands = CommandWhitelist.get_allowed_commands(security_level)
        self.allowed_commands.update(self.custom_whitelist)

    def validate_command(
        self, command: str | Any, context: dict[str, Any] | None = None
    ) -> tuple[CommandValidationResult, str, list[str]]:
        """Validate a command for security issues.

        Args:
            command: Command string to validate
            context: Additional context for validation (e.g., user, purpose)

        Returns:
            Tuple of (validation_result, processed_command, warnings)
        """
        if not isinstance(command, str):
            problem = f"Command must be text, not {type(command).__name__}"
            return CommandValidationResult.REJECTED, "", [problem]

        warnings: list[str] = []
        processed_command = command.strip()

        # Empty commands are allowed
        if not processed_command:
            return CommandValidationResult.ALLOWED, "", []

        # Log validation start
        if self.enable_audit_logging:
            logger.info(
                "Validating command with security_level=%s, policy=%s, length=%d",
                self.security_level.value,
                self.policy.value,
                len(processed_command),
            )

        blocked_result = self._process_blocked_patterns(
            processed_command, warnings, context
        )
        if blocked_result is not None:
            return blocked_result

        self._record_suspicious_params(processed_command, warnings)

        # Check against whitelist
        whitelist_result = self._process_whitelist(processed_command, warnings, context)
        if whitelist_result is not None:
            return whitelist_result

        chain_blocked = self._check_chain(processed_command, warnings)
        if chain_blocked and self.policy == SecurityPolicy.BLOCK:
            self._log_security_event(
                "COMMAND_BLOCKED",
                {**self._describe(processed_command), "reason": "unchecked_part"},
            )
            return CommandValidationResult.REJECTED, "", warnings

        # Apply security policy
        if warnings:
            return self._apply_security_policy(processed_command, warnings)

        if self.policy == SecurityPolicy.ESCAPE:
            escaped_command = self._escape_dangerous_chars(processed_command)
            if escaped_command != processed_command:
                warnings.append("Dangerous characters escaped (policy=ESCAPE)")
            return CommandValidationResult.ALLOWED, escaped_command, warnings

        # If we get here, command is considered safe
        return CommandValidationResult.ALLOWED, processed_command, warnings

    def _check_chain(self, command: str, warnings: list[str]) -> bool:
        """Add a warning for each problem and return whether BLOCK must reject.

        A development command that the security level allows only gets a
        warning, so warnings alone do not block it.
        """
        problems = []
        if CommandWhitelist.REDIRECTION.search(command):
            problems.append("Command redirects its input or output")

        for part in CommandWhitelist.COMMAND_SEPARATOR.split(command):
            words = part.split()
            if words and words[0] not in self.allowed_commands:
                problems.append(f"Command '{words[0]}' not in allowed commands list")
            if CommandWhitelist.runs_program(part):
                problems.append(f"Arguments of '{words[0]}' run another program")

        warnings.extend(text for text in problems if text not in warnings)
        return bool(problems or CommandWhitelist.has_suspicious_params(command))

    @staticmethod
    def _describe(command: str) -> dict[str, Any]:
        """Describe a command for the log without its arguments."""
        words = command.split()
        return {"program": words[0] if words else "", "length": len(command)}

    def _handle_blocked_pattern(
        self,
        processed_command: str,
        blocked_pattern: re.Pattern[str],
        warnings: list[str],
        context: dict[str, Any] | None,
    ) -> tuple[CommandValidationResult, str, list[str]] | None:
        """Handle commands that match blocked patterns."""
        error_msg = f"Command contains dangerous pattern: {blocked_pattern.pattern}"
        warnings.append(error_msg)
        if self.policy == SecurityPolicy.BLOCK:
            self._log_security_event(
                "COMMAND_BLOCKED",
                {
                    **self._describe(processed_command),
                    "reason": "dangerous_pattern",
                    "pattern": blocked_pattern.pattern,
                    "context": sorted(context or {}),
                },
            )
            return CommandValidationResult.REJECTED, "", warnings
        if self.policy == SecurityPolicy.ESCAPE:
            processed_command = self._escape_dangerous_chars(processed_command)
            warnings.append("Dangerous characters escaped (legacy behavior)")
            return CommandValidationResult.ALLOWED, processed_command, warnings
        return None

    def _handle_not_whitelisted(
        self,
        processed_command: str,
        base_command: str,
        warnings: list[str],
        context: dict[str, Any] | None,
    ) -> tuple[CommandValidationResult, str, list[str]] | None:
        """Handle commands that are not whitelisted."""
        warnings.append(f"Command '{base_command}' not in allowed commands list")
        if self.policy == SecurityPolicy.BLOCK:
            self._log_security_event(
                "COMMAND_BLOCKED",
                {
                    **self._describe(processed_command),
                    "reason": "not_whitelisted",
                    "base_command": base_command,
                    "context": sorted(context or {}),
                },
            )
            return CommandValidationResult.REJECTED, "", warnings
        if self.policy == SecurityPolicy.ESCAPE:
            processed_command = self._escape_dangerous_chars(processed_command)
            warnings.append("Dangerous characters escaped (legacy behavior)")
            return CommandValidationResult.ALLOWED, processed_command, warnings
        return None

    def _process_blocked_patterns(
        self,
        processed_command: str,
        warnings: list[str],
        context: dict[str, Any] | None,
    ) -> tuple[CommandValidationResult, str, list[str]] | None:
        has_blocked, blocked_pattern = CommandWhitelist.has_blocked_pattern(
            processed_command
        )
        if has_blocked and blocked_pattern is not None:
            return self._handle_blocked_pattern(
                processed_command, blocked_pattern, warnings, context
            )
        if has_blocked:
            warnings.append("Blocked pattern detected but pattern was unavailable")
            return CommandValidationResult.REJECTED, processed_command, warnings
        return None

    def _record_suspicious_params(
        self, processed_command: str, warnings: list[str]
    ) -> None:
        suspicious_patterns = CommandWhitelist.has_suspicious_params(processed_command)
        if suspicious_patterns:
            warnings.extend(
                f"Suspicious parameter detected: {pattern}"
                for pattern in suspicious_patterns
            )

    def _process_whitelist(
        self,
        processed_command: str,
        warnings: list[str],
        context: dict[str, Any] | None,
    ) -> tuple[CommandValidationResult, str, list[str]] | None:
        base_command = (
            processed_command.split(maxsplit=1)[0]
            if processed_command.split()
            else "unknown"
        )
        if (
            self.policy == SecurityPolicy.BLOCK
            and base_command in CommandWhitelist.DEVELOPMENT_COMMANDS
            and self.security_level != SecurityLevel.PERMISSIVE
        ):
            warnings.append(f"Command '{base_command}' not in allowed commands list")

        if base_command not in self.allowed_commands:
            return self._handle_not_whitelisted(
                processed_command, base_command, warnings, context
            )
        return None

    def _apply_security_policy(
        self, processed_command: str, warnings: list[str]
    ) -> tuple[CommandValidationResult, str, list[str]]:
        """Apply security policy based on warnings."""
        if self.policy == SecurityPolicy.SANITIZE:
            processed_command = self._sanitize_command(processed_command)
            warnings.append("Command sanitized for safety")
            return CommandValidationResult.MODIFIED, processed_command, warnings
        if self.policy == SecurityPolicy.WARN:
            warnings.append("Command allowed with warnings (policy=WARN)")
            return CommandValidationResult.ALLOWED, processed_command, warnings
        if self.policy == SecurityPolicy.ESCAPE:
            escaped_command = self._escape_dangerous_chars(processed_command)
            if escaped_command != processed_command:
                warnings.append("Dangerous characters escaped (policy=ESCAPE)")
            return CommandValidationResult.ALLOWED, escaped_command, warnings
        return CommandValidationResult.ALLOWED, processed_command, warnings

    def validate_command_args(
        self, command: str, args: list[str] | tuple[str, ...]
    ) -> tuple[CommandValidationResult, str, list[str]]:
        """Validate command with separate arguments (safer approach).

        Args:
            command: Base command to execute
            args: List of arguments to pass to the command

        Returns:
            Tuple of (validation_result, full_command, warnings)
        """
        # A single string would be checked letter by letter.
        if not isinstance(args, (list, tuple)) or not all(
            isinstance(arg, str) for arg in args
        ):
            problem = "Arguments must be a list of text"
            return CommandValidationResult.REJECTED, "", [problem]

        base_result, base_command, warnings = self.validate_command(
            command, {"args": args}
        )
        if base_result == CommandValidationResult.REJECTED:
            return CommandValidationResult.REJECTED, "", warnings

        argument_warnings = []
        if CommandWhitelist.runs_program(" ".join([command, *args])):
            argument_warnings.append(f"Arguments of '{command}' run another program")
        for position, arg in enumerate(args):
            argument_warnings.extend(self._validate_argument(arg, position))
        warnings.extend(argument_warnings)

        if argument_warnings and self.policy == SecurityPolicy.BLOCK:
            return CommandValidationResult.REJECTED, "", warnings

        if self.policy == SecurityPolicy.SANITIZE:
            args = [self._sanitize_argument(arg) for arg in args]
        full_command = " ".join([base_command, *map(shlex.quote, args)])
        return CommandValidationResult.ALLOWED, full_command, warnings

    def create_safe_process(
        self, command: str, args: list[str] | None = None, **kwargs: Any
    ) -> tuple[bool, subprocess.Popen[str] | None, list[str]]:
        """Create a safe subprocess.Popen with validation.

        Args:
            command: Command to execute
            args: Command arguments (safer than passing command string)
            **kwargs: Additional arguments for subprocess.Popen

        Returns:
            Tuple of (success, process, warnings)
        """
        warnings: list[str] = []

        if args is not None:
            # Use argument-based validation (safer)
            result, full_command, cmd_warnings = self.validate_command_args(
                command, args
            )
        else:
            # Fallback to string validation
            result, full_command, cmd_warnings = self.validate_command(command)

        warnings.extend(cmd_warnings)

        if result == CommandValidationResult.REJECTED:
            return False, None, warnings

        try:
            # Set safe defaults
            safe_kwargs: dict[str, Any] = {
                "shell": False,  # Never use shell with argument lists
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "text": True,
            }
            if kwargs:
                # Without ``cwd=`` or ``env=`` the process would do something
                # else than the caller asked for, so it is not started.
                raise TypeError(
                    "create_safe_process does not accept custom subprocess "
                    f"options; got {sorted(kwargs)!r}"
                )

            # Create process with validated command
            process: subprocess.Popen[str]
            if args is not None:
                process = subprocess.Popen([command, *args], **safe_kwargs)
            else:
                # For string commands, use safe parsing
                parsed_args = shlex.split(full_command)
                process = subprocess.Popen(parsed_args, **safe_kwargs)

            self._log_security_event(
                "PROCESS_CREATED",
                {
                    **self._describe(full_command),
                    "pid": process.pid,
                    "security_level": self.security_level.value,
                },
            )

            return True, process, warnings

        except Exception as exc:
            error_msg = f"Failed to create process: {exc}"
            warnings.append(error_msg)
            self._log_security_event(
                "PROCESS_CREATION_FAILED",
                {
                    **self._describe(full_command),
                    "error": str(exc),
                    "security_level": self.security_level.value,
                },
            )
            return False, None, warnings

    def _validate_argument(self, arg: str, position: int) -> list[str]:
        """Validate a single command argument."""
        warnings: list[str] = []

        # Check for injection patterns in argument
        injection_patterns = [";", "&", "|", "`", "$(", "${", ">", "<", "*"]
        warnings.extend(
            f"Argument {position} contains injection character: {pattern}"
            for pattern in injection_patterns
            if pattern in arg
        )

        if "--checkpoint-action" in arg:
            warnings.append(f"Argument {position} makes the program run another one")

        # Check for path traversal
        if "../" in arg or "..\\" in arg:
            warnings.append(f"Argument {position} contains path traversal: {arg[:50]}")

        # Check for suspicious file paths
        dangerous_paths = ["/etc/", "/proc/", "/sys/", "/dev/", "C:\\Windows\\System32"]
        warnings.extend(
            f"Argument {position} accesses dangerous path: {path}"
            for path in dangerous_paths
            if path in arg.lower()
        )

        return warnings

    def _sanitize_command(self, command: str) -> str:
        """Sanitize a command string."""
        # Remove dangerous patterns entirely
        sanitized = command

        # Remove command substitution
        sanitized = re.sub(r"\$\([^)]*\)", "", sanitized)
        sanitized = re.sub(r"`[^`]*`", "", sanitized)

        # Keep the first command only, without its redirections
        return re.split(r"[;&|\r\n]|(?:\s\d+)?(?:>|<\()", sanitized, maxsplit=1)[
            0
        ].strip()

    def _sanitize_argument(self, arg: str) -> str:
        """Sanitize a command argument."""
        # Remove dangerous characters
        dangerous_chars = [";", "&", "|", "`", "$", "<", ">", "*"]
        sanitized = arg

        for char in dangerous_chars:
            sanitized = sanitized.replace(char, "")

        return sanitized

    def _escape_dangerous_chars(self, command: str) -> str:
        """Escape dangerous characters (legacy behavior)."""
        return escape_shell_characters(command, DANGEROUS_CHARACTERS)

    def _log_security_event(self, event_type: str, details: dict[str, Any]) -> None:
        """Log security event for audit purposes."""
        if not self.enable_audit_logging:
            return

        logger.warning(
            "Security Event: %s - %s",
            event_type,
            " | ".join(f"{k}={v}" for k, v in details.items()),
        )


# Convenience functions for backward compatibility
def create_command_validator(
    security_level: SecurityLevel = SecurityLevel.STANDARD,
    policy: SecurityPolicy = SecurityPolicy.BLOCK,
    **kwargs: Any,
) -> CommandValidator:
    """Create a CommandValidator with sensible defaults."""
    return CommandValidator(security_level=security_level, policy=policy, **kwargs)


def validate_command_safely(
    command: str,
    security_level: SecurityLevel = SecurityLevel.STANDARD,
    policy: SecurityPolicy = SecurityPolicy.BLOCK,
    context: dict[str, Any] | None = None,
) -> tuple[bool, str, list[str]]:
    """Validate a command using default settings.

    Args:
        command: Command to validate
        security_level: Security validation level
        policy: Security policy for handling issues
        context: Additional context

    Returns:
        Tuple of (is_safe, processed_command, warnings)
    """
    validator = CommandValidator(security_level=security_level, policy=policy)
    result, processed_command, warnings = validator.validate_command(command, context)

    is_safe = result in [
        CommandValidationResult.ALLOWED,
        CommandValidationResult.MODIFIED,
    ]
    return is_safe, processed_command, warnings


def get_safe_execution_allowed_commands(security_level: SecurityLevel) -> set[str]:
    """Get the list of commands allowed for safe execution."""
    return CommandWhitelist.get_allowed_commands(security_level)


# Export main classes and functions
__all__ = [
    "DANGEROUS_CHARACTERS",
    "CommandValidationResult",
    "CommandValidator",
    "CommandWhitelist",
    "SecurityPolicy",
    "create_command_validator",
    "escape_shell_characters",
    "get_safe_execution_allowed_commands",
    "validate_command_safely",
]
