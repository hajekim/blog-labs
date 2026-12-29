"""Offline unit tests for standalone SaaS and Enterprise AI onboarding policy gates."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from saas_ai_security.policy_gate import (
    AiConnectorManifest,
    SaasOnboardingManifest,
    evaluate_ai_manifest,
    evaluate_saas_manifest,
    load_yaml_file,
)

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"
EVAL_DATE = date(2026, 12, 28)


def test_saas_example_manifest_passes() -> None:
    raw = load_yaml_file(EXAMPLES_DIR / "saas_onboarding_example.yaml")
    manifest = SaasOnboardingManifest.model_validate(raw)
    result = evaluate_saas_manifest(manifest, evaluation_date=EVAL_DATE)
    assert result.allowed is True
    assert result.violations == []


def test_saas_dwd_and_write_scope_blocked() -> None:
    raw = load_yaml_file(EXAMPLES_DIR / "saas_onboarding_example.yaml")
    manifest = SaasOnboardingManifest.model_validate(raw).model_copy(
        update={
            "auth_model": "dwd",
            "requested_scopes": ["chat:write", "im:history"],
            "kill_switch_runbook_tested": False,
        }
    )
    result = evaluate_saas_manifest(manifest, evaluation_date=EVAL_DATE)
    assert result.allowed is False
    assert "DWD_OU_ISOLATION_CONFLICT" in result.violations
    assert "WRITE_SCOPE_OVERREACH" in result.violations
    assert "SLACK_WRITE_AND_DM_HISTORY_OVERREACH" in result.violations
    assert "KILL_SWITCH_RUNBOOK_UNTESTED" in result.violations


def test_ai_example_manifest_passes() -> None:
    raw = load_yaml_file(EXAMPLES_DIR / "ai_connector_example.yaml")
    manifest = AiConnectorManifest.model_validate(raw)
    result = evaluate_ai_manifest(manifest, evaluation_date=EVAL_DATE)
    assert result.allowed is True
    assert result.violations == []


def test_ai_mcp_and_hitl_violations_blocked() -> None:
    raw = load_yaml_file(EXAMPLES_DIR / "ai_connector_example.yaml")
    manifest = AiConnectorManifest.model_validate(raw).model_copy(
        update={
            "hitl_approval_required": False,
            "oauth_audience_strict": False,
            "token_passthrough_allowed": True,
        }
    )
    result = evaluate_ai_manifest(manifest, evaluation_date=EVAL_DATE)
    assert result.allowed is False
    assert "R2_WRITE_TOOLS_WITHOUT_HITL" in result.violations
    assert "R3_RFC8707_AUDIENCE_UNENFORCED" in result.violations
    assert "R4_TOKEN_PASSTHROUGH_PROHIBITED" in result.violations
