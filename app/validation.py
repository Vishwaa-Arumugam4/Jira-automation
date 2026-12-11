"""Shared error type for application input and configuration errors."""


class InputValidationError(ValueError):
    """An actionable input error that callers may report without a traceback."""
