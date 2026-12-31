"""Lab A: Iceberg v2 MoR vs v3 Deletion Vectors benchmark and one-way upgrade."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

from pyspark.sql import SparkSession, functions as F

CATALOG_URI = "http://iceberg-rest:8181"
RESULTS_PATH = Path("/opt/lab/results/lab_a_results.json")
SEED_ROWS = 300_000
BATCH_COUNT = 40
UPDATES_PER_BATCH = 250
DELETES_PER_BATCH = 50
READ_ROUNDS = 7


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


def summarize_ms(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    p95_idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return {
        "count": len(ordered),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(ordered[p95_idx], 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
        "total_ms": round(sum(ordered), 2),
    }


def create_and_seed_table(spark: SparkSession, table: str, format_version: int) -> None:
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

    seed_df = (
        spark.range(1, SEED_ROWS + 1)
        .withColumnRenamed("id", "order_id")
        .withColumn("customer_id", (F.col("order_id") % 50_000).cast("int"))
        .withColumn(
            "status",
            F.when((F.col("order_id") % 3) == 0, F.lit("PAID"))
            .when((F.col("order_id") % 3) == 1, F.lit("PENDING"))
            .otherwise(F.lit("SHIPPED")),
        )
        .withColumn("amount", F.round((F.col("order_id") % 500) * 1.25 + 10.0, 2))
        .withColumn(
            "order_ts",
            F.when(F.col("order_id") <= 100_000, F.to_timestamp(F.lit("2026-12-28 10:00:00")))
            .when(F.col("order_id") <= 200_000, F.to_timestamp(F.lit("2026-12-29 10:00:00")))
            .otherwise(F.to_timestamp(F.lit("2026-12-30 10:00:00"))),
        )
        .repartition(6, F.to_date("order_ts"))
    )
    seed_df.writeTo(table).append()


def run_merge_batches(spark: SparkSession, table: str) -> list[float]:
    latencies_ms: list[float] = []
    hot_start = 200_001
    for batch_idx in range(BATCH_COUNT):
        upd_start = hot_start + (batch_idx * 100) % 80_000
        upd_end = upd_start + UPDATES_PER_BATCH - 1
        del_start = hot_start + 85_000 + (batch_idx * DELETES_PER_BATCH)
        del_end = del_start + DELETES_PER_BATCH - 1

        staging_df = (
            spark.range(upd_start, upd_end + 1)
            .withColumnRenamed("id", "order_id")
            .withColumn("op", F.lit("U"))
            .withColumn("new_status", F.lit(f"UPDATED_B{batch_idx % 5}"))
            .withColumn("new_amount", F.round(F.lit(99.5 + batch_idx), 2))
            .unionByName(
                spark.range(del_start, del_end + 1)
                .withColumnRenamed("id", "order_id")
                .withColumn("op", F.lit("D"))
                .withColumn("new_status", F.lit("CANCELLED"))
                .withColumn("new_amount", F.lit(0.0))
            )
        )
        staging_df.createOrReplaceTempView("batch_changes")

        t0 = time.perf_counter()
        spark.sql(
            f"""
            MERGE INTO {table} t
            USING batch_changes s
            ON t.order_id = s.order_id
               AND t.order_ts >= timestamp '2026-12-30 00:00:00'
            WHEN MATCHED AND s.op = 'D' THEN DELETE
            WHEN MATCHED AND s.op = 'U' THEN UPDATE SET
                t.status = s.new_status,
                t.amount = s.new_amount
            """
        )
        latencies_ms.append(round((time.perf_counter() - t0) * 1000.0, 2))
    return latencies_ms


def inspect_metadata(spark: SparkSession, table: str) -> dict[str, Any]:
    delete_summary_rows = spark.sql(
        f"""
        SELECT
            content,
            file_format,
            count(*) AS entries,
            count(DISTINCT file_path) AS physical_files,
            sum(record_count) AS deleted_rows
        FROM {table}.delete_files
        GROUP BY content, file_format
        ORDER BY content, file_format
        """
    ).collect()

    sample_deletes = spark.sql(
        f"""
        SELECT
            file_path,
            content,
            file_format,
            record_count,
            content_offset,
            content_size_in_bytes,
            referenced_data_file
        FROM {table}.delete_files
        ORDER BY file_path, content_offset
        LIMIT 5
        """
    ).collect()

    data_files_row = spark.sql(
        f"""
        SELECT
            count(*) AS data_files,
            sum(record_count) AS total_data_records,
            sum(file_size_in_bytes) AS total_data_bytes
        FROM {table}.data_files
        """
    ).collect()[0]

    return {
        "delete_summary": [row.asDict() for row in delete_summary_rows],
        "delete_samples": [row.asDict() for row in sample_deletes],
        "data_files": data_files_row.asDict(),
    }


def benchmark_reads(
    spark: SparkSession, v2_table: str, v3_table: str
) -> dict[str, Any]:
    full_sql = (
        "SELECT status, count(*) AS cnt, round(sum(amount), 2) AS total_amt "
        "FROM {table} GROUP BY status ORDER BY status"
    )
    hot_sql = (
        "SELECT count(*) AS cnt, round(sum(amount), 2) AS total_amt "
        "FROM {table} WHERE order_ts >= timestamp '2026-12-30 00:00:00'"
    )

    # Warm up Spark JVM and Parquet/Puffin readers once per table before timing.
    v2_full_ref = [r.asDict() for r in spark.sql(full_sql.format(table=v2_table)).collect()]
    v3_full_ref = [r.asDict() for r in spark.sql(full_sql.format(table=v3_table)).collect()]
    v2_hot_ref = spark.sql(hot_sql.format(table=v2_table)).collect()[0].asDict()
    v3_hot_ref = spark.sql(hot_sql.format(table=v3_table)).collect()[0].asDict()

    if v2_full_ref != v3_full_ref or v2_hot_ref != v3_hot_ref:
        raise RuntimeError(
            f"Read parity mismatch: v2_hot={v2_hot_ref}, v3_hot={v3_hot_ref}"
        )

    v2_full_ms: list[float] = []
    v3_full_ms: list[float] = []
    v2_hot_ms: list[float] = []
    v3_hot_ms: list[float] = []

    for round_idx in range(READ_ROUNDS):
        order = [("v2", v2_table), ("v3", v3_table)]
        if round_idx % 2 == 1:
            order.reverse()
        for label, tbl in order:
            t0 = time.perf_counter()
            spark.sql(full_sql.format(table=tbl)).collect()
            dt_full = round((time.perf_counter() - t0) * 1000.0, 2)

            t1 = time.perf_counter()
            spark.sql(hot_sql.format(table=tbl)).collect()
            dt_hot = round((time.perf_counter() - t1) * 1000.0, 2)

            if label == "v2":
                v2_full_ms.append(dt_full)
                v2_hot_ms.append(dt_hot)
            else:
                v3_full_ms.append(dt_full)
                v3_hot_ms.append(dt_hot)

    return {
        "rounds": READ_ROUNDS,
        "parity_verified": True,
        "hot_partition_result": v3_hot_ref,
        "full_scan_v2": {
            "samples_ms": v2_full_ms,
            "summary": summarize_ms(v2_full_ms),
        },
        "full_scan_v3": {
            "samples_ms": v3_full_ms,
            "summary": summarize_ms(v3_full_ms),
        },
        "hot_partition_v2": {
            "samples_ms": v2_hot_ms,
            "summary": summarize_ms(v2_hot_ms),
        },
        "hot_partition_v3": {
            "samples_ms": v3_hot_ms,
            "summary": summarize_ms(v3_hot_ms),
        },
    }


def main() -> None:
    spark = build_spark("iceberg-lab-a-v2-vs-v3")
    spark.sparkContext.setLogLevel("WARN")
    spark.sql("CREATE NAMESPACE IF NOT EXISTS rest.analytics")

    v2_table = "rest.analytics.orders_v2"
    v3_table = "rest.analytics.orders_v3"

    create_and_seed_table(spark, v2_table, format_version=2)
    create_and_seed_table(spark, v3_table, format_version=3)

    v2_writes = run_merge_batches(spark, v2_table)
    v3_writes = run_merge_batches(spark, v3_table)

    v2_meta = inspect_metadata(spark, v2_table)
    v3_meta = inspect_metadata(spark, v3_table)
    read_bench = benchmark_reads(spark, v2_table, v3_table)

    spark.sql(f"ALTER TABLE {v2_table} SET TBLPROPERTIES ('format-version' = '3')")
    v2_props = {
        row["key"]: row["value"]
        for row in spark.sql(f"SHOW TBLPROPERTIES {v2_table}").collect()
    }

    payload = {
        "config": {
            "seed_rows": SEED_ROWS,
            "batch_count": BATCH_COUNT,
            "updates_per_batch": UPDATES_PER_BATCH,
            "deletes_per_batch": DELETES_PER_BATCH,
            "spark_version": spark.version,
            "iceberg_runtime": "1.12.0",
        },
        "writes": {
            "orders_v2": {
                "samples_ms": v2_writes,
                "summary": summarize_ms(v2_writes),
                "first_10_median_ms": round(statistics.median(v2_writes[:10]), 2),
                "last_10_median_ms": round(statistics.median(v2_writes[-10:]), 2),
            },
            "orders_v3": {
                "samples_ms": v3_writes,
                "summary": summarize_ms(v3_writes),
                "first_10_median_ms": round(statistics.median(v3_writes[:10]), 2),
                "last_10_median_ms": round(statistics.median(v3_writes[-10:]), 2),
            },
        },
        "metadata": {
            "orders_v2": v2_meta,
            "orders_v3": v3_meta,
        },
        "reads": read_bench,
        "one_way_upgrade": {
            "table": v2_table,
            "format_version_after_alter": v2_props.get("format-version"),
        },
    }

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    spark.stop()


if __name__ == "__main__":
    main()
