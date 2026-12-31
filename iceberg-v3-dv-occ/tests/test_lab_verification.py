"""Offline verification tests for captured Docker Spark + Iceberg lab results."""

from __future__ import annotations

from pathlib import Path

import pytest

from iceberg_dv_occ import (
    check_delete_files_sql,
    classify_iceberg_exception,
    load_lab_results,
    validate_lab_a,
    validate_lab_b,
    validate_legacy_reader,
)

RESULTS_FILE = Path(__file__).resolve().parents[1] / "results" / "lab_results.json"


def test_real_lab_a_results_pass_invariants() -> None:
    data = load_lab_results(RESULTS_FILE)
    summary = validate_lab_a(data["lab_a"])

    assert summary["v2_delete_format"] == "PARQUET"
    assert summary["v3_delete_format"] == "PUFFIN"
    assert summary["full_scan_reduction_pct"] > 40.0
    assert summary["hot_partition_reduction_pct"] > 40.0


def test_real_legacy_reader_results_fail_on_v3() -> None:
    data = load_lab_results(RESULTS_FILE)
    summary = validate_legacy_reader(data["lab_legacy_reader"])

    assert summary["runtime"] == "1.6.1"
    assert summary["failed_tables"] == [
        "rest.analytics.orders_v2",
        "rest.analytics.orders_v3",
    ]


def test_real_lab_b_occ_separation_and_isolation() -> None:
    data = load_lab_results(RESULTS_FILE)
    summary = validate_lab_b(data["lab_b"])

    assert summary["cas_retries_0_failures"] > 0
    assert summary["cas_retries_10_failures"] == 0
    assert summary["v2_removed_deletes_in_rewrite_data"] == 0
    assert summary["v3_removed_deletes_in_rewrite_data"] == 2


def test_classify_iceberg_exception_distinguishes_conflict_types() -> None:
    val_err = (
        "org.apache.iceberg.exceptions.ValidationException: "
        "Cannot commit, missing data files: [file:/warehouse/a.parquet]"
    )
    cas_err = (
        "org.apache.iceberg.exceptions.CommitFailedException: "
        "Commit failed: Requirement failed: branch main was created concurrently"
    )
    rest_err = (
        "org.apache.iceberg.exceptions.RESTException: "
        "Received a success response code of 200, but failed to parse response body"
    )

    assert classify_iceberg_exception(val_err) == "non_retryable_validation_conflict"
    assert classify_iceberg_exception(cas_err) == "retryable_catalog_cas_conflict"
    assert classify_iceberg_exception(rest_err) == "client_catalog_compatibility_error"
    assert classify_iceberg_exception("java.lang.RuntimeException: boom") == "unknown"


def test_check_delete_files_sql_catches_missing_file_format() -> None:
    bad_sql = "SELECT content, count(*) FROM rest.analytics.orders.delete_files GROUP BY content"
    good_sql = (
        "SELECT content, file_format, count(*) "
        "FROM rest.analytics.orders.delete_files GROUP BY content, file_format"
    )

    assert len(check_delete_files_sql(bad_sql)) == 1
    assert check_delete_files_sql(good_sql) == []


def test_load_lab_results_raises_for_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_lab_results(tmp_path / "missing.json")
