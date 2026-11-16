"""Unit tests for the LLM gateway.

All provider traffic is mocked with ``httpx.MockTransport`` — no test in this
file (or anywhere in the unit suite) touches the real Groq API.
"""

import logging

import httpx
import pytest

from app.core.config import Settings
from app.core.logging import JsonFormatter
from app.integrations import llm_gateway as gw
from app.integrations.llm_gateway import (
    LLMAuthError,
    LLMBadRequestError,
    LLMConfigurationError,
    LLMConnectionError,
    LlmGateway,
    LLMModelUnavailableError,
    LLMRateLimitError,
    LLMResponseError,
    LLMServiceUnavailableError,
)


def make_gateway(
    handler,  # noqa: ANN001 - httpx.MockTransport-compatible callable
    *,
    max_retries: int = 2,
) -> LlmGateway:
    return LlmGateway(
        provider="groq",
        api_key="test-key",
        base_url="https://api.groq.com/openai/v1",
        model="test-model",
        max_retries=max_retries,
        timeout=5.0,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


def completion_body(content: str = "hello", model: str = "test-model") -> dict:
    return {
        "id": "chatcmpl-1",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def groq_error(message: str) -> dict:
    return {"error": {"message": message, "type": "invalid_request_error", "code": "bad"}}


async def test_complete_returns_content_and_usage() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=completion_body("research summary"))

    async with make_gateway(handler) as gateway:
        response = await gateway.complete(
            [{"role": "user", "content": "summarize this"}], max_tokens=100
        )

    assert response.content == "research summary"
    assert response.model == "test-model"
    assert (response.prompt_tokens, response.completion_tokens) == (10, 5)
    assert response.total_tokens == 15
    assert response.finish_reason == "stop"
    request = calls[0]
    assert request.url.host == "api.groq.com"
    assert request.url.path == "/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    body = request.read()
    assert b"test-model" in body


async def test_complete_uses_default_model_and_json_mode() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payload = request.read()
        seen["payload"] = payload
        return httpx.Response(200, json=completion_body('{"ok": true}'))

    async with make_gateway(handler) as gateway:
        response = await gateway.complete([{"role": "user", "content": "plan"}], json_mode=True)

    assert response.content == '{"ok": true}'
    assert b'"response_format":{"type":"json_object"}' in seen["payload"]  # type: ignore[operator]


async def test_auth_error_not_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(401, json=groq_error("invalid api key"))

    async with make_gateway(handler, max_retries=3) as gateway:
        with pytest.raises(LLMAuthError, match="invalid api key"):
            await gateway.complete([{"role": "user", "content": "hi"}])

    assert len(calls) == 1  # auth failures must never be retried


async def test_rate_limit_retries_then_raises_with_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            429, json=groq_error("rate limit exceeded"), headers={"retry-after": "7"}
        )

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(gw.asyncio, "sleep", fake_sleep)

    async with make_gateway(handler, max_retries=2) as gateway:
        with pytest.raises(LLMRateLimitError) as excinfo:
            await gateway.complete([{"role": "user", "content": "hi"}])

    assert excinfo.value.retry_after == 7.0
    assert len(calls) == 3  # 1 initial + 2 retries
    assert sleeps == [7.0, 7.0]  # honors Retry-After over exponential backoff


async def test_model_unavailable_not_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(404, json=groq_error("model not found"))

    async with make_gateway(handler, max_retries=3) as gateway:
        with pytest.raises(LLMModelUnavailableError, match="model not found"):
            await gateway.complete([{"role": "user", "content": "hi"}], model="retired-model")

    assert len(calls) == 1


async def test_bad_request_not_retried() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json=groq_error("messages must be non-empty"))

    async with make_gateway(handler) as gateway:
        with pytest.raises(LLMBadRequestError, match="non-empty"):
            await gateway.complete([])


async def test_server_error_retries_then_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503, json=groq_error("service overloaded"))

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(gw.asyncio, "sleep", fake_sleep)

    async with make_gateway(handler, max_retries=2) as gateway:
        with pytest.raises(LLMServiceUnavailableError, match="503"):
            await gateway.complete([{"role": "user", "content": "hi"}])

    assert len(calls) == 3
    assert sleeps == [0.5, 1.0]  # exponential backoff, capped by _MAX_BACKOFF_SECONDS


async def test_transport_error_retries_then_raises() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ConnectError("connection refused", request=request)

    async with make_gateway(handler, max_retries=1) as gateway:
        with pytest.raises(LLMConnectionError, match="connection refused"):
            await gateway.complete([{"role": "user", "content": "hi"}])

    assert len(calls) == 2


async def test_backoff_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json=groq_error("still down"))

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(gw.asyncio, "sleep", fake_sleep)

    async with make_gateway(handler, max_retries=5) as gateway:
        with pytest.raises(LLMServiceUnavailableError):
            await gateway.complete([{"role": "user", "content": "hi"}])

    assert sleeps == [0.5, 1.0, 2.0, 4.0, 8.0]  # cap is 10s; max backoff never exceeded


async def test_malformed_success_response_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    async with make_gateway(handler) as gateway:
        with pytest.raises(LLMResponseError, match="no choices"):
            await gateway.complete([{"role": "user", "content": "hi"}])


async def test_list_models_returns_ids() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/openai/v1/models"
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [{"id": "openai/gpt-oss-120b"}, {"id": "qwen/qwen3.8-27b"}],
            },
        )

    async with make_gateway(handler) as gateway:
        models = await gateway.list_models()

    assert models == ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]


# --------------------------------------------------------------------- factory


def test_from_settings_builds_groq_gateway() -> None:
    settings = Settings(_env_file=None, llm_provider="groq", groq_api_key="sk-test")  # type: ignore[call-arg]
    gateway = LlmGateway.from_settings(settings)
    assert gateway.provider == "groq"
    assert gateway.default_model == "openai/gpt-oss-120b"


def test_from_settings_missing_key_raises() -> None:
    settings = Settings(_env_file=None, llm_provider="groq", groq_api_key=None)  # type: ignore[call-arg]
    with pytest.raises(LLMConfigurationError, match="groq_api_key is not set"):
        LlmGateway.from_settings(settings)


def test_from_settings_unknown_provider_raises() -> None:
    settings = Settings(_env_file=None, llm_provider="anthropic", groq_api_key="sk-test")  # type: ignore[call-arg]
    with pytest.raises(LLMConfigurationError, match="unknown LLM provider"):
        LlmGateway.from_settings(settings)


def test_gateway_requires_key_and_model() -> None:
    with pytest.raises(LLMConfigurationError, match="no API key"):
        LlmGateway(
            provider="groq", api_key="", base_url="https://api.groq.com/openai/v1", model="m"
        )
    with pytest.raises(LLMConfigurationError, match="no default model"):
        LlmGateway(
            provider="groq", api_key="k", base_url="https://api.groq.com/openai/v1", model=""
        )


def test_groq_api_key_is_redacted_in_logs() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="msg",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {"groq_api_key": "gsk-super-secret", "model": "openai/gpt-oss-120b"}  # type: ignore[attr-defined]
    out = formatter.format(record)
    assert "gsk-super-secret" not in out
    assert '"groq_api_key": "[REDACTED]"' in out
