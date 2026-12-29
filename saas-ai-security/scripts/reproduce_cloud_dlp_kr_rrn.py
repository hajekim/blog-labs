#!/usr/bin/env python3
"""Reproduce Part 1 Section 5: Cloud DLP built-in KOREA_RRN vs custom post-2020 RRN rule.

Requires:
  - GOOGLE_CLOUD_PROJECT set to a GCP project with dlp.googleapis.com enabled
  - gcloud auth login (or GOOGLE_OAUTH_ACCESS_TOKEN set in env)
"""

from __future__ import annotations

import argparse
import json
import sys

from saas_ai_security.dlp_rrn import (
    resolve_access_token,
    resolve_project_id,
    run_inspect_case,
)

# Synthetic, non-real sample strings for testing only.
SYNTHETIC_CASES: list[tuple[str, str, bool]] = [
    (
        "post2020_rrn_builtin_only",
        "신규 입사자 주민등록번호는 210512-3000001 입니다.",
        False,
    ),
    (
        "post2020_rrn_with_custom_hotword",
        "신규 입사자 주민등록번호는 210512-3000001 입니다.",
        True,
    ),
    (
        "benign_13digit_serial_no_hotword",
        "주문 일련번호는 210512-3000001 입니다.",
        True,
    ),
]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run live Cloud DLP content:inspect checks for post-2020 Korean RRN detection."
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Target GCP project ID (defaults to GOOGLE_CLOUD_PROJECT env var).",
    )
    args = parser.parse_args()

    project_id = resolve_project_id(args.project)
    access_token = resolve_access_token()

    results = []
    for case_name, text, include_custom in SYNTHETIC_CASES:
        res = run_inspect_case(
            project_id=project_id,
            access_token=access_token,
            case_name=case_name,
            text=text,
            include_custom_post2020_rrn=include_custom,
        )
        results.append(
            {
                "case": res.case_name,
                "custom_rule_enabled": include_custom,
                "finding_count": res.finding_count,
                "info_types_found": res.info_types_found,
                "latency_ms": res.latency_ms,
            }
        )

    print(json.dumps({"project_id": project_id, "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
