"""Token cost calculation utilities for Decisions API vs generative JSON baselines."""

from __future__ import annotations

from decisions_routing_lab.models import ModelPricing

# Public Vertex AI standard on-demand text rates (USD per 1M tokens).
# gemini-decision-2 bills input tokens only ($0 output tokens).
DEFAULT_PRICING: dict[str, ModelPricing] = {
    "gemini-decision-2": ModelPricing(
        model_id="gemini-decision-2",
        input_usd_per_1m=0.10,
        output_usd_per_1m=0.00,
    ),
    "gemini-helium": ModelPricing(
        model_id="gemini-helium",
        input_usd_per_1m=1.50,
        output_usd_per_1m=7.50,
    ),
    "gemini-3.5-flash-lite": ModelPricing(
        model_id="gemini-3.5-flash-lite",
        input_usd_per_1m=0.30,
        output_usd_per_1m=2.50,
    ),
    "gemini-2.5-flash": ModelPricing(
        model_id="gemini-2.5-flash",
        input_usd_per_1m=0.30,
        output_usd_per_1m=2.50,
    ),
}


def get_model_pricing(model_id: str) -> ModelPricing:
    """Return known USD pricing for a model ID or raise KeyError."""
    if model_id not in DEFAULT_PRICING:
        known = ", ".join(sorted(DEFAULT_PRICING))
        raise KeyError(f"Unknown model pricing for '{model_id}'. Known models: {known}")
    return DEFAULT_PRICING[model_id]


def estimate_call_cost_usd(
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    thoughts_tokens: int = 0,
    pricing_override: ModelPricing | None = None,
) -> float:
    """Estimate USD cost for a single API call.

    Thinking tokens are billed at the model's output token rate on Vertex AI.
    """
    if input_tokens < 0 or output_tokens < 0 or thoughts_tokens < 0:
        raise ValueError("Token counts must be non-negative.")

    pricing = pricing_override or get_model_pricing(model_id)
    billable_output_tokens = output_tokens + thoughts_tokens
    input_cost = (input_tokens / 1_000_000.0) * pricing.input_usd_per_1m
    output_cost = (billable_output_tokens / 1_000_000.0) * pricing.output_usd_per_1m
    return input_cost + output_cost
