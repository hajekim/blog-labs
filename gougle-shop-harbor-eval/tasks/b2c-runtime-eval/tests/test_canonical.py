"""Canonical isolated verifier for Track 2 B2C runtime eval."""

from __future__ import annotations

import json
from pathlib import Path


def test_b2c_runtime_eval_output_passes_all_10_cases() -> None:
    out_path = Path("/app/b2c_eval_output.json")
    assert out_path.exists(), "b2c_eval_output.json was not exported"
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["suite"] == "local_deterministic_parity"
    assert payload["total"] == 10
    assert payload["passed"] == 10
    assert len(payload["results"]) == 10
    assert all(row["passed"] is True for row in payload["results"])
