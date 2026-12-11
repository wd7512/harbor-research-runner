from harbor_research_runner.model_proxy.adapters.responses import (
    ResponsesAdapter,
    chat_to_responses,
)
from harbor_research_runner.model_proxy.shaping import request_keys_to_drop, shape_request


def test_groq_chat_drops_configured_message_fields_and_clamps_token_limits():
    body = {
        "model": "groq/model",
        "messages": [
            {"role": "user", "content": "question"},
            {"role": "assistant", "content": "answer", "reasoning_content": "thinking"},
        ],
        "max_tokens": 999_999,
        "max_completion_tokens": 16_384,
        "temperature": 0.2,
    }
    card = {
        "request": {
            "drop_message_fields": ["reasoning_content"],
            "max_tokens_cap": 128,
        }
    }

    shaped = shape_request(body, card)

    assert shaped == {
        "model": "groq/model",
        "messages": [
            {"role": "user", "content": "question"},
            {"role": "assistant", "content": "answer"},
        ],
        "max_tokens": 128,
        "max_completion_tokens": 128,
        "temperature": 0.2,
    }
    assert body["messages"][1]["reasoning_content"] == "thinking"
    assert body["max_tokens"] == 999_999


def test_request_shaping_leaves_payload_unchanged_when_request_is_absent():
    body = {"messages": [{"role": "assistant", "reasoning_content": "keep"}], "max_tokens": 999_999}

    assert shape_request(body, {}) == body


def test_request_shaping_leaves_non_message_shapes_unchanged():
    body = {"messages": "not-a-list"}

    assert shape_request(body, {"request": {"drop_message_fields": ["reasoning_content"]}}) == body


def test_request_shaping_clamps_responses_output_token_field():
    outbound, _ = ResponsesAdapter().build_request(
        {"messages": [{"role": "user", "content": "question"}], "max_tokens": 999_999},
        "wire-model",
    )

    assert outbound["max_output_tokens"] == 999_999
    assert shape_request(outbound, {"request": {"max_tokens_cap": 128}}) == {
        "model": "wire-model",
        "input": [{"role": "user", "content": "question"}],
        "max_output_tokens": 128,
    }


def test_request_shaping_leaves_responses_adapter_output_unclamped_without_card_request():
    outbound, _ = ResponsesAdapter().build_request(
        {"messages": [{"role": "user", "content": "question"}], "max_tokens": 999_999},
        "wire-model",
    )

    assert shape_request(outbound, {}) == outbound


def test_request_shaping_clamps_each_supported_token_field_only_above_the_cap():
    for key in ("max_tokens", "max_completion_tokens", "max_output_tokens"):
        assert shape_request({key: 129}, {"request": {"max_tokens_cap": 128}}) == {key: 128}
        assert shape_request({key: 128}, {"request": {"max_tokens_cap": 128}}) == {key: 128}
        assert shape_request({key: 100}, {"request": {"max_tokens_cap": 128}}) == {key: 100}
    assert shape_request({"max_tokens": 999}, {"request": {"max_tokens_cap": None}}) == {
        "max_tokens": 999
    }


def test_request_shaping_passes_non_integer_token_fields_through():
    for key in ("max_tokens", "max_completion_tokens", "max_output_tokens"):
        for value in ("999", 999.0, True, False, None, [999]):
            body = {key: value}
            assert shape_request(body, {"request": {"max_tokens_cap": 128}}) == body


def test_request_shaping_drops_luna_keys_from_translated_opencode_body():
    chat_body = {
        "model": "opencodego/gpt-6-luna",
        "messages": [{"role": "user", "content": "question"}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0.6,
        "top_p": 0.95,
        "tools": [{"type": "function", "function": {"name": "lookup"}}],
        "max_tokens": 4096,
    }
    outbound = chat_to_responses(chat_body, "gpt-6-luna")

    shaped = shape_request(outbound, {"request": {"drop_request_keys": ["temperature", "top_p"]}})

    assert shaped == {
        "model": "gpt-6-luna",
        "input": [{"role": "user", "content": "question"}],
        "stream": True,
        "tools": [{"type": "function", "name": "lookup"}],
        "max_output_tokens": 4096,
    }
    assert "temperature" not in shaped
    assert "top_p" not in shaped


def test_request_shaping_reports_only_present_card_declared_keys():
    body = {"temperature": 0.6}

    assert request_keys_to_drop(
        body, {"request": {"drop_request_keys": ["temperature", "top_p"]}}
    ) == ["temperature"]
    assert request_keys_to_drop(body, {"request": {"drop_request_keys": ["top_p"]}}) == []


def test_card_sampling_overrides_what_the_harness_sent():
    body = {"model": "m", "messages": [], "temperature": 0.6, "top_p": 0.95}

    shaped = shape_request(body, {"sampling": {"temperature": 1.0, "top_p": 0.9}})

    assert shaped["temperature"] == 1.0
    assert shaped["top_p"] == 0.9
    assert body["temperature"] == 0.6


def test_card_sampling_is_added_when_the_harness_sent_none():
    shaped = shape_request({"model": "m", "messages": []}, {"sampling": {"temperature": 0.3}})

    assert shaped == {"model": "m", "messages": [], "temperature": 0.3}


def test_empty_card_sampling_leaves_the_body_unchanged():
    body = {"model": "m", "messages": [], "temperature": 0.6}

    assert shape_request(body, {"sampling": {}}) == body


def test_card_sampling_applies_after_request_shaping():
    card = {"request": {"drop_request_keys": ["top_p"]}, "sampling": {"temperature": 0.2}}

    shaped = shape_request({"model": "m", "top_p": 0.5, "temperature": 0.9}, card)

    assert shaped == {"model": "m", "temperature": 0.2}
