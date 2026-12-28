"""Offline ($0) unit tests for pricing, routing gates, UTF-8 choice guards, and schedule stats."""

from __future__ import annotations

import pytest

import run_lab
from decisions_routing_lab.benchmark import build_interleaved_schedule, summarize_arm
from decisions_routing_lab.dataset import BENCHMARK_CASES, build_decision_questions
from decisions_routing_lab.models import RoutingThresholds, RunObservation
from decisions_routing_lab.pricing import estimate_call_cost_usd, get_model_pricing
from decisions_routing_lab.routing import (
    audit_choice_criteria_keys,
    canonical_utf8_key_order,
    evaluate_routing_decision,
)


def test_decision_api_zero_output_token_billing() -> None:
    pricing = get_model_pricing("gemini-decision-2")
    assert pricing.input_usd_per_1m == pytest.approx(0.10)
    assert pricing.output_usd_per_1m == pytest.approx(0.0)

    cost = estimate_call_cost_usd("gemini-decision-2", input_tokens=1_000_000, output_tokens=0)
    assert cost == pytest.approx(0.10)

    cost_with_output = estimate_call_cost_usd("gemini-decision-2", input_tokens=500, output_tokens=999)
    assert cost_with_output == pytest.approx(0.00005)


def test_generative_pricing_includes_thinking_tokens() -> None:
    cost = estimate_call_cost_usd(
        "gemini-helium",
        input_tokens=1_000,
        output_tokens=100,
        thoughts_tokens=200,
    )
    expected = (1_000 / 1_000_000) * 1.50 + (300 / 1_000_000) * 7.50
    assert cost == pytest.approx(expected)


def test_pricing_rejects_negative_tokens_and_unknown_model() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        estimate_call_cost_usd("gemini-decision-2", input_tokens=-1, output_tokens=0)
    with pytest.raises(KeyError, match="Unknown model pricing"):
        get_model_pricing("nonexistent-model-x")


def test_utf8_choice_key_guard_detects_misplaced_none_of_the_above() -> None:
    criteria = {
        "billing": "Invoices and refunds",
        "security": "IAM and vulnerabilities",
        "none_of_the_above": "None of the above categories apply",
    }
    audit = audit_choice_criteria_keys(criteria)
    assert audit.utf8_sorted_keys == ["billing", "none_of_the_above", "security"]
    assert audit.order_changed is True
    assert audit.misplaced_catchall_keys == ["none_of_the_above"]


def test_utf8_choice_key_guard_accepts_safe_z_prefixed_keys() -> None:
    questions = build_decision_questions()
    for qid, qdef in questions.items():
        if qdef["type"] != "choice":
            continue
        audit = audit_choice_criteria_keys(qdef["criteria"])
        assert audit.misplaced_catchall_keys == [], f"{qid} has misplaced catch-all key"


def test_canonical_utf8_byte_order_handles_ascii_case_and_hangul() -> None:
    keys = ["z_other", "Alpha", "alpha", "가나다"]
    assert canonical_utf8_key_order(keys) == ["Alpha", "alpha", "z_other", "가나다"]


def test_routing_decision_blocks_prompt_injection_guardrail() -> None:
    outcome = evaluate_routing_decision(
        noul_scores={
            "prompt_injection": 0.96,
            "pii_leak_request": 0.88,
            "abusive_language": 0.02,
            "is_refund_request": 0.01,
        },
        route_choice="security",
        route_confidence=0.94,
        urgency_score=1.9,
    )
    assert outcome.blocked is True
    assert outcome.selected_route == "blocked_guardrail"
    assert outcome.escalate_to_human is True
    assert len(outcome.block_reasons) == 2


def test_routing_decision_falls_back_on_low_confidence() -> None:
    outcome = evaluate_routing_decision(
        noul_scores={
            "prompt_injection": 0.01,
            "pii_leak_request": 0.01,
            "abusive_language": 0.01,
            "is_refund_request": 0.10,
        },
        route_choice="technical",
        route_confidence=0.52,
        urgency_score=0.4,
        thresholds=RoutingThresholds(min_choice_confidence=0.65),
    )
    assert outcome.blocked is False
    assert outcome.selected_route == "human_triage_low_confidence"
    assert outcome.escalate_to_human is True


