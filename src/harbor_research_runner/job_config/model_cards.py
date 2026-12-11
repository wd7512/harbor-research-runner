from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ModelCard:
    id: str
    upstream_model: str
    api: str
    endpoints: list[str]
    key_env: list[str]
    tokens_per_minute: int | None
    pricing: dict[str, float]
    variants: dict
    withdrawn: bool
    reason: str | None
    default_variant: str | None = None
    request: dict | None = None
    sampling: dict | None = None
    limits: dict | None = None


class ModelCardError(ValueError):
    pass


_CARD_ROOT = Path(__file__).parent / "model_cards"
_FIELDS = {
    "id",
    "upstream_model",
    "api",
    "endpoints",
    "key_env",
    "tokens_per_minute",
    "pricing",
    "variants",
    "withdrawn",
    "reason",
    "default_variant",
    "request",
    "sampling",
    "limits",
}
_OPTIONAL_FIELDS = {"default_variant", "request", "sampling", "limits"}
_SAMPLING_KEYS = {"temperature", "top_p"}
_LIMIT_KEYS = {"context", "output"}


def _card_relative_path(model_id: str) -> Path:
    return Path(f"{model_id.replace(':', '__colon__')}.json")


def load_card(model_id: str, extra_dir: Path | None = None) -> ModelCard:
    relative_path = _card_relative_path(model_id)
    path = _CARD_ROOT / relative_path
    if not path.is_file() and extra_dir is not None:
        path = extra_dir / relative_path
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelCardError(f"could not read model card {model_id!r}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ModelCardError(f"model card {model_id!r} must be a JSON object")
    unknown = sorted(set(raw) - _FIELDS)
    if unknown:
        raise ModelCardError(f"unknown model card key(s): {', '.join(unknown)}")
    missing = sorted(_FIELDS - _OPTIONAL_FIELDS - set(raw))
    if missing:
        raise ModelCardError(f"model card missing required field(s): {', '.join(missing)}")
    if raw["id"] != model_id:
        raise ModelCardError(f"model card id {raw['id']!r} does not match {model_id!r}")
    if raw["api"] not in {"chat", "responses"}:
        raise ModelCardError("model card api must be chat or responses")
    if not isinstance(raw["endpoints"], list) or any(
        not isinstance(x, str) for x in raw["endpoints"]
    ):
        raise ModelCardError("model card endpoints must be a list of strings")
    if not isinstance(raw["key_env"], list) or any(not isinstance(x, str) for x in raw["key_env"]):
        raise ModelCardError("model card key_env must be a list of strings")
    if raw["tokens_per_minute"] is not None and (
        not isinstance(raw["tokens_per_minute"], int) or isinstance(raw["tokens_per_minute"], bool)
    ):
        raise ModelCardError("model card tokens_per_minute must be an integer or null")
    pricing = raw["pricing"]
    pricing_fields = {"input", "output", "cached_read"}
    if not isinstance(pricing, dict) or set(pricing) != pricing_fields:
        raise ModelCardError("model card pricing must have input, output, and cached_read")
    if any(
        not isinstance(value, (int, float)) or isinstance(value, bool) for value in pricing.values()
    ):
        raise ModelCardError("model card pricing values must be numbers")
    variants = raw["variants"]
    if not isinstance(variants, dict):
        raise ModelCardError("model card variants must be a mapping")
    for variant_id, settings in variants.items():
        if not variant_id:
            raise ModelCardError("model card has an empty variant id")
        if not isinstance(settings, dict):
            raise ModelCardError(f"model card variant {variant_id!r} must be a dictionary")
        if not settings:
            raise ModelCardError(f"model card variant {variant_id!r} has empty settings")
    default_variant = raw.get("default_variant")
    if default_variant is not None:
        if not isinstance(default_variant, str):
            raise ModelCardError("model card default_variant must be a string or null")
        if not variants:
            raise ModelCardError(
                f"model card names default_variant {default_variant!r} but declares no variants"
            )
        if default_variant not in variants:
            raise ModelCardError(
                f"model card names default_variant {default_variant!r}, "
                "which is not a declared variant"
            )
    if not isinstance(raw["withdrawn"], bool):
        raise ModelCardError("model card withdrawn must be a boolean")
    if raw["reason"] is not None and not isinstance(raw["reason"], str):
        raise ModelCardError("model card reason must be a string or null")
    request = raw.get("request")
    if "request" in raw:
        if not isinstance(request, dict):
            raise ModelCardError("model card request must be an object")
        unknown_request = sorted(
            set(request)
            - {
                "drop_message_fields",
                "drop_request_keys",
                "max_tokens_cap",
                "headers",
                "session_header",
            }
        )
        if unknown_request:
            raise ModelCardError(f"unknown request key(s): {', '.join(unknown_request)}")
        if "drop_message_fields" in request and (
            not isinstance(request["drop_message_fields"], list)
            or any(
                not isinstance(value, str) or not value for value in request["drop_message_fields"]
            )
        ):
            raise ModelCardError("request drop_message_fields must be a list of non-empty strings")
        if "drop_request_keys" in request and (
            not isinstance(request["drop_request_keys"], list)
            or any(
                not isinstance(value, str) or not value for value in request["drop_request_keys"]
            )
        ):
            raise ModelCardError("request drop_request_keys must be a list of non-empty strings")
        if "drop_request_keys" in request:
            forbidden = {"model", "messages", "input", "stream"}
            listed_forbidden = forbidden & set(request["drop_request_keys"])
            if listed_forbidden:
                key = sorted(listed_forbidden)[0]
                raise ModelCardError(f"request drop_request_keys cannot include {key!r}")
        if "max_tokens_cap" in request:
            cap = request["max_tokens_cap"]
            if cap is not None and (not isinstance(cap, int) or isinstance(cap, bool) or cap <= 0):
                raise ModelCardError("request max_tokens_cap must be a positive integer or null")
        if "headers" in request:
            headers = request["headers"]
            if not isinstance(headers, dict) or any(
                not isinstance(name, str) or not name or not isinstance(value, str) or not value
                for name, value in headers.items()
            ):
                raise ModelCardError(
                    "request headers must map non-empty strings to non-empty strings"
                )
            session_header = request.get("session_header")
            forbidden = {"authorization", "content-type"}
            if isinstance(session_header, str):
                forbidden.add(session_header.lower())
            if any(name.lower() in forbidden for name in headers):
                raise ModelCardError("request headers cannot include reserved headers")
        if "session_header" in request:
            session_header = request["session_header"]
            if session_header is not None and (
                not isinstance(session_header, str) or not session_header
            ):
                raise ModelCardError("request session_header must be a non-empty string or null")
    if not isinstance(raw["upstream_model"], str) or not isinstance(raw["id"], str):
        raise ModelCardError("model card id and upstream_model must be strings")
    if "sampling" in raw and raw["sampling"] is not None:
        _check_sampling(raw["sampling"], request)
    if "limits" in raw and raw["limits"] is not None:
        _check_limits(raw["limits"])
    return ModelCard(**raw)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_sampling(sampling: object, request: dict | None) -> None:
    if not isinstance(sampling, dict):
        raise ModelCardError("model card sampling must be an object")
    unknown = sorted(set(sampling) - _SAMPLING_KEYS)
    if unknown:
        raise ModelCardError(f"unknown sampling key(s): {', '.join(unknown)}")
    if "temperature" in sampling and (
        not _is_number(sampling["temperature"]) or sampling["temperature"] < 0
    ):
        raise ModelCardError("sampling temperature must be a number of at least 0")
    if "top_p" in sampling and (
        not _is_number(sampling["top_p"]) or not 0 < sampling["top_p"] <= 1
    ):
        raise ModelCardError("sampling top_p must be a number above 0 and at most 1")
    dropped = (
        set(request["drop_request_keys"]) if request and "drop_request_keys" in request else set()
    )
    clash = sorted(dropped & set(sampling))
    if clash:
        raise ModelCardError(f"sampling sets key(s) the card also drops: {', '.join(clash)}")


def _check_limits(limits: object) -> None:
    if not isinstance(limits, dict) or set(limits) != _LIMIT_KEYS:
        raise ModelCardError("model card limits must have context and output")
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value <= 0
        for value in limits.values()
    ):
        raise ModelCardError("model card limits must be positive integers")
    if limits["output"] > limits["context"]:
        raise ModelCardError("model card limits output cannot exceed context")
