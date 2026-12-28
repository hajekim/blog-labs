"""CLI entrypoint for the Gemini Decisions API routing & benchmark lab."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from decisions_routing_lab.benchmark import (
    run_interleaved_benchmark,
    run_quirk_verifications,
)
from decisions_routing_lab.models import BenchmarkReport, QuirkVerificationReport

PROJECT_PLACEHOLDER = "[YOUR_PROJECT_ID]"


def _resolve_project_id(cli_project: str | None) -> str:
    project = cli_project or os.environ.get("GOOGLE_CLOUD_PROJECT", PROJECT_PLACEHOLDER)
    if not project or project == PROJECT_PLACEHOLDER:
        raise ValueError(
            "GOOGLE_CLOUD_PROJECT is not configured. "
            "Export GOOGLE_CLOUD_PROJECT or pass --project before running live tests."
        )
    return project


def _render_markdown(
    benchmark: BenchmarkReport | None,
    quirks: QuirkVerificationReport | None,
) -> str:
    lines: list[str] = ["# Gemini Decisions API Routing & Benchmark Report", ""]
    if benchmark is not None:
        d = benchmark.decision_summary
        g = benchmark.generative_summary
        lines.append("## Interleaved A/B Benchmark")
        lines.append(
            f"- Location: `{benchmark.location}`, runs/case: `{benchmark.runs_per_case}`, "
            f"cases: `{len(benchmark.case_ids)}`, questions/call: `{benchmark.question_count}`"
        )
        lines.append(
            f"- `{d.model}` (`decision_api`): calls={d.succeeded_calls}/{d.total_calls}, "
            f"median={d.latency_median_ms}ms (range {d.latency_min_ms}-{d.latency_max_ms}ms), "
            f"in={d.total_input_tokens}, out={d.total_output_tokens}, "
            f"cost=${d.total_cost_usd:.6f}, parse_err={d.parse_error_count}, "
            f"api_err={d.api_error_count}, 429={d.rate_limit_count}"
        )
        lines.append(
            f"- `{g.model}` (`generative_json`): calls={g.succeeded_calls}/{g.total_calls}, "
            f"median={g.latency_median_ms}ms (range {g.latency_min_ms}-{g.latency_max_ms}ms), "
            f"in={g.total_input_tokens}, out={g.total_output_tokens}, "
            f"thoughts={g.total_thoughts_tokens}, cost=${g.total_cost_usd:.6f}, "
            f"parse_err={g.parse_error_count}, api_err={g.api_error_count}, 429={g.rate_limit_count}"
        )
        lines.append(f"- Total estimated benchmark cost: `${benchmark.total_estimated_cost_usd:.6f}`")
        lines.append("")

    if quirks is not None:
        lines.append("## Documented Quirk Verification")
        lines.append(
            f"- Extreme `noul` probabilities: `{quirks.extreme_noul}` "
            f"(exceeds Decision 1 [0.01, 0.99] bounds: `{quirks.extreme_noul_exceeds_decision1_bounds}`)"
        )
        lines.append(
            f"- `score` confidence vs `max(probabilities)`: "
            f"`{quirks.score_confidence}` vs `{quirks.score_max_probability}` "
            f"(spread-aware: `{quirks.score_confidence_is_spread_aware}`)"
        )
        lines.append(
            f"- Batch packing (`solo` vs `+{quirks.batch_packing_sibling_count}` siblings): "
            f"`{quirks.batch_packing_solo_noul}` vs `{quirks.batch_packing_packed_noul}` "
            f"(abs delta=`{quirks.batch_packing_abs_delta}`)"
        )
        lines.append(
            f"- Choice UTF-8 key order (`none_of_the_above` mid vs `z_other` last): "
            f"winners=`{quirks.choice_order_mid_winner}` / `{quirks.choice_order_last_winner}`, "
            f"target prob delta=`{quirks.choice_order_target_prob_delta}`"
        )
        lines.append(f"- Estimated quirk verification cost: `${quirks.total_estimated_cost_usd:.6f}`")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Gemini Decisions API live A/B benchmark and quirk verification lab."
    )
    parser.add_argument("--mode", choices=("benchmark", "quirks", "all"), default="all")
    parser.add_argument("--project", default=None)
    parser.add_argument("--location", default="global")
    parser.add_argument("--decision-model", default="gemini-decision-2")
    parser.add_argument("--baseline-model", default="gemini-helium")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument(
        "--no-user-project-header",
        action="store_true",
        help="Omit X-Goog-User-Project header (recommended for service account credentials).",
    )
    parser.add_argument("--output", default=None)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()

    project = _resolve_project_id(args.project)
    benchmark_report: BenchmarkReport | None = None
    quirk_report: QuirkVerificationReport | None = None
    payload: dict[str, object] = {}

    send_user_project_header = not args.no_user_project_header

    if args.mode in ("benchmark", "all"):
        benchmark_report = run_interleaved_benchmark(
            project=project,
            location=args.location,
            decision_model=args.decision_model,
            baseline_model=args.baseline_model,
            runs_per_case=args.runs,
            send_user_project_header=send_user_project_header,
        )
        payload["benchmark"] = benchmark_report.model_dump()

    if args.mode in ("quirks", "all"):
        quirk_report = run_quirk_verifications(
            project=project,
            location=args.location,
            model=args.decision_model,
            send_user_project_header=send_user_project_header,
        )
        payload["quirks"] = quirk_report.model_dump()

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if args.format == "json":
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(_render_markdown(benchmark_report, quirk_report) + "\n")


if __name__ == "__main__":
    main()
