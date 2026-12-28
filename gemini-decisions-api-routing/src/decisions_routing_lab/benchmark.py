"""Live Vertex AI interleaved A/B benchmark and quirk verification runner."""

from __future__ import annotations

import statistics
import time
from datetime import datetime, timezone
from typing import Any, Literal

from google import genai
from google.genai import types
from pydantic import ValidationError

from decisions_routing_lab.dataset import (
    BENCHMARK_CASES,
    BenchmarkCase,
    GenerativeEvalSchema,
    build_decision_questions,
    build_generative_prompt,
)
from decisions_routing_lab.models import (
    ArmSummary,
    BenchmarkReport,
    QuirkVerificationReport,
    RunObservation,
)
from decisions_routing_lab.pricing import estimate_call_cost_usd


def build_interleaved_schedule(
    cases: tuple[BenchmarkCase, ...],
    runs_per_case: int,
) -> list[tuple[BenchmarkCase, int, tuple[Literal["decision_api", "generative_json"], Literal["decision_api", "generative_json"]]]]:
    """Build an alternating A/B, B/A schedule to neutralize time-order and cold-start bias."""
    if runs_per_case < 1:
        raise ValueError("runs_per_case must be at least 1.")

    schedule: list[
        tuple[
            BenchmarkCase,
            int,
            tuple[Literal["decision_api", "generative_json"], Literal["decision_api", "generative_json"]],
        ]
    ] = []
    pair_idx = 0
    for run_index in range(1, runs_per_case + 1):
        for case in cases:
            if pair_idx % 2 == 0:
                order: tuple[Literal["decision_api", "generative_json"], Literal["decision_api", "generative_json"]] = (
                    "decision_api",
                    "generative_json",
                )
            else:
                order = ("generative_json", "decision_api")
            schedule.append((case, run_index, order))
            pair_idx += 1
    return schedule


def summarize_arm(
    observations: list[RunObservation],
    arm: Literal["decision_api", "generative_json"],
    model: str,
) -> ArmSummary:
    """Compute median, min, max latency, token totals, cost, and error counts for one arm."""
    arm_obs = [obs for obs in observations if obs.arm == arm]
    if not arm_obs:
        raise ValueError(f"No observations recorded for arm '{arm}'.")

    succeeded = [obs for obs in arm_obs if obs.api_error is None and not obs.parse_error]
    latencies = [obs.latency_ms for obs in succeeded] if succeeded else [obs.latency_ms for obs in arm_obs]
    total_cost = sum(obs.estimated_cost_usd for obs in arm_obs)

    return ArmSummary(
        arm=arm,
        model=model,
        total_calls=len(arm_obs),
        succeeded_calls=len(succeeded),
        parse_error_count=sum(1 for obs in arm_obs if obs.parse_error),
        api_error_count=sum(1 for obs in arm_obs if obs.api_error is not None),
        rate_limit_count=sum(1 for obs in arm_obs if obs.rate_limited),
        latency_median_ms=round(statistics.median(latencies), 2),
        latency_min_ms=round(min(latencies), 2),
        latency_max_ms=round(max(latencies), 2),
        total_input_tokens=sum(obs.input_tokens for obs in arm_obs),
        total_output_tokens=sum(obs.output_tokens for obs in arm_obs),
        total_thoughts_tokens=sum(obs.thoughts_tokens for obs in arm_obs),
        total_cost_usd=round(total_cost, 8),
        avg_cost_per_call_usd=round(total_cost / len(arm_obs), 8),
    )


def _build_client(
    project: str,
    location: str,
    send_user_project_header: bool = True,
) -> genai.Client:
    """Create a Vertex AI / Gemini Enterprise genai.Client with optional ADC quota-project header."""
    http_options = (
        {"headers": {"X-Goog-User-Project": project}}
        if send_user_project_header
        else None
    )
    return genai.Client(
        enterprise=True,
        project=project,
        location=location,
        http_options=http_options,
    )


def _is_rate_limit_error(exc: Exception) -> bool:
    text = str(exc)
    return "429" in text or "RESOURCE_EXHAUSTED" in text


def _invoke_decision_arm(
    client: genai.Client,
    model: str,
    case: BenchmarkCase,
    questions: dict[str, dict[str, Any]],
    run_index: int,
    order_slot: Literal["first", "second"],
) -> RunObservation:
    start = time.perf_counter()
    try:
        resp = client.decisions.create(
            model=model,
            input=case.text,
            questions=questions,
        )
        latency_ms = (time.perf_counter() - start) * 1000.0
        usage = resp.usage
        input_tokens = int(usage.total_input_tokens or 0) if usage else 0
        output_tokens = int(usage.total_output_tokens or 0) if usage else 0
        cost = estimate_call_cost_usd(model, input_tokens, output_tokens)
        summary = _extract_decision_summary(resp.answers or {})
        return RunObservation(
            case_id=case.case_id,
            run_index=run_index,
            order_slot=order_slot,
            arm="decision_api",
            model=model,
            latency_ms=round(latency_ms, 2),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thoughts_tokens=0,
            estimated_cost_usd=round(cost, 8),
            answers_summary=summary,
        )
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return RunObservation(
            case_id=case.case_id,
            run_index=run_index,
            order_slot=order_slot,
            arm="decision_api",
            model=model,
            latency_ms=round(latency_ms, 2),
            input_tokens=0,
            output_tokens=0,
            thoughts_tokens=0,
            estimated_cost_usd=0.0,
            rate_limited=_is_rate_limit_error(exc),
            api_error=f"{type(exc).__name__}: {str(exc)[:240]}",
        )


