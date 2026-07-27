"""Project-owned client errors used outside the Click parser boundary."""

from __future__ import annotations


class CliParseExit(Exception):
    """Raised when CLI parsing completed with an intentional exit."""

    def __init__(self, exit_code: int = 0) -> None:
        super().__init__(exit_code)
        self.exit_code = exit_code


class CliParseError(Exception):
    """Raised when CLI parsing fails."""

    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


class CommandError(Exception):
    """Raised when command execution cannot complete."""

    def __init__(self, message: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code
