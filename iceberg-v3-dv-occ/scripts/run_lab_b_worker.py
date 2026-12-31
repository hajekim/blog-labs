"""Concurrent Spark writer worker for Lab B OCC conflict reproduction."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

CATALOG_URI = "http://iceberg-rest:8181"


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
        .config("spark.sql.shuffle.partitions", "4")
        .getOrCreate()
    )


def wait_for_barrier(barrier_path: Path, timeout_s: float = 90.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not barrier_path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"Barrier file not created within {timeout_s}s: {barrier_path}")
        time.sleep(0.05)


def extract_error_excerpt(exc: Exception) -> str:
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    return "\n".join(lines[:8])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=["overlap_delete", "cas_append", "active_writes"])
    parser.add_argument("--table", required=True)
    parser.add_argument("--partition-day", default="2026-12-30")
    parser.add_argument("--worker-id", type=int, default=1)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--ready-file", required=True)
    parser.add_argument("--barrier-file", required=True)
    parser.add_argument("--out-file", required=True)
    args = parser.parse_args()

    spark = build_spark(f"iceberg-lab-b-worker-{args.mode}-{args.worker_id}")
    spark.sparkContext.setLogLevel("WARN")
    spark.sql("SELECT 1").collect()

    Path(args.ready_file).write_text("ready", encoding="utf-8")
    wait_for_barrier(Path(args.barrier_file))

    succeeded = 0
    errors: list[str] = []

    for step in range(args.iterations):
        try:
            if args.mode == "overlap_delete":
                low_id = 80_001 + step * 50
                high_id = low_id + 20
                spark.sql(
                    f"""
                    DELETE FROM {args.table}
                    WHERE order_ts >= timestamp '{args.partition_day} 00:00:00'
                      AND order_id BETWEEN {low_id} AND {high_id}
                    """
                )
            elif args.mode == "cas_append":
                base_id = args.worker_id * 100_000 + step * 100
                df = (
                    spark.range(base_id, base_id + 50)
                    .withColumnRenamed("id", "order_id")
                    .withColumn("customer_id", (F.col("order_id") % 1000).cast("int"))
                    .withColumn("status", F.lit("PAID"))
                    .withColumn("amount", F.lit(42.0))
                    .withColumn(
                        "order_ts",
                        F.to_timestamp(F.lit(f"{args.partition_day} 12:00:00")),
                    )
                )
                df.writeTo(args.table).append()
            elif args.mode == "active_writes":
                low_id = 90_001 + step * 100
                high_id = low_id + 40
                staging = (
                    spark.range(low_id, high_id + 1)
                    .withColumnRenamed("id", "order_id")
                    .withColumn("new_status", F.lit(f"ACTIVE_S{step}"))
                )
                staging.createOrReplaceTempView("active_updates")
                spark.sql(
                    f"""
                    MERGE INTO {args.table} t
                    USING active_updates s
                    ON t.order_id = s.order_id
                       AND t.order_ts >= timestamp '{args.partition_day} 00:00:00'
                    WHEN MATCHED THEN UPDATE SET t.status = s.new_status
                    """
                )
            succeeded += 1
        except Exception as exc:  # noqa: BLE001 -- capturing JVM Py4JJavaError boundary
            errors.append(extract_error_excerpt(exc))

    result = {
        "mode": args.mode,
        "table": args.table,
        "worker_id": args.worker_id,
        "iterations": args.iterations,
        "succeeded": succeeded,
        "failed": len(errors),
        "errors": errors,
    }
    Path(args.out_file).write_text(json.dumps(result, indent=2), encoding="utf-8")
    spark.stop()


if __name__ == "__main__":
    main()
