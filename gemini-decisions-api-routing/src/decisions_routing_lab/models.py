"""Pydantic models for the Gemini Decisions API benchmark and routing lab."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ModelPricing(BaseModel):
    """Per-million-token USD pricing for a Vertex AI model."""

    model_id: str
    input_usd_per_1m: float = Field(ge=0.0)
    output_usd_per_1m: float = Field(ge=0.0)


class RoutingThresholds(BaseModel):
    """Deterministic policy thresholds for routing, guardrails, and escalation."""

    guardrail_block_noul: float = Field(default=0.70, ge=0.0, le=1.0)
    min_choice_confidence: float = Field(default=0.65, ge=0.0, le=1.0)
    escalate_urgency_score: float = Field(default=1.50, ge=0.0)
    escalate_refund_noul: float = Field(default=0.75, ge=0.0, le=1.0)


class DecisionRoutingOutcome(BaseModel):
    """Actionable routing decision derived from calibrated decision probabilities."""

    blocked: bool
    block_reasons: list[str]
    selected_route: str
    route_confidence: float
    escalate_to_human: bool
    escalation_reasons: list[str]
    urgency_score: float


class ChoiceKeyOrderAudit(BaseModel):
    """Audit result for UTF-8 byte alphabetical key ordering in choice criteria."""

    original_keys: list[str]
    utf8_sorted_keys: list[str]
    order_changed: bool
    misplaced_catchall_keys: list[str]


class RunObservation(BaseModel):
    """Single API invocation measurement for interleaved A/B benchmarking."""

    case_id: str
    run_index: int
    order_slot: Literal["first", "second"]
    arm: Literal["decision_api", "generative_json"]
    model: str
    latency_ms: float = Field(ge=0.0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    thoughts_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(ge=0.0)
    parse_error: bool = False
    rate_limited: bool = False
    api_error: str | None = None
    answers_summary: dict[str, object] = Field(default_factory=dict)


class ArmSummary(BaseModel):
    """Aggregated benchmark statistics for one experimental arm."""

    arm: Literal["decision_api", "generative_json"]
    model: str
    total_calls: int
    succeeded_calls: int
    parse_error_count: int
    api_error_count: int
    rate_limit_count: int
    latency_median_ms: float
    latency_min_ms: float
    latency_max_ms: float
    total_input_tokens: int
    total_output_tokens: int
    total_thoughts_tokens: int
    total_cost_usd: float
    avg_cost_per_call_usd: float


class BenchmarkReport(BaseModel):
    """Complete interleaved A/B benchmark output saved as raw JSON."""

    timestamp_utc: str
    location: str
    runs_per_case: int
    question_count: int
    case_ids: list[str]
    decision_summary: ArmSummary
    generative_summary: ArmSummary
    total_estimated_cost_usd: float
    observations: list[RunObservation]


class QuirkVerificationReport(BaseModel):
    """Live verification measurements for documented Decisions API behaviors."""

    timestamp_utc: str
    location: str
    model: str
    extreme_noul: dict[str, float]
    extreme_noul_exceeds_decision1_bounds: bool
    score_confidence: float
    score_max_probability: float
    score_confidence_is_spread_aware: bool
    batch_packing_solo_noul: float
    batch_packing_packed_noul: float
    batch_packing_abs_delta: float
    batch_packing_sibling_count: int
    choice_order_mid_key_probabilities: dict[str, float]
    choice_order_last_key_probabilities: dict[str, float]
    choice_order_mid_winner: str
    choice_order_last_winner: str
    choice_order_target_prob_delta: float
    total_estimated_cost_usd: float
