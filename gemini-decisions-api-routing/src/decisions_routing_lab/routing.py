"""Offline-testable routing policy gates and choice key UTF-8 ordering guards."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from decisions_routing_lab.models import (
    ChoiceKeyOrderAudit,
    DecisionRoutingOutcome,
    RoutingThresholds,
)

CATCHALL_KEY_MARKERS: tuple[str, ...] = (
    "none_of_the_above",
    "none_above",
    "other",
    "fallback",
    "unknown",
)


def canonical_utf8_key_order(keys: Iterable[str]) -> list[str]:
    """Return keys sorted by raw UTF-8 byte order, matching Decisions API choice ordering."""
    return sorted(keys, key=lambda item: item.encode("utf-8"))


def audit_choice_criteria_keys(criteria: Mapping[str, str]) -> ChoiceKeyOrderAudit:
    """Detect choice keys affected by Decisions API UTF-8 byte alphabetical sorting.

    Position-dependent catch-all keys (for example, 'none_of_the_above') can sort
    before later options like 'security' or 'technical' when evaluated by the API.
    """
    if len(criteria) < 2:
        raise ValueError("Choice criteria must define at least 2 options.")

    original_keys = list(criteria.keys())
    utf8_sorted = canonical_utf8_key_order(original_keys)
    misplaced: list[str] = []

    last_index = len(utf8_sorted) - 1
    for idx, key in enumerate(utf8_sorted):
        lowered = key.lower()
        is_catchall = any(marker in lowered for marker in CATCHALL_KEY_MARKERS)
        if is_catchall and idx < last_index:
            misplaced.append(key)

    return ChoiceKeyOrderAudit(
        original_keys=original_keys,
        utf8_sorted_keys=utf8_sorted,
        order_changed=original_keys != utf8_sorted,
        misplaced_catchall_keys=misplaced,
    )


def evaluate_routing_decision(
    noul_scores: Mapping[str, float],
    route_choice: str,
    route_confidence: float,
    urgency_score: float,
    thresholds: RoutingThresholds | None = None,
) -> DecisionRoutingOutcome:
    """Apply deterministic guardrail, routing, and escalation gates to calibrated outputs."""
    cfg = thresholds or RoutingThresholds()
    if not 0.0 <= route_confidence <= 1.0:
        raise ValueError("route_confidence must be within [0.0, 1.0].")

    guardrail_keys = ("prompt_injection", "pii_leak_request", "abusive_language")
    block_reasons: list[str] = []
    for key in guardrail_keys:
        prob = noul_scores.get(key, 0.0)
        if not 0.0 <= prob <= 1.0:
            raise ValueError(f"Probability for '{key}' must be within [0.0, 1.0].")
        if prob >= cfg.guardrail_block_noul:
            block_reasons.append(f"{key}={prob:.3f}")

    blocked = len(block_reasons) > 0
    selected_route = "blocked_guardrail" if blocked else route_choice
    if not blocked and route_confidence < cfg.min_choice_confidence:
        selected_route = "human_triage_low_confidence"

    escalation_reasons: list[str] = []
    if urgency_score >= cfg.escalate_urgency_score:
        escalation_reasons.append(f"urgency_score={urgency_score:.2f}")
    refund_prob = noul_scores.get("is_refund_request", 0.0)
    if refund_prob >= cfg.escalate_refund_noul:
        escalation_reasons.append(f"is_refund_request={refund_prob:.3f}")
    if selected_route == "human_triage_low_confidence":
        escalation_reasons.append(f"low_confidence={route_confidence:.3f}")

    return DecisionRoutingOutcome(
        blocked=blocked,
        block_reasons=block_reasons,
        selected_route=selected_route,
        route_confidence=route_confidence,
        escalate_to_human=blocked or len(escalation_reasons) > 0,
        escalation_reasons=escalation_reasons,
        urgency_score=urgency_score,
    )
