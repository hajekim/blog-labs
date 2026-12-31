"""Result validation and practical diagnostics for Iceberg v2/v3 MoR and OCC labs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def load_lab_results(path: Path) -> dict[str, Any]:
    """Load merged lab results JSON from disk."""
    if not path.is_file():
        raise FileNotFoundError(f"Lab results file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def classify_iceberg_exception(error_text: str) -> str:
    """Classify an Iceberg exception string by operational retryability."""
    if "ValidationException" in error_text:
        return "non_retryable_validation_conflict"
    if "CommitFailedException" in error_text:
        return "retryable_catalog_cas_conflict"
    if "RESTException" in error_text or "UnsupportedOperationException" in error_text:
        return "client_catalog_compatibility_error"
    return "unknown"


def check_delete_files_sql(sql: str) -> list[str]:
    """Flag delete_files metadata queries that omit file_format when inspecting content."""
    warnings: list[str] = []
    lowered = " ".join(sql.lower().split())
    if ".delete_files" not in lowered:
        return warnings
    has_content = bool(re.search(r"\bcontent\b", lowered))
    has_file_format = bool(re.search(r"\bfile_format\b", lowered))
    if has_content and not has_file_format:
        warnings.append(
            "Query inspects delete_files.content without file_format; "
            "both v2 Parquet positional deletes and v3 Puffin DVs share content=1."
        )
    return warnings


def validate_lab_a(lab_a: dict[str, Any]) -> dict[str, Any]:
    """Validate Lab A metadata, read parity, and one-way v3 upgrade invariants."""
    v2_del = lab_a["metadata"]["orders_v2"]["delete_summary"][0]
    v3_del = lab_a["metadata"]["orders_v3"]["delete_summary"][0]

    if v2_del["content"] != 1 or v2_del["file_format"] != "PARQUET":
        raise ValueError(f"Expected v2 PARQUET position deletes (content=1), got: {v2_del}")
    if v3_del["content"] != 1 or v3_del["file_format"] != "PUFFIN":
        raise ValueError(f"Expected v3 PUFFIN deletion vectors (content=1), got: {v3_del}")

    v3_samples = lab_a["metadata"]["orders_v3"]["delete_samples"]
    if not v3_samples:
        raise ValueError("Missing v3 delete_files sample rows.")
    for sample in v3_samples:
        if sample.get("content_offset") is None or sample.get("content_size_in_bytes") is None:
            raise ValueError(f"v3 Puffin DV missing byte range metadata: {sample}")
        if not sample.get("referenced_data_file"):
            raise ValueError(f"v3 Puffin DV missing referenced_data_file: {sample}")

    reads = lab_a["reads"]
    if not reads.get("parity_verified"):
        raise ValueError("Lab A read parity between v2 and v3 was not verified.")

    full_v2 = float(reads["full_scan_v2"]["summary"]["median_ms"])
    full_v3 = float(reads["full_scan_v3"]["summary"]["median_ms"])
    hot_v2 = float(reads["hot_partition_v2"]["summary"]["median_ms"])
    hot_v3 = float(reads["hot_partition_v3"]["summary"]["median_ms"])

    if lab_a["one_way_upgrade"]["format_version_after_alter"] != "3":
        raise ValueError("One-way upgrade did not transition orders_v2 to format-version=3.")

    return {
        "v2_delete_format": v2_del["file_format"],
        "v3_delete_format": v3_del["file_format"],
        "full_scan_reduction_pct": round((1.0 - full_v3 / full_v2) * 100.0, 1),
        "hot_partition_reduction_pct": round((1.0 - hot_v3 / hot_v2) * 100.0, 1),
    }


def validate_legacy_reader(legacy: dict[str, Any]) -> dict[str, Any]:
    """Validate that Iceberg 1.6.1 fails to read upgraded and native v3 tables."""
    probes = legacy["probes"]
    if len(probes) < 2:
        raise ValueError("Expected at least 2 legacy reader probes (orders_v2 and orders_v3).")
    for probe in probes:
        if probe["succeeded"]:
            raise ValueError(f"Legacy 1.6.1 reader unexpectedly read v3 table: {probe['table']}")
        if classify_iceberg_exception(probe["error_excerpt"]) != "client_catalog_compatibility_error":
            raise ValueError(f"Unexpected legacy error classification: {probe}")
    return {
        "runtime": legacy["iceberg_runtime"],
        "failed_tables": [p["table"] for p in probes],
    }


def validate_lab_b(lab_b: dict[str, Any]) -> dict[str, Any]:
    """Validate Lab B OCC conflict separation and closed-partition compaction recovery."""
    overlap = lab_b["validation_exception_overlap"]
    for ver in ("v2", "v3"):
        section = overlap[ver]
        errors: list[str] = []
        if section.get("error_excerpt"):
            errors.append(section["error_excerpt"])
        errors.extend(section.get("worker_summary", {}).get("errors", []))
        if section.get("validation_exception_reproduced") is not True:
            raise ValueError(f"validation_exception_reproduced flag is not True for {ver}.")
        if not any(
            classify_iceberg_exception(err) == "non_retryable_validation_conflict"
            for err in errors
        ):
            raise ValueError(f"ValidationException was not reproduced for {ver}.")

    cas = lab_b["commit_failed_exception_cas"]
    if not cas["retries_0"]["commit_failed_exception_seen"]:
        raise ValueError("CommitFailedException was not reproduced when retries=0.")
    if cas["retries_10"]["failed"] != 0:
        raise ValueError("Non-overlapping concurrent appends still failed with retries=10.")

    iso = lab_b["closed_partition_isolation"]
    for ver in ("v2", "v3"):
        entry = iso[ver]
        if not entry["compaction_succeeded"]:
            raise ValueError(f"Closed-partition compaction failed for {ver}.")
        if entry["rewrite_data_files"]["failed_data_files_count"] != 0:
            raise ValueError(f"Closed-partition rewrite had failed files for {ver}.")
        if entry["concurrent_active_writer"]["failed"] != 0:
            raise ValueError(f"Active-partition concurrent writer failed for {ver}.")

    return {
        "v2_removed_deletes_in_rewrite_data": iso["v2"]["rewrite_data_files"][
            "removed_delete_files_count"
        ],
        "v3_removed_deletes_in_rewrite_data": iso["v3"]["rewrite_data_files"][
            "removed_delete_files_count"
        ],
        "cas_retries_0_failures": cas["retries_0"]["failed"],
        "cas_retries_10_failures": cas["retries_10"]["failed"],
    }
