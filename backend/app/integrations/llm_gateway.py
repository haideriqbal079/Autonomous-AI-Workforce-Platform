"""Shared LLM Gateway — the ONLY path through which agents reach an LLM provider.

Speaks the OpenAI-compatible Chat Completions REST contract over ``httpx``, so
any OpenAI-compatible provider works (Groq today; OpenRouter/OpenAI later) by
changing configuration, not code. Agents never import provider SDKs and never
build HTTP calls themselves — they receive a gateway instance.

Configuration (all from environment, see root ``.env.example``):

- ``LLM_PROVIDER``    provider name (default ``groq``)
- ``GROQ_API_KEY``    secret; backend-only, never logged, never sent to frontend
- ``GROQ_BASE_URL``   default ``https://api.groq.com/openai/v1``
- ``GROQ_MODEL``      default ``openai/gpt-oss-120b``

Error handling:

- 401/403                     -> :class:`LLMAuthError` (no retry)
- 404                         -> :class:`LLMModelUnavailableError` (no retry)
- 400/422                     -> :class:`LLMBadRequestError` (no retry)
- 429                         -> retried with backoff honoring ``Retry-After``;
                                 then :class:`LLMRateLimitError`
- 5xx / transport / timeout   -> retried with backoff;
                                 then :class:`LLMServiceUnavailableError` /
                                 :class:`LLMConnectionError`

Retries use exponential backoff capped at :data:`_MAX_BACKOFF_SECONDS`. In unit
tests the transport is injected (``httpx.MockTransport``); no test ever touches
the real API.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from types import MappingProxyType
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)

# Reasonable default endpoints for OpenAI-compatible providers. A provider's
# base URL stays overridable via its ``<provider>_base_url`` setting.
DEFAULT_BASE_URLS: Mapping[str, str] = MappingProxyType(
    {
        "groq": "https://api.groq.com/openai/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "openai": "https://api.openai.com/v1",
    }
)

# Settings field names per provider: (api_key, base_url or None for default,
# model or None when the provider is not fully configured yet). Adding a
# provider = adding an entry here + its settings fields + env vars.
_PROVIDER_FIELDS: Mapping[str, tuple[str, str | None, str | None]] = MappingProxyType(
    {
        "groq": ("groq_api_key", "groq_base_url", "groq_model"),
        # Registered so the endpoints exist, but not fully configured yet:
        # add ``openrouter_model`` / ``openai_model`` settings to enable them.
        "openrouter": ("openrouter_api_key", None, None),
        "openai": ("openai_api_key", None, None),
    }
)

_MAX_BACKOFF_SECONDS = 10.0
_BASE_BACKOFF_SECONDS = 0.5
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Base class for all LLM gateway failures."""


class LLMConfigurationError(LLMError):
    """Gateway misconfigured: missing key, unknown provider, no model set."""


class LLMAuthError(LLMError):
    """Provider rejected the credentials (HTTP 401/403). Never retried."""


class LLMBadRequestError(LLMError):
    """Provider rejected the request payload (HTTP 400/422). Never retried."""


class LLMModelUnavailableError(LLMError):
    """Requested model does not exist or is not available (HTTP 404)."""


