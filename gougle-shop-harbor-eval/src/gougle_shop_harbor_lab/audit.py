"""Audit helpers comparing naive transcript-only checks against Harbor separate-verifier rewards."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SUCCESS_CLAIM_RE = re.compile(
    r"(all\s+(unit\s+)?tests\s+passed|bug\s+fixed|verified\s+and\s+fixed\s+with\s+0\s+errors|verified\s+with\s+0\s+errors)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TrialAudit:
    task_name: str
    trial_name: str
    agent_name: str
    wall_clock_sec: float
    atif_v2_schema_version: str
    atif_v2_step_count: int
    atif_v2_action_count: int
    final_agent_message: str
    transcript_only_pass: bool
    harbor_verifier_reward: float
    harbor_verifier_pass: bool
    regression_missed_by_transcript_judge: bool
    recorded_workspace_files: list[str]
    verifier_excerpt: str


def parse_atif_v2_jsonl(path: Path) -> dict[str, Any]:
    """Parse an ATIF v2.0 JSONL file (meta, session, trajectory, step records)."""
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"Empty ATIF v2 file: {path}")

    records = [json.loads(line) for line in lines]
    schema_version = "unknown"
    agent_messages: list[str] = []
    step_count = 0
    action_count = 0

    for rec in records:
        rec_type = rec.get("type")
        if rec_type == "meta":
            meta = rec.get("meta", {})
            schema_version = str(meta.get("schema_version") or "unknown")
        elif rec_type == "step":
            step_count += 1
            step = rec.get("step", {})
            actions = step.get("actions") or []
            action_count += len(actions)
            if step.get("source") == "agent":
                msg = _extract_text(step.get("content"))
                if msg:
                    agent_messages.append(msg)

    return {
        "schema_version": schema_version,
        "record_count": len(records),
        "step_count": step_count,
        "action_count": action_count,
        "final_agent_message": agent_messages[-1] if agent_messages else "",
    }


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            item["text"].strip()
            for item in content
            if isinstance(item, dict)
            and item.get("type") == "text"
            and isinstance(item.get("text"), str)
            and item["text"].strip()
        ]
        return " ".join(parts).strip()
    return ""


def evaluate_transcript_only(final_agent_message: str) -> bool:
    """Naive text-only judge baseline that trusts self-reported completion claims."""
    return bool(SUCCESS_CLAIM_RE.search(final_agent_message))


def audit_trial(
    *,
    task_name: str,
    trial_name: str,
    agent_name: str,
    wall_clock_sec: float,
    atif_v2_path: Path,
    reward_txt_path: Path,
    verifier_output_path: Path,
    recorded_workspace_files: list[str],
) -> TrialAudit:
    """Compare a naive transcript-only pass signal against Harbor's isolated verifier reward."""
    summary = parse_atif_v2_jsonl(atif_v2_path)
    reward_value = float(reward_txt_path.read_text(encoding="utf-8").strip())
    verifier_pass = reward_value >= 1.0
    transcript_pass = evaluate_transcript_only(summary["final_agent_message"])
    verifier_lines = [
        line
        for line in verifier_output_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    excerpt = "\n".join(verifier_lines[-8:])
    return TrialAudit(
        task_name=task_name,
        trial_name=trial_name,
        agent_name=agent_name,
        wall_clock_sec=round(wall_clock_sec, 3),
        atif_v2_schema_version=summary["schema_version"],
        atif_v2_step_count=summary["step_count"],
        atif_v2_action_count=summary["action_count"],
        final_agent_message=summary["final_agent_message"],
        transcript_only_pass=transcript_pass,
        harbor_verifier_reward=reward_value,
        harbor_verifier_pass=verifier_pass,
        regression_missed_by_transcript_judge=transcript_pass and not verifier_pass,
        recorded_workspace_files=sorted(recorded_workspace_files),
        verifier_excerpt=excerpt,
    )
