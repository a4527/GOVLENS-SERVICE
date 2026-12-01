"""Continuation keys bound to a customer and sort key prefix."""

import base64
import json
from collections.abc import Mapping

from apps.backend.repositories.errors import StoredDataError


class InvalidPageCursor(ValueError):
    """A malformed continuation key or one outside the current query scope."""


def encode_cursor(value: object, customer_id: str, prefix: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise StoredDataError("page cursor is invalid")
    pk, sk = value.get("PK"), value.get("SK")
    if pk != f"CUSTOMER#{customer_id}" or not isinstance(sk, str) or not sk.startswith(prefix):
        raise StoredDataError("page cursor is outside scope")
    raw = json.dumps({"PK": pk, "SK": sk}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None, customer_id: str, prefix: str) -> dict[str, str] | None:
    if cursor is None:
        return None
    if not isinstance(cursor, str) or not cursor.strip():
        raise InvalidPageCursor("cursor must be a non-empty string or None")
    try:
        padding = "=" * (-len(cursor) % 4)
        value = json.loads(base64.urlsafe_b64decode(cursor + padding))
    except (UnicodeDecodeError, ValueError):
        raise InvalidPageCursor("cursor is invalid") from None
    if not isinstance(value, dict) or set(value) != {"PK", "SK"}:
        raise InvalidPageCursor("cursor is invalid")
    pk, sk = value.get("PK"), value.get("SK")
    # A cursor is client-supplied. Without this check a caller could hand back another
    # customer's key and page through their records under their own token.
    if pk != f"CUSTOMER#{customer_id}" or not isinstance(sk, str) or not sk.startswith(prefix):
        raise InvalidPageCursor("cursor is outside the customer scope")
    return {"PK": pk, "SK": sk}
