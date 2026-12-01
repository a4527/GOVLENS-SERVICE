"""Validate common list parameters."""

from apps.backend.jobs.errors import RequestValidationError

DEFAULT_PAGE_LIMIT = 25
MAX_PAGE_LIMIT = 100


def page_limit(value: object) -> int:
    if value is None:
        return DEFAULT_PAGE_LIMIT
    if isinstance(value, bool):
        raise RequestValidationError("limit must be an integer")
    if isinstance(value, str):
        try:
            value = int(value)
        except ValueError:
            raise RequestValidationError("limit must be an integer") from None
    if not isinstance(value, int) or not 1 <= value <= MAX_PAGE_LIMIT:
        raise RequestValidationError(f"limit must be an integer from 1 through {MAX_PAGE_LIMIT}")
    return value


def page_cursor(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise RequestValidationError("cursor must be a non-empty string")
    return value