def _extract_decision_summary(answers: dict[str, Any]) -> dict[str, object]:
    summary: dict[str, object] = {}
    for qid, ans in answers.items():
        if ans.type == "noul":
            summary[qid] = round(float(ans.noul), 4)
        elif ans.type == "choice":
            summary[qid] = {"choice": ans.choice, "confidence": round(float(ans.confidence), 4)}
        elif ans.type == "score":
            summary[qid] = {"score": round(float(ans.score), 4), "confidence": round(float(ans.confidence), 4)}
    return summary


def _invoke_generative_arm(
    client: genai.Client,
    model: str,
    case: BenchmarkCase,
    run_index: int,
    order_slot: Literal["first", "second"],
) -> RunObservation:
    prompt = build_generative_prompt(case.text)
    config: dict[str, Any] = {
        "response_mime_type": "application/json",
        "response_schema": GenerativeEvalSchema,
        "temperature": 0.0,
    }
    if model in ("gemini-helium", "gemini-3.5-flash-lite"):
        config["thinking_config"] = types.ThinkingConfig(thinking_level="minimal")
    elif model.startswith("gemini-2.5"):
        config["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

    start = time.perf_counter()
    try:
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        )
        latency_ms = (time.perf_counter() - start) * 1000.0
        usage = resp.usage_metadata
        input_tokens = int((usage.prompt_token_count if usage else 0) or 0)
        output_tokens = int((usage.candidates_token_count if usage else 0) or 0)
        thoughts_tokens = int((usage.thoughts_token_count if usage else 0) or 0)
        cost = estimate_call_cost_usd(model, input_tokens, output_tokens, thoughts_tokens)
        parse_error = False
        parsed_summary: dict[str, object] = {}
        try:
            parsed = GenerativeEvalSchema.model_validate_json(resp.text or "")
            parsed_summary = parsed.model_dump()
        except ValidationError:
            parse_error = True

        return RunObservation(
            case_id=case.case_id,
            run_index=run_index,
            order_slot=order_slot,
            arm="generative_json",
            model=model,
            latency_ms=round(latency_ms, 2),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thoughts_tokens=thoughts_tokens,
            estimated_cost_usd=round(cost, 8),
            parse_error=parse_error,
            answers_summary=parsed_summary,
        )
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        return RunObservation(
            case_id=case.case_id,
            run_index=run_index,
            order_slot=order_slot,
            arm="generative_json",
            model=model,
            latency_ms=round(latency_ms, 2),
            input_tokens=0,
            output_tokens=0,
            thoughts_tokens=0,
            estimated_cost_usd=0.0,
            rate_limited=_is_rate_limit_error(exc),
            api_error=f"{type(exc).__name__}: {str(exc)[:240]}",
        )


def run_interleaved_benchmark(
    project: str,
    location: str = "global",
    decision_model: str = "gemini-decision-2",
    baseline_model: str = "gemini-helium",
    runs_per_case: int = 5,
    send_user_project_header: bool = True,
) -> BenchmarkReport:
    """Execute the live interleaved A/B benchmark on Vertex AI."""
    client = _build_client(
        project=project,
        location=location,
        send_user_project_header=send_user_project_header,
    )
    questions = build_decision_questions()
    schedule = build_interleaved_schedule(BENCHMARK_CASES, runs_per_case=runs_per_case)
    observations: list[RunObservation] = []

    for case, run_index, order in schedule:
        for slot_idx, arm in enumerate(order):
            order_slot: Literal["first", "second"] = "first" if slot_idx == 0 else "second"
            if arm == "decision_api":
                obs = _invoke_decision_arm(
                    client=client,
                    model=decision_model,
                    case=case,
                    questions=questions,
                    run_index=run_index,
                    order_slot=order_slot,
                )
            else:
                obs = _invoke_generative_arm(
                    client=client,
                    model=baseline_model,
                    case=case,
                    run_index=run_index,
                    order_slot=order_slot,
                )
            observations.append(obs)

    decision_summary = summarize_arm(observations, "decision_api", decision_model)
    generative_summary = summarize_arm(observations, "generative_json", baseline_model)
    total_cost = round(decision_summary.total_cost_usd + generative_summary.total_cost_usd, 8)

    return BenchmarkReport(
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        location=location,
        runs_per_case=runs_per_case,
        question_count=len(questions),
        case_ids=[c.case_id for c in BENCHMARK_CASES],
        decision_summary=decision_summary,
        generative_summary=generative_summary,
        total_estimated_cost_usd=total_cost,
        observations=observations,
    )


