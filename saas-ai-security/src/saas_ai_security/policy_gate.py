"""Standalone Policy-as-Code onboarding gate for third-party SaaS and Enterprise AI connectors."""

from __future__ import annotations

from datetime import date
import ipaddress
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
import yaml

MAX_SHARED_NAT_TOKEN_TTL_HOURS = 12
MAX_CISO_EXCEPTION_DAYS = 90
MAX_SEMIANNUAL_REVIEW_DAYS = 180
MIN_ACL_SYNC_SLA_MINUTES = 1
MAX_ACL_SYNC_SLA_MINUTES = 60

FORBIDDEN_SAAS_WRITE_SCOPES: frozenset[str] = frozenset(
    {
        "https://www.googleapis.com/auth/drive",
        "https://www.googleapis.com/auth/drive.file",
        "chat:write",
        "files:write",
        "admin.apps:write",
    }
)


class CompensatingControls(BaseModel):
    """Required compensating controls when a vendor uses shared NAT egress IPs."""

    max_token_ttl_hours: int
    strict_volume_anomaly_enabled: bool
    ciso_exception_expiry_date: date | None = None


class SaasOnboardingManifest(BaseModel):
    """Part 1 onboarding manifest for third-party DLP or collaboration SaaS apps."""

    app_id: str
    vendor_name: str
    auth_model: Literal["dwd", "zero_dwd_scoped", "oauth_3legged", "native_dlp"]
    sensitive_ou_isolation_required: bool
    requested_scopes: list[str] = Field(default_factory=list)
    egress_ip_tier: Literal["dedicated_static_cidr", "shared_nat", "unknown"]
    vendor_static_egress_cidrs: list[str] = Field(default_factory=list)
    compensating_controls: CompensatingControls | None = None
    fsi_security_assessment_status: Literal["passed", "pending", "failed"]
    last_semiannual_ciso_review_date: date
    kill_switch_runbook_tested: bool


class AiConnectorManifest(BaseModel):
    """Part 2 onboarding manifest for Enterprise AI connectors and custom MCP servers."""

    app_id: str
    platform: Literal["chatgpt_enterprise", "claude_enterprise", "gemini_enterprise", "custom_mcp"]
    integration_mode: Literal["realtime_3lo", "realtime_mcp", "batch_ingestion"]
    acl_sync_sla_minutes: int | None = None
    sensitive_ou_excluded_at_source: bool = False
    write_tools_enabled: bool = False
    hitl_approval_required: bool = False
    custom_mcp_enabled: bool = False
    mcp_tool_pinning: bool = False
    oauth_audience_strict: bool = False
    pkce_s256_required: bool = False
    rfc9207_iss_validation: bool = False
    dcr_disabled: bool = False
    token_passthrough_allowed: bool = False
    model_training_opt_out_contract: bool = False
    zero_data_retention_contract: bool = False
    compliance_api_siem_enabled: bool = False
    preflight_oversharing_audit_done: bool = False
    fsi_security_assessment_status: Literal["passed", "pending", "failed"] = "pending"
    last_semiannual_ciso_review_date: date
    kill_switch_runbook_tested: bool = False


class PolicyEvaluationResult(BaseModel):
    """Structured result of evaluating a SaaS or AI connector onboarding manifest."""

    app_id: str
    allowed: bool
    violations: list[str] = Field(default_factory=list)


def _valid_cidr_list(cidrs: list[str]) -> bool:
    if not cidrs:
        return False
    for raw_cidr in cidrs:
        try:
            ipaddress.ip_network(raw_cidr, strict=False)
        except ValueError:
            return False
    return True


