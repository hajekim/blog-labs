"""Cloud DLP (Sensitive Data Protection) Korean RRN detection payload builder and live runner."""

from __future__ import annotations

from dataclasses import dataclass
import os
import subprocess
import time
from typing import Any

import requests

DLP_INSPECT_URL = "https://dlp.googleapis.com/v2/projects/{project_id}/content:inspect"
POST2020_KR_RRN_REGEX = r"\b\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])-[1-8]\d{6}\b"
KR_RRN_HOTWORD_REGEX = r"주민등록번호|주민번호|외국인등록번호|(?i:RRN)"


@dataclass(frozen=True)
class InspectResult:
    """Summary of a single Cloud DLP content:inspect API call."""

    case_name: str
    info_types_found: list[str]
    finding_count: int
    latency_ms: float


def build_inspect_payload(text: str, *, include_custom_post2020_rrn: bool) -> dict[str, Any]:
    """Build a Cloud DLP content:inspect request payload."""
    inspect_config: dict[str, Any] = {
        "minLikelihood": "POSSIBLE",
        "includeQuote": False,
        "infoTypes": [
            {"name": "KOREA_RRN"},
            {"name": "PHONE_NUMBER"},
            {"name": "EMAIL_ADDRESS"},
        ],
    }
    if include_custom_post2020_rrn:
        inspect_config["customInfoTypes"] = [
            {
                "infoType": {"name": "CUSTOM_KR_RRN_POST2020"},
                "likelihood": "UNLIKELY",
                "regex": {"pattern": POST2020_KR_RRN_REGEX},
                "detectionRules": [
                    {
                        "hotwordRule": {
                            "hotwordRegex": {"pattern": KR_RRN_HOTWORD_REGEX},
                            "proximity": {"windowBefore": 30, "windowAfter": 15},
                            "likelihoodAdjustment": {"fixedLikelihood": "LIKELY"},
                        }
                    }
                ],
            }
        ]
    return {
        "inspectConfig": inspect_config,
        "item": {"value": text},
    }


def resolve_project_id(explicit_project: str | None = None) -> str:
    """Return the target GCP project ID or raise ValueError if unset."""
    project_id = (explicit_project or os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
    if not project_id or project_id == "[YOUR_PROJECT_ID]":
        raise ValueError(
            "GOOGLE_CLOUD_PROJECT must be set to a real GCP project ID (not '[YOUR_PROJECT_ID]')."
        )
    return project_id


def resolve_access_token() -> str:
    """Obtain an OAuth bearer token from env or gcloud CLI."""
    env_token = os.environ.get("GOOGLE_OAUTH_ACCESS_TOKEN", "").strip()
    if env_token:
        return env_token
    proc = subprocess.run(
        ["gcloud", "auth", "print-access-token"],
        check=True,
        capture_output=True,
        text=True,
    )
    token = proc.stdout.strip()
    if not token:
        raise RuntimeError("gcloud auth print-access-token returned an empty token.")
    return token


def run_inspect_case(
    project_id: str,
    access_token: str,
    case_name: str,
    text: str,
    *,
    include_custom_post2020_rrn: bool,
    timeout_seconds: float = 30.0,
) -> InspectResult:
    """Call Cloud DLP content:inspect and return findings summary."""
    url = DLP_INSPECT_URL.format(project_id=project_id)
    payload = build_inspect_payload(text, include_custom_post2020_rrn=include_custom_post2020_rrn)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Goog-User-Project": project_id,
        "Content-Type": "application/json",
    }
    started = time.perf_counter()
    response = requests.post(url, headers=headers, json=payload, timeout=timeout_seconds)
    latency_ms = round((time.perf_counter() - started) * 1000.0, 1)
    response.raise_for_status()
    findings = response.json().get("result", {}).get("findings", [])
    info_types = [f["infoType"]["name"] for f in findings if "infoType" in f]
    return InspectResult(
        case_name=case_name,
        info_types_found=info_types,
        finding_count=len(findings),
        latency_ms=latency_ms,
    )
