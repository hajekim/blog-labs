"""Analyze two kube-apiserver /metrics snapshots for Go GC pressure and sticky degradation."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

PROM_LINE_RE = re.compile(
    r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)"
    r"(?:\{(?P<labels>[^}]*)\})?"
    r"\s+(?P<value>[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|NaN|\+Inf|-Inf)"
    r"(?:\s+\d+)?$"
)
LABEL_PAIR_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:\\.|[^"\\])*)"')

TARGET_METRICS = frozenset(
    {
        "go_memstats_alloc_bytes_total",
        "apiserver_watch_cache_consistent_read_total",
        "apiserver_watch_cache_read_wait_seconds_sum",
        "apiserver_watch_cache_read_wait_seconds_count",
        "apiserver_watch_cache_read_wait_seconds_bucket",
        "apiserver_watch_cache_watcher_stalls_total",
        "apiserver_terminated_watchers_total",
    }
)


@dataclass(frozen=True)
class MetricsSnapshot:
    """Aggregated counter totals extracted from a kube-apiserver /metrics text scrape."""

    alloc_bytes_total: float
    consistent_read_total: float
    consistent_read_fallback_total: float
    read_wait_seconds_sum: float
    read_wait_seconds_count: float
    read_wait_gt_3s_count: float
    watcher_stalls_total: float
    terminated_watchers_total: float


@dataclass(frozen=True)
class GCDegradationReport:
    """Delta metrics and sticky degradation risk classification between two snapshots."""

    interval_seconds: float
    alloc_rate_gb_per_sec: float
    consistent_read_delta: float
    consistent_read_fallback_delta: float
    fallback_ratio_pct: float
    avg_read_wait_ms: float
    read_wait_gt_3s_delta: float
    watcher_stalls_delta: float
    terminated_watchers_delta: float
    status: str
    warnings: list[str]


def _parse_labels(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    return {match.group(1): match.group(2) for match in LABEL_PAIR_RE.finditer(raw)}


def parse_metrics_snapshot(text: str) -> MetricsSnapshot:
    """Parse Prometheus exposition text from kube-apiserver /metrics.

    Raises ValueError if go_memstats_alloc_bytes_total is missing.
    """
    alloc_bytes: float | None = None
    consistent_total = 0.0
    consistent_fallback = 0.0
    wait_sum = 0.0
    wait_count = 0.0
    wait_le_3 = 0.0
    seen_le_3 = False
    wait_inf = 0.0
    watcher_stalls = 0.0
    terminated_watchers = 0.0

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = PROM_LINE_RE.match(stripped)
        if not match:
            continue
        name = match.group("name")
        if name not in TARGET_METRICS:
            continue
        value = float(match.group("value"))
        labels = _parse_labels(match.group("labels"))

        if name == "go_memstats_alloc_bytes_total":
            alloc_bytes = value
        elif name == "apiserver_watch_cache_consistent_read_total":
            consistent_total += value
            if labels.get("fallback") == "true":
                consistent_fallback += value
        elif name == "apiserver_watch_cache_read_wait_seconds_sum":
            wait_sum += value
        elif name == "apiserver_watch_cache_read_wait_seconds_count":
            wait_count += value
        elif name == "apiserver_watch_cache_read_wait_seconds_bucket":
            le = labels.get("le")
            if le == "+Inf":
                wait_inf += value
            elif le is not None:
                try:
                    if float(le) == 3.0:
                        wait_le_3 += value
                        seen_le_3 = True
                except ValueError:
                    continue
        elif name == "apiserver_watch_cache_watcher_stalls_total":
            watcher_stalls += value
        elif name == "apiserver_terminated_watchers_total":
            terminated_watchers += value

    if alloc_bytes is None:
        raise ValueError("Missing required metric: go_memstats_alloc_bytes_total")

    wait_gt_3s = max(0.0, wait_inf - wait_le_3) if seen_le_3 else 0.0

    return MetricsSnapshot(
        alloc_bytes_total=alloc_bytes,
        consistent_read_total=consistent_total,
        consistent_read_fallback_total=consistent_fallback,
        read_wait_seconds_sum=wait_sum,
        read_wait_seconds_count=wait_count,
        read_wait_gt_3s_count=wait_gt_3s,
        watcher_stalls_total=watcher_stalls,
        terminated_watchers_total=terminated_watchers,
    )


def analyze_gc_delta(
    t0: MetricsSnapshot,
    t1: MetricsSnapshot,
    interval_seconds: float,
    alloc_warn_gb_per_sec: float = 4.0,
    alloc_crit_gb_per_sec: float = 5.5,
) -> GCDegradationReport:
    """Compute allocation rate and sticky degradation indicators between t0 and t1.

    Raises ValueError if interval_seconds <= 0 or alloc_bytes_total decreased (counter reset).
    """
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be positive")
    alloc_delta = t1.alloc_bytes_total - t0.alloc_bytes_total
    if alloc_delta < 0:
        raise ValueError("go_memstats_alloc_bytes_total decreased (apiserver restarted between snapshots)")

    alloc_rate_gb = (alloc_delta / interval_seconds) / 1e9
    consistent_delta = max(0.0, t1.consistent_read_total - t0.consistent_read_total)
    fallback_delta = max(0.0, t1.consistent_read_fallback_total - t0.consistent_read_fallback_total)
    fallback_ratio = (fallback_delta / consistent_delta * 100.0) if consistent_delta > 0 else 0.0

    wait_sum_delta = max(0.0, t1.read_wait_seconds_sum - t0.read_wait_seconds_sum)
    wait_count_delta = max(0.0, t1.read_wait_seconds_count - t0.read_wait_seconds_count)
    avg_wait_ms = (wait_sum_delta / wait_count_delta * 1000.0) if wait_count_delta > 0 else 0.0
    wait_gt_3s_delta = max(0.0, t1.read_wait_gt_3s_count - t0.read_wait_gt_3s_count)

    stalls_delta = max(0.0, t1.watcher_stalls_total - t0.watcher_stalls_total)
    terminated_delta = max(0.0, t1.terminated_watchers_total - t0.terminated_watchers_total)

    warnings: list[str] = []
    severity = "HEALTHY"

    if alloc_rate_gb >= alloc_crit_gb_per_sec:
        severity = "CRITICAL"
        warnings.append(
            f"Allocation rate {alloc_rate_gb:.2f} GB/s is near the 6-8 GB/s Go GC sweep ceiling."
        )
    elif alloc_rate_gb >= alloc_warn_gb_per_sec:
        severity = "WARNING"
        warnings.append(
            f"Allocation rate {alloc_rate_gb:.2f} GB/s exceeded early-warning threshold ({alloc_warn_gb_per_sec:.1f} GB/s)."
        )

    if fallback_delta > 0:
        if fallback_ratio >= 5.0:
            severity = "CRITICAL"
        elif severity == "HEALTHY":
            severity = "WARNING"
        warnings.append(
            f"Direct etcd fallback triggered ({int(fallback_delta)} reads, {fallback_ratio:.2f}% of consistent reads)."
        )

    if wait_gt_3s_delta > 0:
        severity = "CRITICAL"
        warnings.append(
            f"Watch-cache read wait exceeded 3s ({int(wait_gt_3s_delta)} requests); sticky degradation risk."
        )

    if terminated_delta > 0:
        if terminated_delta >= 10:
            severity = "CRITICAL"
        elif severity == "HEALTHY":
            severity = "WARNING"
        warnings.append(
            f"Forced watcher terminations detected ({int(terminated_delta)}); risk of client re-list storm."
        )

    if stalls_delta > 0 and severity == "HEALTHY":
        severity = "WARNING"
        warnings.append(
            f"Watcher stalls detected ({int(stalls_delta)}); check slow consumers or WatchCacheStallResume."
        )

    return GCDegradationReport(
        interval_seconds=interval_seconds,
        alloc_rate_gb_per_sec=round(alloc_rate_gb, 3),
        consistent_read_delta=consistent_delta,
        consistent_read_fallback_delta=fallback_delta,
        fallback_ratio_pct=round(fallback_ratio, 2),
        avg_read_wait_ms=round(avg_wait_ms, 2),
        read_wait_gt_3s_delta=wait_gt_3s_delta,
        watcher_stalls_delta=stalls_delta,
        terminated_watchers_delta=terminated_delta,
        status=severity,
        warnings=warnings,
    )


def format_text_report(report: GCDegradationReport) -> str:
    """Format a GCDegradationReport as an operator-readable summary."""
    lines = [
        f"Status                    : {report.status}",
        f"Interval                  : {report.interval_seconds:.1f} s",
        f"Go Allocation Rate        : {report.alloc_rate_gb_per_sec:.3f} GB/s (GC ceiling: 6-8 GB/s)",
        f"Consistent Read Fallback  : {int(report.consistent_read_fallback_delta)} / {int(report.consistent_read_delta)} ({report.fallback_ratio_pct:.2f}%)",
        f"Avg Watch-Cache Wait      : {report.avg_read_wait_ms:.2f} ms (>3s count: {int(report.read_wait_gt_3s_delta)})",
        f"Watcher Stalls / Drops    : {int(report.watcher_stalls_delta)} stalls / {int(report.terminated_watchers_delta)} terminated",
    ]
    if report.warnings:
        lines.append("")
        lines.append("Warnings:")
        for msg in report.warnings:
            lines.append(f"  - {msg}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for comparing two kube-apiserver /metrics snapshots."""
    parser = argparse.ArgumentParser(
        description="Compare two kube-apiserver /metrics snapshots for Go GC pressure and sticky degradation."
    )
    parser.add_argument("t0_path", help="Path to earlier /metrics snapshot.")
    parser.add_argument("t1_path", help="Path to later /metrics snapshot.")
    parser.add_argument(
        "--interval",
        type=float,
        required=True,
        help="Elapsed seconds between t0 and t1 snapshots.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output machine-readable JSON instead of plain text.",
    )
    args = parser.parse_args(argv)

    t0 = parse_metrics_snapshot(Path(args.t0_path).read_text(encoding="utf-8"))
    t1 = parse_metrics_snapshot(Path(args.t1_path).read_text(encoding="utf-8"))
    report = analyze_gc_delta(t0, t1, interval_seconds=args.interval)

    if args.as_json:
        sys.stdout.write(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_text_report(report) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
