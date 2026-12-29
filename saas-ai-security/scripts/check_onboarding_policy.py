#!/usr/bin/env python3
"""CLI tool to validate a third-party SaaS or Enterprise AI connector onboarding YAML manifest."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

from saas_ai_security.policy_gate import (
    AiConnectorManifest,
    SaasOnboardingManifest,
    evaluate_ai_manifest,
    evaluate_saas_manifest,
    load_yaml_file,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate a SaaS (Part 1) or Enterprise AI connector (Part 2) onboarding manifest."
    )
    parser.add_argument(
        "--type",
        dest="manifest_type",
        choices=("saas", "ai"),
        required=True,
        help="Manifest schema type: 'saas' (Part 1, 7 rules) or 'ai' (Part 2, 11 rules).",
    )
    parser.add_argument(
        "--date",
        dest="eval_date",
        default=date.today().isoformat(),
        help="Evaluation date in YYYY-MM-DD format (defaults to today).",
    )
    parser.add_argument("manifest", type=Path, help="Path to YAML manifest file.")
    args = parser.parse_args()

    evaluation_date = date.fromisoformat(args.eval_date)
    raw = load_yaml_file(args.manifest)

    if args.manifest_type == "saas":
        result = evaluate_saas_manifest(SaasOnboardingManifest.model_validate(raw), evaluation_date)
    else:
        result = evaluate_ai_manifest(AiConnectorManifest.model_validate(raw), evaluation_date)

    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    return 0 if result.allowed else 1


if __name__ == "__main__":
    sys.exit(main())
