"""Lab B: OCC ValidationException vs CommitFailedException and closed-partition isolation."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

from py4j.protocol import Py4JJavaError
from pyspark.sql import SparkSession, functions as F

CATALOG_URI = "http://iceberg-rest:8181"
JAR_V3 = "/opt/lab/jars/iceberg-spark-runtime-3.5_2.12-1.12.0.jar"
WORKER_SCRIPT = "/opt/lab/scripts/run_lab_b_worker.py"
RESULTS_PATH = Path("/opt/lab/results/lab_b_results.json")
SEED_ROWS = 120_000


def build_spark(app_name: str) -> SparkSession:
    return (
        SparkSession.builder.appName(app_name)
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config("spark.sql.catalog.rest", "org.apache.iceberg.spark.SparkCatalog")
        .config("spark.sql.catalog.rest.type", "rest")
        .config("spark.sql.catalog.rest.uri", CATALOG_URI)
        .config("spark.sql.catalog.rest.warehouse", "file:///warehouse")
        .config("spark.sql.defaultCatalog", "rest")
        .config("spark.sql.shuffle.partitions", "8")
        .getOrCreate()
    )


def seed_occ_table(spark: SparkSession, table: str, format_version: int) -> None:
    spark.sql(f"DROP TABLE IF EXISTS {table}")
    spark.sql(
        f"""
        CREATE TABLE {table} (
            order_id BIGINT,
            customer_id INT,
            status STRING,
            amount DOUBLE,
            order_ts TIMESTAMP
        )
        USING iceberg
        PARTITIONED BY (days(order_ts))
        TBLPROPERTIES (
            'format-version' = '{format_version}',
            'write.delete.mode' = 'merge-on-read',
            'write.update.mode' = 'merge-on-read',
            'write.merge.mode' = 'merge-on-read',
            'commit.retry.num-retries' = '4'
        )
        """
    )

    # Write 4 small files per day across 3 days so compaction rewrites multiple files per group.
    for chunk in range(4):
        start_id = chunk * 30_000 + 1
        end_id = (chunk + 1) * 30_000
        df = (
            spark.range(start_id, end_id + 1)
            .withColumnRenamed("id", "order_id")
            .withColumn("customer_id", (F.col("order_id") % 10_000).cast("int"))
            .withColumn("status", F.lit("PAID"))
            .withColumn("amount", F.round((F.col("order_id") % 300) * 1.5 + 5.0, 2))
            .withColumn(
                "order_ts",
                F.when(F.col("order_id") <= 40_000, F.to_timestamp(F.lit("2026-12-28 10:00:00")))
                .when(F.col("order_id") <= 80_000, F.to_timestamp(F.lit("2026-12-29 10:00:00")))
                .otherwise(F.to_timestamp(F.lit("2026-12-30 10:00:00"))),
            )
            .coalesce(1)
        )
        df.writeTo(table).append()

    # Seed MoR delete files on closed past partitions for B3 maintenance verification.
    spark.sql(
        f"DELETE FROM {table} WHERE order_ts < timestamp '2026-12-29 00:00:00' AND order_id <= 200"
    )
    spark.sql(
        f"DELETE FROM {table} WHERE order_ts >= timestamp '2026-12-29 00:00:00' "
        f"AND order_ts < timestamp '2026-12-30 00:00:00' AND order_id BETWEEN 40001 AND 40200"
    )


def spawn_worker(
    mode: str,
    table: str,
    partition_day: str,
    worker_id: int,
    iterations: int,
    ready_file: Path,
    barrier_file: Path,
    out_file: Path,
) -> subprocess.Popen[str]:
    for path in (ready_file, out_file):
        if path.exists():
            path.unlink()
    cmd = [
        "/opt/spark/bin/spark-submit",
        "--master",
        "local[1]",
        "--driver-memory",
        "1024m",
        "--jars",
        JAR_V3,
        WORKER_SCRIPT,
        "--mode",
        mode,
        "--table",
        table,
        "--partition-day",
        partition_day,
        "--worker-id",
        str(worker_id),
        "--iterations",
        str(iterations),
        "--ready-file",
        str(ready_file),
        "--barrier-file",
        str(barrier_file),
        "--out-file",
        str(out_file),
    ]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def wait_for_files(paths: list[Path], timeout_s: float = 90.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not all(p.exists() for p in paths):
        if time.monotonic() > deadline:
            missing = [str(p) for p in paths if not p.exists()]
            raise TimeoutError(f"Workers did not become ready within {timeout_s}s: {missing}")
        time.sleep(0.1)


def extract_error_excerpt(exc: Exception) -> str:
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    return "\n".join(lines[:10])


def reproduce_validation_exception(
    spark: SparkSession, table: str, short_table: str, tag: str
) -> dict[str, Any]:
    barrier = Path(f"/tmp/barrier_val_{tag}")
    ready = Path(f"/tmp/ready_val_{tag}")
    out = Path(f"/tmp/out_val_{tag}.json")
    if barrier.exists():
        barrier.unlink()

    proc = spawn_worker(
        mode="overlap_delete",
        table=table,
        partition_day="2026-12-30",
        worker_id=1,
        iterations=14,
        ready_file=ready,
        barrier_file=barrier,
        out_file=out,
    )
    wait_for_files([ready])
    barrier.write_text("go", encoding="utf-8")

    captured_error: str | None = None
    attempts = 0
    for attempt in range(1, 5):
        attempts = attempt
        try:
            spark.sql(
                f"""
                CALL rest.system.rewrite_data_files(
                    table => '{short_table}',
                    options => map(
                        'rewrite-all', 'true',
                        'max-concurrent-file-group-rewrites', '1'
                    )
                )
                """
            ).collect()
        except Py4JJavaError as exc:
            captured_error = extract_error_excerpt(exc)
            break

    proc.wait(timeout=120)
    worker_result = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    worker_errors = worker_result.get("errors", [])
    return {
        "table": table,
        "attempts": attempts,
        "validation_exception_reproduced": bool(
            (captured_error and "ValidationException" in captured_error)
            or any("ValidationException" in err for err in worker_errors)
        ),
        "compaction_validation_exception_reproduced": bool(
            captured_error and "ValidationException" in captured_error
        ),
        "error_excerpt": captured_error,
        "worker_summary": worker_result,
    }


def reproduce_cas_commit_conflict(spark: SparkSession) -> dict[str, Any]:
    table = "rest.analytics.cas_test"
    spark.sql(f"DROP TABLE IF EXISTS {table}")
    spark.sql(
        f"""
        CREATE TABLE {table} (
            order_id BIGINT,
            customer_id INT,
            status STRING,
            amount DOUBLE,
            order_ts TIMESTAMP
        )
        USING iceberg
        PARTITIONED BY (days(order_ts))
        TBLPROPERTIES (
            'format-version' = '3',
            'commit.retry.num-retries' = '0'
        )
        """
    )

    def run_three_workers(tag: str) -> dict[str, Any]:
        barrier = Path(f"/tmp/barrier_cas_{tag}")
        if barrier.exists():
            barrier.unlink()
        days = ["2026-12-25", "2026-12-26", "2026-12-27"]
        procs: list[subprocess.Popen[str]] = []
        readies: list[Path] = []
        outs: list[Path] = []
        for idx, day in enumerate(days, start=1):
            r_path = Path(f"/tmp/ready_cas_{tag}_{idx}")
            o_path = Path(f"/tmp/out_cas_{tag}_{idx}.json")
            readies.append(r_path)
            outs.append(o_path)
            procs.append(
                spawn_worker(
                    mode="cas_append",
                    table=table,
                    partition_day=day,
                    worker_id=idx,
                    iterations=6,
                    ready_file=r_path,
                    barrier_file=barrier,
                    out_file=o_path,
                )
            )
        wait_for_files(readies)
        barrier.write_text("go", encoding="utf-8")
        for proc in procs:
            proc.wait(timeout=120)
        worker_results = [json.loads(p.read_text(encoding="utf-8")) for p in outs if p.exists()]
        all_errors = [err for wr in worker_results for err in wr.get("errors", [])]
        total_ok = sum(int(wr.get("succeeded", 0)) for wr in worker_results)
        total_fail = sum(int(wr.get("failed", 0)) for wr in worker_results)
        return {
            "total_commits_attempted": total_ok + total_fail,
            "succeeded": total_ok,
            "failed": total_fail,
            "commit_failed_exception_seen": any(
                "CommitFailedException" in e for e in all_errors
            ),
            "sample_error": all_errors[0] if all_errors else None,
        }

    no_retry_res = run_three_workers("retries0")
    spark.sql(
        f"""
        ALTER TABLE {table} SET TBLPROPERTIES (
            'commit.retry.num-retries' = '10',
            'commit.retry.min-wait-ms' = '50'
        )
        """
    )
    with_retry_res = run_three_workers("retries10")
    return {
        "table": table,
        "retries_0": no_retry_res,
        "retries_10": with_retry_res,
    }


def verify_closed_partition_isolation(
    spark: SparkSession, table: str, short_table: str, format_version: int
) -> dict[str, Any]:
    tag = f"iso_v{format_version}"
    barrier = Path(f"/tmp/barrier_{tag}")
    ready = Path(f"/tmp/ready_{tag}")
    out = Path(f"/tmp/out_{tag}.json")
    if barrier.exists():
        barrier.unlink()

    proc = spawn_worker(
        mode="active_writes",
        table=table,
        partition_day="2026-12-30",
        worker_id=1,
        iterations=8,
        ready_file=ready,
        barrier_file=barrier,
        out_file=out,
    )
    wait_for_files([ready])
    barrier.write_text("go", encoding="utf-8")

    rewrite_data_row = spark.sql(
        f"""
        CALL rest.system.rewrite_data_files(
            table => '{short_table}',
            where => "order_ts < timestamp '2026-12-30 00:00:00'",
            options => map(
                'rewrite-all', 'true',
                'partial-progress.enabled', 'true'
            )
        )
        """
    ).collect()[0].asDict()

    rewrite_pos_deletes_row: dict[str, Any] | None = None
    if format_version == 2:
        rewrite_pos_deletes_row = spark.sql(
            f"""
            CALL rest.system.rewrite_position_delete_files(
                table => '{short_table}',
                where => "order_ts < timestamp '2026-12-30 00:00:00'",
                options => map('rewrite-all', 'true')
            )
            """
        ).collect()[0].asDict()

    rewrite_manifests_row = spark.sql(
        f"CALL rest.system.rewrite_manifests('{short_table}')"
    ).collect()[0].asDict()

    proc.wait(timeout=120)
    worker_result = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    return {
        "table": table,
        "format_version": format_version,
        "closed_partition_filter": "order_ts < timestamp '2026-12-30 00:00:00'",
        "compaction_succeeded": True,
        "rewrite_data_files": rewrite_data_row,
        "rewrite_position_delete_files": rewrite_pos_deletes_row,
        "rewrite_manifests": rewrite_manifests_row,
        "concurrent_active_writer": worker_result,
    }


def main() -> None:
    spark = build_spark("iceberg-lab-b-occ")
    spark.sparkContext.setLogLevel("WARN")
    spark.sql("CREATE NAMESPACE IF NOT EXISTS rest.analytics")

    v2_table = "rest.analytics.occ_v2"
    v3_table = "rest.analytics.occ_v3"
    seed_occ_table(spark, v2_table, format_version=2)
    seed_occ_table(spark, v3_table, format_version=3)

    val_v2 = reproduce_validation_exception(spark, v2_table, "analytics.occ_v2", "v2")
    val_v3 = reproduce_validation_exception(spark, v3_table, "analytics.occ_v3", "v3")
    cas_res = reproduce_cas_commit_conflict(spark)

    # Re-seed clean tables for B3 so closed-partition maintenance starts from known state.
    seed_occ_table(spark, v2_table, format_version=2)
    seed_occ_table(spark, v3_table, format_version=3)
    iso_v2 = verify_closed_partition_isolation(spark, v2_table, "analytics.occ_v2", 2)
    iso_v3 = verify_closed_partition_isolation(spark, v3_table, "analytics.occ_v3", 3)

    payload = {
        "validation_exception_overlap": {
            "v2": val_v2,
            "v3": val_v3,
        },
        "commit_failed_exception_cas": cas_res,
        "closed_partition_isolation": {
            "v2": iso_v2,
            "v3": iso_v3,
            "precondition": "No late updates or deletes target closed partitions during compaction.",
        },
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    spark.stop()


if __name__ == "__main__":
    main()