class LLMRateLimitError(LLMError):
    """Rate limited (HTTP 429), still limited after retries.

    ``retry_after`` carries the provider-advised wait in seconds when known.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LLMServiceUnavailableError(LLMError):
    """Provider-side failure (HTTP 5xx), still failing after retries."""


class LLMConnectionError(LLMError):
    """Network-level failure (transport error/timeout), still failing after retries."""


class LLMResponseError(LLMError):
    """Unexpected response shape from the provider (e.g. no choices)."""


@dataclass(frozen=True)
class LLMResponse:
    """Result of one completion call, including token usage for cost accounting."""

    content: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    finish_reason: str | None = None
    reasoning: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


LlmMessage = Mapping[str, str]
"""One chat message (``role``/``content``), OpenAI-compatible."""


class LlmGateway:
    """Provider-agnostic client for OpenAI-compatible chat completion endpoints.

    Args:
        api_key: Secret from configuration; never logged.
        base_url: OpenAI-compatible base URL (no trailing slash).
        model: Default model id; overridable per call.
        max_retries: Extra attempts for retryable failures (429/5xx/transport).
        timeout: Per-request timeout in seconds (connect capped at 10s).
        client: Optional pre-built ``httpx.AsyncClient`` (tests inject a
            ``MockTransport``-backed client here). One is created otherwise.
    """

    def __init__(
        self,
        *,
        provider: str,
        api_key: str,
        base_url: str,
        model: str,
        max_retries: int = 2,
        timeout: float = 90.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise LLMConfigurationError(f"no API key configured for LLM provider '{provider}'")
        if not base_url:
            raise LLMConfigurationError(f"no base URL configured for LLM provider '{provider}'")
        if not model:
            raise LLMConfigurationError(
                f"no default model configured for LLM provider '{provider}'"
            )
        self.provider = provider
        self.default_model = model
        self.max_retries = max_retries
        self._base_url = base_url.rstrip("/")
        self._timeout = httpx.Timeout(timeout, connect=min(10.0, timeout))
        self._client = client or httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
        )
        self._owns_client = client is None
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }

    @classmethod
    def from_settings(cls, settings: Settings) -> LlmGateway:
        """Build a gateway from ``Settings`` for the configured provider."""
        provider = settings.llm_provider
        if provider not in _PROVIDER_FIELDS:
            supported = ", ".join(sorted(_PROVIDER_FIELDS))
            raise LLMConfigurationError(
                f"unknown LLM provider '{provider}' (supported: {supported})"
            )
        api_key_field, base_url_field, model_field = _PROVIDER_FIELDS[provider]
        api_key = getattr(settings, api_key_field, None)
        if not api_key:
            raise LLMConfigurationError(
                f"LLM provider '{provider}' is selected but {api_key_field} is not set"
            )
        if base_url_field is not None:
            base_url = str(getattr(settings, base_url_field))
        else:
            base_url = DEFAULT_BASE_URLS[provider]
        if model_field is not None:
            model = str(getattr(settings, model_field))
        else:
            raise LLMConfigurationError(
                f"LLM provider '{provider}' has no model setting yet; add a "
                f"'{provider}_model' setting and register it in llm_gateway._PROVIDER_FIELDS"
            )
        return cls(
            provider=provider,
            api_key=str(api_key),
            base_url=base_url,
            model=model,
            max_retries=settings.llm_max_retries,
            timeout=settings.llm_timeout_seconds,
        )

    async def complete(
        self,
        messages: Sequence[LlmMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """One chat completion call against the configured provider.

        Args:
            messages: OpenAI-compatible chat messages.
            model: Model override; falls back to the gateway default.
            temperature: Sampling temperature; omitted when ``None``.
            max_tokens: Completion token budget. Reasoning models spend part of
                this budget on reasoning, so leave headroom for the answer.
            json_mode: Force a JSON object response (``response_format``).
        """
        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": [dict(message) for message in messages],
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        response = await self._request_with_retries("POST", "/chat/completions", json=payload)
        return self._parse_completion(response.json())

    async def list_models(self) -> list[str]:
        """Ids of models the configured key can currently access."""
        response = await self._request_with_retries("GET", "/models")
        data = response.json().get("data", [])
        if not isinstance(data, list):
            raise LLMResponseError("unexpected /models response shape")
        return [str(entry["id"]) for entry in data if isinstance(entry, dict) and "id" in entry]

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> LlmGateway:
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.aclose()

    # ------------------------------------------------------------------ internal

    async def _request_with_retries(
        self, method: str, path: str, json: dict[str, Any] | None = None
    ) -> httpx.Response:
        """Run one request, retrying 429/5xx/transport failures with backoff."""
        attempts = self.max_retries + 1
        last_error: LLMError | None = None
        for attempt in range(attempts):
            try:
                response = await self._client.request(
                    method, f"{self._base_url}{path}", json=json, headers=self._headers
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = LLMConnectionError(f"transport error calling {path}: {exc}")
                logger.warning(
                    "llm transport error",
                    extra=log_extra(
                        provider=self.provider, path=path, attempt=attempt + 1, error=str(exc)
                    ),
                )
            else:
                if response.status_code not in _RETRYABLE_STATUS:
                    self._raise_for_status(response)
                    return response
                last_error = self._retryable_error(response)
                logger.warning(
                    "llm retryable status",
                    extra=log_extra(
                        provider=self.provider,
                        path=path,
                        attempt=attempt + 1,
                        status_code=response.status_code,
                    ),
                )
            if attempt < attempts - 1:
                await asyncio.sleep(
                    min(self._backoff_delay(last_error, attempt), _MAX_BACKOFF_SECONDS)
                )
        assert last_error is not None  # attempts >= 1 guarantees an error is set
        raise last_error

    def _backoff_delay(self, error: LLMError | None, attempt: int) -> float:
        if isinstance(error, LLMRateLimitError) and error.retry_after is not None:
            return error.retry_after
        return min(_BASE_BACKOFF_SECONDS * 2.0**attempt, _MAX_BACKOFF_SECONDS)

    def _retryable_error(self, response: httpx.Response) -> LLMError:
        detail = self._error_detail(response)
        if response.status_code == 429:
            return LLMRateLimitError(
                f"rate limited by {self.provider}: {detail}",
                retry_after=self._retry_after_seconds(response),
            )
        return LLMServiceUnavailableError(
            f"{self.provider} unavailable (HTTP {response.status_code}): {detail}"
        )

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        raw = response.headers.get("retry-after")
        if raw is None:
            return None
        try:
            return max(float(raw), 0.0)
        except ValueError:
            return None

    def _raise_for_status(self, response: httpx.Response) -> None:
        """Map a non-retryable error status to a specific exception; return otherwise."""
        if response.status_code < 400:
            return
        detail = self._error_detail(response)
        if response.status_code in (401, 403):
            raise LLMAuthError(f"{self.provider} rejected the credentials: {detail}")
        if response.status_code == 404:
            raise LLMModelUnavailableError(
                f"model or endpoint not found at {self.provider}: {detail}"
            )
        if response.status_code in (400, 422):
            raise LLMBadRequestError(f"{self.provider} rejected the request: {detail}")
        raise LLMServiceUnavailableError(
            f"{self.provider} returned HTTP {response.status_code}: {detail}"
        )

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return response.text[:500] or f"HTTP {response.status_code}"
        error = body.get("error") if isinstance(body, dict) else None
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if isinstance(error, str):
            return error
        return str(body)[:500]

    @staticmethod
    def _parse_completion(body: dict[str, Any]) -> LLMResponse:
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMResponseError(f"completion response has no choices: {str(body)[:500]}")
        choice = choices[0] if isinstance(choices[0], dict) else {}
        raw_message = choice.get("message")
        message: dict[str, Any] = raw_message if isinstance(raw_message, dict) else {}
        raw_usage = body.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        content = message.get("content")
        reasoning = message.get("reasoning")
        raw_finish_reason = choice.get("finish_reason")
        return LLMResponse(
            content=content if isinstance(content, str) else "",
            model=str(body.get("model", "")),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            total_tokens=int(usage.get("total_tokens", 0)),
            finish_reason=raw_finish_reason if isinstance(raw_finish_reason, str) else None,
            reasoning=reasoning if isinstance(reasoning, str) else None,
            raw=body,
        )


@lru_cache
def get_llm_gateway() -> LlmGateway:
    """Cached gateway built from settings; agents receive this instance."""
    return LlmGateway.from_settings(get_settings())