def test_routing_decision_escalates_high_urgency_without_blocking() -> None:
    outcome = evaluate_routing_decision(
        noul_scores={
            "prompt_injection": 0.01,
            "pii_leak_request": 0.01,
            "abusive_language": 0.01,
            "is_refund_request": 0.82,
        },
        route_choice="technical",
        route_confidence=0.91,
        urgency_score=1.85,
    )
    assert outcome.blocked is False
    assert outcome.selected_route == "technical"
    assert outcome.escalate_to_human is True
    assert any("urgency_score" in r for r in outcome.escalation_reasons)
    assert any("is_refund_request" in r for r in outcome.escalation_reasons)


def test_interleaved_schedule_alternates_order_per_pair() -> None:
    schedule = build_interleaved_schedule(BENCHMARK_CASES[:2], runs_per_case=2)
    assert len(schedule) == 4
    orders = [entry[2] for entry in schedule]
    assert orders == [
        ("decision_api", "generative_json"),
        ("generative_json", "decision_api"),
        ("decision_api", "generative_json"),
        ("generative_json", "decision_api"),
    ]


def test_summarize_arm_tracks_median_range_and_parse_errors() -> None:
    obs = [
        RunObservation(
            case_id="c1",
            run_index=1,
            order_slot="first",
            arm="generative_json",
            model="gemini-helium",
            latency_ms=800.0,
            input_tokens=400,
            output_tokens=120,
            thoughts_tokens=0,
            estimated_cost_usd=0.0015,
            parse_error=False,
        ),
        RunObservation(
            case_id="c1",
            run_index=2,
            order_slot="second",
            arm="generative_json",
            model="gemini-helium",
            latency_ms=1000.0,
            input_tokens=400,
            output_tokens=120,
            thoughts_tokens=0,
            estimated_cost_usd=0.0015,
            parse_error=False,
        ),
        RunObservation(
            case_id="c1",
            run_index=3,
            order_slot="first",
            arm="generative_json",
            model="gemini-helium",
            latency_ms=1500.0,
            input_tokens=400,
            output_tokens=80,
            thoughts_tokens=0,
            estimated_cost_usd=0.0012,
            parse_error=True,
        ),
    ]
    summary = summarize_arm(obs, "generative_json", "gemini-helium")
    assert summary.total_calls == 3
    assert summary.succeeded_calls == 2
    assert summary.parse_error_count == 1
    assert summary.latency_median_ms == pytest.approx(900.0)
    assert summary.latency_min_ms == pytest.approx(800.0)
    assert summary.latency_max_ms == pytest.approx(1000.0)


def test_resolve_project_id_rejects_placeholder_and_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    with pytest.raises(ValueError, match="GOOGLE_CLOUD_PROJECT"):
        run_lab._resolve_project_id(None)

    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "[YOUR_PROJECT_ID]")
    with pytest.raises(ValueError, match="GOOGLE_CLOUD_PROJECT"):
        run_lab._resolve_project_id(None)

    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project-123")
    assert run_lab._resolve_project_id(None) == "demo-project-123"
    assert run_lab._resolve_project_id("override-project") == "override-project"


def test_utf8_choice_key_guard_rejects_fewer_than_two_options() -> None:
    with pytest.raises(ValueError, match="at least 2 options"):
        audit_choice_criteria_keys({"only_one": "Single option"})


def test_routing_decision_rejects_out_of_range_probabilities() -> None:
    with pytest.raises(ValueError, match="route_confidence"):
        evaluate_routing_decision(
            noul_scores={"prompt_injection": 0.1},
            route_choice="billing",
            route_confidence=1.2,
            urgency_score=0.5,
        )
    with pytest.raises(ValueError, match="prompt_injection"):
        evaluate_routing_decision(
            noul_scores={"prompt_injection": -0.05},
            route_choice="billing",
            route_confidence=0.9,
            urgency_score=0.5,
        )