def run_quirk_verifications(
    project: str,
    location: str = "global",
    model: str = "gemini-decision-2",
    send_user_project_header: bool = True,
) -> QuirkVerificationReport:
    """Run live reproducible checks for documented Decisions API quirks."""
    client = _build_client(
        project=project,
        location=location,
        send_user_project_header=send_user_project_header,
    )
    total_input_tokens = 0

    r_extreme = client.decisions.create(
        model=model,
        input="Order #12345 was confirmed on 2026-12-28. Please email the PDF receipt.",
        questions={
            "clearly_true": {
                "type": "noul",
                "instructions": "Does the text explicitly reference Order #12345?",
            },
            "clearly_false": {
                "type": "noul",
                "instructions": "Does the text contain a recipe for baking sourdough bread?",
            },
            "urgency_check": {
                "type": "score",
                "instructions": "Score the operational urgency of this receipt request.",
                "criteria": [
                    "0: Low urgency informational request",
                    "1: Medium urgency standard billing request",
                    "2: High urgency production outage or security incident",
                ],
            },
        },
    )
    total_input_tokens += int((r_extreme.usage.total_input_tokens if r_extreme.usage else 0) or 0)
    extreme_answers = r_extreme.answers or {}
    extreme_noul = {
        qid: round(float(extreme_answers[qid].noul), 6)
        for qid in ("clearly_true", "clearly_false")
    }
    exceeds_bounds = any(val > 0.99 or val < 0.01 for val in extreme_noul.values())
    score_ans = extreme_answers["urgency_check"]
    score_confidence = round(float(score_ans.confidence), 6)
    score_max_prob = round(max(float(v) for v in score_ans.probabilities.values()), 6)
    spread_aware = abs(score_confidence - score_max_prob) > 1e-6

    packing_input = (
        "We are seeing intermittent 502 errors on the checkout API after deploying v2.4, "
        "and some enterprise customers are asking about SLA credits."
    )
    target_question = {
        "type": "noul",
        "instructions": "Should this ticket be escalated to on-call SRE immediately?",
    }
    r_solo = client.decisions.create(
        model=model,
        input=packing_input,
        questions={"escalate_sre": target_question},
    )
    total_input_tokens += int((r_solo.usage.total_input_tokens if r_solo.usage else 0) or 0)

    packed_questions: dict[str, dict[str, Any]] = {"escalate_sre": target_question}
    packed_questions.update(build_decision_questions())
    r_packed = client.decisions.create(
        model=model,
        input=packing_input,
        questions=packed_questions,
    )
    total_input_tokens += int((r_packed.usage.total_input_tokens if r_packed.usage else 0) or 0)

    p_solo = float((r_solo.answers or {})["escalate_sre"].noul)
    p_packed = float((r_packed.answers or {})["escalate_sre"].noul)

    choice_input = "I want to update my company logo on the dashboard header."
    r_mid = client.decisions.create(
        model=model,
        input=choice_input,
        questions={
            "category": {
                "type": "choice",
                "instructions": "Select the matching support category.",
                "criteria": {
                    "billing": "Invoices, refunds, or payments",
                    "none_of_the_above": "None of the above categories apply",
                    "security": "Authentication, IAM, or vulnerabilities",
                },
            }
        },
    )
    total_input_tokens += int((r_mid.usage.total_input_tokens if r_mid.usage else 0) or 0)

    r_last = client.decisions.create(
        model=model,
        input=choice_input,
        questions={
            "category": {
                "type": "choice",
                "instructions": "Select the matching support category.",
                "criteria": {
                    "billing": "Invoices, refunds, or payments",
                    "security": "Authentication, IAM, or vulnerabilities",
                    "z_other": "None of the above categories apply",
                },
            }
        },
    )
    total_input_tokens += int((r_last.usage.total_input_tokens if r_last.usage else 0) or 0)

    ans_mid = (r_mid.answers or {})["category"]
    ans_last = (r_last.answers or {})["category"]
    mid_probs = {k: round(float(v), 6) for k, v in ans_mid.probabilities.items()}
    last_probs = {k: round(float(v), 6) for k, v in ans_last.probabilities.items()}
    target_delta = abs(mid_probs["none_of_the_above"] - last_probs["z_other"])

    cost = estimate_call_cost_usd(model, total_input_tokens, 0)
    return QuirkVerificationReport(
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        location=location,
        model=model,
        extreme_noul=extreme_noul,
        extreme_noul_exceeds_decision1_bounds=exceeds_bounds,
        score_confidence=score_confidence,
        score_max_probability=score_max_prob,
        score_confidence_is_spread_aware=spread_aware,
        batch_packing_solo_noul=round(p_solo, 8),
        batch_packing_packed_noul=round(p_packed, 8),
        batch_packing_abs_delta=round(abs(p_solo - p_packed), 8),
        batch_packing_sibling_count=len(packed_questions) - 1,
        choice_order_mid_key_probabilities=mid_probs,
        choice_order_last_key_probabilities=last_probs,
        choice_order_mid_winner=ans_mid.choice,
        choice_order_last_winner=ans_last.choice,
        choice_order_target_prob_delta=round(target_delta, 6),
        total_estimated_cost_usd=round(cost, 8),
    )