def evaluate_saas_manifest(
    manifest: SaasOnboardingManifest,
    evaluation_date: date,
) -> PolicyEvaluationResult:
    """Evaluate a third-party SaaS onboarding manifest against 7 isolation and governance rules."""
    violations: list[str] = []

    if manifest.auth_model == "dwd" and manifest.sensitive_ou_isolation_required:
        violations.append("DWD_OU_ISOLATION_CONFLICT")

    scope_set = set(manifest.requested_scopes)
    if scope_set & FORBIDDEN_SAAS_WRITE_SCOPES:
        violations.append("WRITE_SCOPE_OVERREACH")
    if "chat:write" in scope_set and "im:history" in scope_set:
        violations.append("SLACK_WRITE_AND_DM_HISTORY_OVERREACH")

    if manifest.auth_model != "native_dlp":
        if manifest.egress_ip_tier == "unknown":
            violations.append("EGRESS_IP_TIER_UNKNOWN")
        elif manifest.egress_ip_tier == "dedicated_static_cidr":
            if not _valid_cidr_list(manifest.vendor_static_egress_cidrs):
                violations.append("DEDICATED_CIDR_MISSING_OR_INVALID")
        elif manifest.egress_ip_tier == "shared_nat":
            controls = manifest.compensating_controls
            if controls is None:
                violations.append("SHARED_NAT_COMPENSATING_CONTROLS_MISSING")
            else:
                if not (0 < controls.max_token_ttl_hours <= MAX_SHARED_NAT_TOKEN_TTL_HOURS):
                    violations.append("SHARED_NAT_TOKEN_TTL_EXCEEDED")
                if not controls.strict_volume_anomaly_enabled:
                    violations.append("SHARED_NAT_VOLUME_ANOMALY_DISABLED")
                if controls.ciso_exception_expiry_date is None:
                    violations.append("SHARED_NAT_CISO_EXCEPTION_MISSING")
                else:
                    days_until_expiry = (controls.ciso_exception_expiry_date - evaluation_date).days
                    if days_until_expiry < 0 or days_until_expiry > MAX_CISO_EXCEPTION_DAYS:
                        violations.append("SHARED_NAT_CISO_EXCEPTION_OUT_OF_RANGE")

    if manifest.fsi_security_assessment_status != "passed":
        violations.append("FSI_SECURITY_ASSESSMENT_NOT_PASSED")

    days_since_review = (evaluation_date - manifest.last_semiannual_ciso_review_date).days
    if days_since_review < 0 or days_since_review > MAX_SEMIANNUAL_REVIEW_DAYS:
        violations.append("SEMIANNUAL_CISO_REVIEW_OVERDUE")

    if not manifest.kill_switch_runbook_tested:
        violations.append("KILL_SWITCH_RUNBOOK_UNTESTED")

    return PolicyEvaluationResult(
        app_id=manifest.app_id,
        allowed=len(violations) == 0,
        violations=violations,
    )


def evaluate_ai_manifest(
    manifest: AiConnectorManifest,
    evaluation_date: date,
) -> PolicyEvaluationResult:
    """Evaluate an Enterprise AI connector / MCP onboarding manifest against 11 rules."""
    violations: list[str] = []

    if manifest.integration_mode == "batch_ingestion":
        if (
            manifest.acl_sync_sla_minutes is None
            or manifest.acl_sync_sla_minutes < MIN_ACL_SYNC_SLA_MINUTES
            or manifest.acl_sync_sla_minutes > MAX_ACL_SYNC_SLA_MINUTES
        ):
            violations.append("R1_ACL_SYNC_SLA_OUT_OF_RANGE")
        if not manifest.sensitive_ou_excluded_at_source:
            violations.append("R1_SENSITIVE_OU_NOT_EXCLUDED")

    if manifest.write_tools_enabled and not manifest.hitl_approval_required:
        violations.append("R2_WRITE_TOOLS_WITHOUT_HITL")

    if manifest.custom_mcp_enabled:
        if not manifest.mcp_tool_pinning:
            violations.append("R3_MCP_TOOL_PINNING_DISABLED")
        if not manifest.oauth_audience_strict:
            violations.append("R3_RFC8707_AUDIENCE_UNENFORCED")
        if not manifest.pkce_s256_required:
            violations.append("R3_PKCE_S256_UNENFORCED")
        if not manifest.rfc9207_iss_validation:
            violations.append("R3_RFC9207_ISS_UNENFORCED")
        if not manifest.dcr_disabled:
            violations.append("R3_DCR_NOT_DISABLED")

    if manifest.token_passthrough_allowed:
        violations.append("R4_TOKEN_PASSTHROUGH_PROHIBITED")

    if not manifest.model_training_opt_out_contract:
        violations.append("R5_MODEL_TRAINING_OPT_OUT_MISSING")

    if not manifest.zero_data_retention_contract:
        violations.append("R6_ZDR_CONTRACT_MISSING")

    if not manifest.compliance_api_siem_enabled:
        violations.append("R7_COMPLIANCE_SIEM_DISABLED")

    if not manifest.preflight_oversharing_audit_done:
        violations.append("R8_PREFLIGHT_OVERSHARING_AUDIT_MISSING")

    if manifest.fsi_security_assessment_status != "passed":
        violations.append("R9_FSI_SECURITY_ASSESSMENT_NOT_PASSED")

    review_age_days = (evaluation_date - manifest.last_semiannual_ciso_review_date).days
    if review_age_days < 0 or review_age_days > MAX_SEMIANNUAL_REVIEW_DAYS:
        violations.append("R10_SEMIANNUAL_CISO_REVIEW_OVERDUE")

    if not manifest.kill_switch_runbook_tested:
        violations.append("R11_KILL_SWITCH_RUNBOOK_UNTESTED")

    return PolicyEvaluationResult(
        app_id=manifest.app_id,
        allowed=len(violations) == 0,
        violations=violations,
    )


def load_yaml_file(path: Path) -> dict[str, object]:
    """Load a YAML mapping from disk."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return raw
