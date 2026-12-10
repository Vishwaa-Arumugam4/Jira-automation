"""Shared input checks. Validation errors never include supplied credentials."""

from string import ascii_uppercase, digits
import unicodedata


class InputValidationError(ValueError):
    """An actionable input error that callers may report without a traceback."""


def validate_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputValidationError(f"{name} must be a non-empty string.")
    if value != value.strip():
        raise InputValidationError(f"{name} must not have surrounding whitespace.")
    if any(unicodedata.category(character) in ("Cc", "Zl", "Zp") for character in value):
        raise InputValidationError(f"{name} must be a single line without control characters.")
    return value


def validate_issue_key(value: object, name: str = "issue_id") -> str:
    key = validate_text(value, name)
    project, _, number = key.partition("-")
    valid_project = (
        bool(project)
        and project[0] in ascii_uppercase
        and set(project).issubset(ascii_uppercase + digits + "_")
    )
    valid_number = number.isascii() and number.isdecimal() and not number.startswith("0")
    if not valid_project or not valid_number:
        raise InputValidationError(
            f"{name} must be a Jira issue key such as APP-123 (positive issue number)."
        )
    return key
