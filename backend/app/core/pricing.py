"""Model pricing: turn token usage into USD at tracking time.

Prices are configuration (``LLM_MODEL_PRICING``), never hardcoded, because
they change per provider/model and differ between deployments. A model without
a configured price is tracked with ``cost_usd = NULL`` — displaying an invented
number would be worse than displaying "unknown".

The mapping shape is USD per 1M tokens::

    {"openai/gpt-oss-120b": {"input": 0.15, "output": 0.60}}

The lookup tolerates provider prefixes (``groq/openai/...`` vs
``openai/...``) because gateways and providers report model names differently.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from app.core.config import get_settings
from app.core.logging import log_extra

logger = logging.getLogger(__name__)


def _as_price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    price = float(value)
    return price if price >= 0 else None


def price_for_model(
    model: str, pricing: Mapping[str, Any] | None = None
) -> tuple[float, float] | None:
    """Return ``(input_per_1m, output_per_1m)`` for ``model`` when configured."""
    table = pricing if pricing is not None else get_settings().llm_model_pricing
    if not isinstance(table, Mapping):
        return None
    candidates = [model, model.rsplit("/", 1)[-1]]
    # Also try progressively shorter suffixes: "groq/openai/x" -> "openai/x" -> "x".
    parts = model.split("/")
    candidates.extend("/".join(parts[index:]) for index in range(1, len(parts)))
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        entry = table.get(candidate)
        if not isinstance(entry, Mapping):
            continue
        input_price = _as_price(entry.get("input"))
        output_price = _as_price(entry.get("output"))
        if input_price is None or output_price is None:
            continue
        return input_price, output_price
    return None


def compute_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    pricing: Mapping[str, Any] | None = None,
) -> float | None:
    """USD cost for one call, rounded to the DB's ``Numeric(12, 6)`` precision."""
    prices = price_for_model(model, pricing)
    if prices is None:
        return None
    input_price, output_price = prices
    cost = (max(prompt_tokens, 0) / 1_000_000) * input_price + (
        max(completion_tokens, 0) / 1_000_000
    ) * output_price
    return round(cost, 6)


def warn_missing_price(model: str) -> None:
    """Log once per model that cost is unknown (no per-call log spam)."""
    logger.info(
        "no pricing configured for model; cost left empty",
        extra=log_extra(model=model),
    )
