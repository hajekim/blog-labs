"""Audit Kubernetes Pod JSON payloads for managedFields bloat and GC write headroom."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

AMPLIFICATION_FACTORS: dict[str, int] = {
    "v1.36": 152,
    "v1.37": 93,
    "v1.38": 54,
}

DEFAULT_GC_CEILING_GB_PER_SEC: tuple[float, float] = (6.0, 8.0)


@dataclass(frozen=True)
class PodAuditItem:
    """Serialized size and managedFields breakdown for a single Pod."""

    namespace: str
    name: str
    json_bytes: int
    gzip_bytes: int
    managed_fields_bytes: int
    managed_fields_pct: float
    field_manager_count: int
    field_managers: list[str]


@dataclass(frozen=True)
class ReleaseHeadroom:
    """Projected maximum healthy write QPS against the Go GC allocation wall."""

    release: str
    amplification_factor: int
    estimated_alloc_kib_per_write: float
    max_qps_at_6gbs: int
    max_qps_at_8gbs: int


@dataclass(frozen=True)
class PodBloatReport:
    """Cluster-level summary of Pod payload sizes and GC write headroom."""

    pod_count: int
    avg_json_bytes: float
    p95_json_bytes: int
    max_json_bytes: int
    avg_gzip_bytes: float
    avg_managed_fields_pct: float
    max_managed_fields_pct: float
    high_bloat_pods: list[PodAuditItem]
    gc_headroom_by_release: list[ReleaseHeadroom]


def _compact_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def audit_pod(pod: dict[str, Any]) -> PodAuditItem:
    """Compute JSON, gzip, and managedFields byte shares for one Pod object.

    Raises ValueError if the input is not a dict with metadata.
    """
    if not isinstance(pod, dict):
        raise ValueError("Pod entry must be a JSON object")
    metadata = pod.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("Pod entry missing 'metadata' object")

    raw_json = _compact_json_bytes(pod)
    json_bytes = len(raw_json)
    gzip_bytes = len(gzip.compress(raw_json, compresslevel=6))

    managed_fields = metadata.get("managedFields") or []
    if not isinstance(managed_fields, list):
        raise ValueError("metadata.managedFields must be a list when present")

    mf_bytes = len(_compact_json_bytes(managed_fields)) if managed_fields else 0
    mf_pct = round((mf_bytes / json_bytes) * 100.0, 2) if json_bytes > 0 else 0.0
    managers = sorted(
        {
            str(entry.get("manager", "unknown"))
            for entry in managed_fields
            if isinstance(entry, dict)
        }
    )

    return PodAuditItem(
        namespace=str(metadata.get("namespace", "default")),
        name=str(metadata.get("name", "unknown")),
        json_bytes=json_bytes,
        gzip_bytes=gzip_bytes,
        managed_fields_bytes=mf_bytes,
        managed_fields_pct=mf_pct,
        field_manager_count=len(managers),
        field_managers=managers,
    )


def project_gc_headroom(
    avg_pod_bytes: float,
    gc_ceiling_gb_per_sec: tuple[float, float] = DEFAULT_GC_CEILING_GB_PER_SEC,
) -> list[ReleaseHeadroom]:
    """Project healthy write QPS across Kubernetes v1.36-v1.38 allocation factors.

    Formula: Max QPS = GC Alloc Ceiling (B/s) / (avg_pod_bytes * amplification_factor).
    """
    if avg_pod_bytes <= 0:
        raise ValueError("avg_pod_bytes must be positive")
    low_gb, high_gb = gc_ceiling_gb_per_sec
    if low_gb <= 0 or high_gb < low_gb:
        raise ValueError("gc_ceiling_gb_per_sec must satisfy 0 < low <= high")

    results: list[ReleaseHeadroom] = []
    for release, factor in AMPLIFICATION_FACTORS.items():
        alloc_per_write_bytes = avg_pod_bytes * factor
        results.append(
            ReleaseHeadroom(
                release=release,
                amplification_factor=factor,
                estimated_alloc_kib_per_write=round(alloc_per_write_bytes / 1024.0, 1),
                max_qps_at_6gbs=int((low_gb * 1e9) / alloc_per_write_bytes),
                max_qps_at_8gbs=int((high_gb * 1e9) / alloc_per_write_bytes),
            )
        )
    return results


def extract_pods_from_payload(payload: Any) -> list[dict[str, Any]]:
    """Extract Pod dicts from either a PodList (`items`) or a single Pod JSON object."""
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        return [item for item in payload["items"] if isinstance(item, dict)]
    if isinstance(payload, dict) and payload.get("kind") == "Pod":
        return [payload]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    raise ValueError("Input JSON must be a Kubernetes PodList, Pod object, or list of Pods")


def audit_pod_list(
    payload: Any,
    bloat_pct_threshold: float = 30.0,
    top_n: int = 10,
) -> PodBloatReport:
    """Audit all Pods in a kubectl JSON payload and project GC write headroom."""
    pods = extract_pods_from_payload(payload)
    if not pods:
        raise ValueError("No Pod objects found in input JSON")

    items = [audit_pod(pod) for pod in pods]
    sorted_sizes = sorted(item.json_bytes for item in items)
    p95_idx = min(len(sorted_sizes) - 1, int(len(sorted_sizes) * 0.95))

    avg_json = sum(item.json_bytes for item in items) / len(items)
    avg_gzip = sum(item.gzip_bytes for item in items) / len(items)
    avg_mf_pct = sum(item.managed_fields_pct for item in items) / len(items)

    high_bloat = sorted(
        [item for item in items if item.managed_fields_pct >= bloat_pct_threshold],
        key=lambda x: (x.managed_fields_pct, x.json_bytes),
        reverse=True,
    )[:top_n]

    return PodBloatReport(
        pod_count=len(items),
        avg_json_bytes=round(avg_json, 1),
        p95_json_bytes=sorted_sizes[p95_idx],
        max_json_bytes=sorted_sizes[-1],
        avg_gzip_bytes=round(avg_gzip, 1),
        avg_managed_fields_pct=round(avg_mf_pct, 2),
        max_managed_fields_pct=max(item.managed_fields_pct for item in items),
        high_bloat_pods=high_bloat,
        gc_headroom_by_release=project_gc_headroom(avg_json),
    )


def format_text_report(report: PodBloatReport) -> str:
    """Format a PodBloatReport as a compact operator-readable summary."""
    lines = [
        f"Pods audited          : {report.pod_count}",
        f"Avg / P95 / Max JSON  : {report.avg_json_bytes:.1f} B / {report.p95_json_bytes} B / {report.max_json_bytes} B",
        f"Avg Gzip Wire Size    : {report.avg_gzip_bytes:.1f} B",
        f"Avg / Max managedFields: {report.avg_managed_fields_pct:.2f}% / {report.max_managed_fields_pct:.2f}%",
        "",
        "Projected Write QPS Headroom (Go GC 6-8 GB/s ceiling, based on avg Pod size):",
    ]
    for item in report.gc_headroom_by_release:
        lines.append(
            f"  {item.release} ({item.amplification_factor:3d}x): "
            f"~{item.estimated_alloc_kib_per_write:7.1f} KiB/write -> "
            f"{item.max_qps_at_6gbs:5d} - {item.max_qps_at_8gbs:5d} QPS"
        )

    if report.high_bloat_pods:
        lines.append("")
        lines.append("High managedFields Bloat Pods:")
        for pod in report.high_bloat_pods:
            lines.append(
                f"  {pod.namespace}/{pod.name}: "
                f"JSON={pod.json_bytes} B, gzip={pod.gzip_bytes} B, "
                f"managedFields={pod.managed_fields_bytes} B ({pod.managed_fields_pct:.1f}%), "
                f"managers={pod.field_manager_count}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for auditing kubectl Pod JSON files or stdin."""
    parser = argparse.ArgumentParser(
        description="Audit Kubernetes Pod JSON payloads for managedFields bloat and GC headroom."
    )
    parser.add_argument(
        "input_path",
        help="Path to kubectl get pods -A -o json output, or '-' to read from stdin.",
    )
    parser.add_argument(
        "--bloat-threshold",
        type=float,
        default=30.0,
        help="Minimum managedFields byte share (%%) to flag in high_bloat_pods (default: 30.0).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output machine-readable JSON instead of plain text.",
    )
    args = parser.parse_args(argv)

    raw_text = (
        sys.stdin.read()
        if args.input_path == "-"
        else Path(args.input_path).read_text(encoding="utf-8")
    )
    payload = json.loads(raw_text)
    report = audit_pod_list(payload, bloat_pct_threshold=args.bloat_threshold)

    if args.as_json:
        sys.stdout.write(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_text_report(report) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
