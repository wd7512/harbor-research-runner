"""Canonical token-usage alias map for chat and Responses shapes."""

from __future__ import annotations

import logging
from typing import Any

from harbor_research_runner import defaults

logger = logging.getLogger(__name__)


def as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        logger.warning("ignoring non-numeric usage value %r", value)
        return 0


def as_optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        logger.warning("ignoring non-numeric usage value %r", value)
        return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def normalize_usage_dict(raw: Any) -> dict[str, Any]:
    """Coerce an already-extracted usage dict to ledger fields."""
    raw = _as_dict(raw)
    prompt_details = _as_dict(raw.get("prompt_tokens_details"))
    input_details = _as_dict(raw.get("input_tokens_details"))
    if "cached_read_tokens" in raw or "cache_read_tokens" in raw:
        cached = raw.get("cached_read_tokens")
        if cached is None:
            cached = raw.get("cache_read_tokens", defaults.PROXY_CACHE_READ_TOKENS)
    else:
        cached = prompt_details.get("cached_tokens")
        if cached is None:
            cached = input_details.get("cached_tokens", defaults.PROXY_CACHE_READ_TOKENS)
    return {
        "prompt_tokens": as_optional_int(
            raw.get("prompt_tokens")
            if raw.get("prompt_tokens") is not None
            else raw.get("input_tokens")
        ),
        "completion_tokens": as_optional_int(
            raw.get("completion_tokens")
            if raw.get("completion_tokens") is not None
            else raw.get("output_tokens")
        ),
        "cached_read_tokens": as_int(cached),
        "prompt_chars": as_int(raw.get("prompt_chars", defaults.PROXY_PROMPT_CHARS)),
        "completion_chars": as_int(raw.get("completion_chars", defaults.PROXY_COMPLETION_CHARS)),
    }


def normalize_usage(obj: Any) -> dict[str, Any] | None:
    """Normalize a response envelope to ledger fields, None when absent."""
    if not isinstance(obj, dict):
        return None
    raw = obj.get("usage")
    if not isinstance(raw, dict):
        response = obj.get("response")
        raw = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(raw, dict):
        return None
    return normalize_usage_dict(raw)
