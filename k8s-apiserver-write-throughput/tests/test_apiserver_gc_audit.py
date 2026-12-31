"""Unit tests for apiserver_gc_audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from k8s_apiserver_audit.apiserver_gc_audit import (
    analyze_gc_delta,
    format_text_report,
    main,
    parse_metrics_snapshot,
)

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def test_healthy_snapshot_pair() -> None:
    t0 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t0.txt").read_text(encoding="utf-8"))
    t1 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t1_healthy.txt").read_text(encoding="utf-8"))
    report = analyze_gc_delta(t0, t1, interval_seconds=60.0)
    assert report.status == "HEALTHY"
    assert report.alloc_rate_gb_per_sec == pytest.approx(1.7, abs=0.01)
    assert report.fallback_ratio_pct == 0.0
    assert report.read_wait_gt_3s_delta == 0.0
    assert report.terminated_watchers_delta == 0.0
    assert report.warnings == []


def test_degraded_snapshot_pair_triggers_sticky_degradation_critical() -> None:
    t0 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t0.txt").read_text(encoding="utf-8"))
    t1 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t1_degraded.txt").read_text(encoding="utf-8"))
    report = analyze_gc_delta(t0, t1, interval_seconds=60.0)
    assert report.status == "CRITICAL"
    assert report.alloc_rate_gb_per_sec == pytest.approx(6.7, abs=0.05)
    assert report.consistent_read_fallback_delta == 1800.0
    assert report.fallback_ratio_pct > 10.0
    assert report.read_wait_gt_3s_delta == 900.0
    assert report.watcher_stalls_delta == 16.0
    assert report.terminated_watchers_delta == 25.0
    assert len(report.warnings) >= 4


def test_parse_missing_alloc_metric_raises() -> None:
    with pytest.raises(ValueError, match="go_memstats_alloc_bytes_total"):
        parse_metrics_snapshot("# empty metrics\n")


def test_analyze_rejects_counter_reset_or_bad_interval() -> None:
    t0 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t1_healthy.txt").read_text(encoding="utf-8"))
    t1 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t0.txt").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="decreased"):
        analyze_gc_delta(t0, t1, interval_seconds=60.0)
    with pytest.raises(ValueError, match="positive"):
        analyze_gc_delta(t1, t0, interval_seconds=0.0)


def test_cli_outputs_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    t0 = str(SAMPLES_DIR / "metrics_t0.txt")
    t1 = str(SAMPLES_DIR / "metrics_t1_degraded.txt")
    assert main([t0, t1, "--interval", "60"]) == 0
    text_out = capsys.readouterr().out
    assert "Status                    : CRITICAL" in text_out
    assert "Warnings:" in text_out

    assert main([t0, t1, "--interval", "60", "--json"]) == 0
    json_out = json.loads(capsys.readouterr().out)
    assert json_out["status"] == "CRITICAL"
    assert json_out["terminated_watchers_delta"] == 25.0


def test_format_text_report_includes_gc_ceiling() -> None:
    t0 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t0.txt").read_text(encoding="utf-8"))
    t1 = parse_metrics_snapshot((SAMPLES_DIR / "metrics_t1_healthy.txt").read_text(encoding="utf-8"))
    rendered = format_text_report(analyze_gc_delta(t0, t1, interval_seconds=60.0))
    assert "GC ceiling: 6-8 GB/s" in rendered
