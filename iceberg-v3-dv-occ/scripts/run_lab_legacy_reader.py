"""Reproduce legacy Iceberg 1.6.1 reader failure on v3 tables."""

from __future__ import annotations

import json
from pathlib import Path

from pyspark.sql import SparkSession

CATALOG_URI = "http://iceberg-rest:8181"
RESULTS_PATH = Path("/opt/lab/results/lab_legacy_results.json")


def build_spark() -> SparkSession:
    return (
        SparkSession.builder.appName("iceberg-lab-legacy-reader-1.6.1")
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config("spark.sql.catalog.rest", "org.apache.iceberg.spark.SparkCatalog")
        .config("spark.sql.catalog.rest.type", "rest")
        .config("spark.sql.catalog.rest.uri", CATALOG_URI)
        .config("spark.sql.catalog.rest.warehouse", "file:///warehouse")
        .config("spark.sql.defaultCatalog", "rest")
        .getOrCreate()
    )


def probe_table(spark: SparkSession, table: str) -> dict[str, object]:
    try:
        count_val = spark.sql(f"SELECT count(*) AS cnt FROM {table}").collect()[0]["cnt"]
        return {"table": table, "succeeded": True, "row_count": int(count_val)}
    except Exception as exc:  # noqa: BLE001 -- capturing JVM Py4JJavaError boundary
        raw_message = str(exc)
        first_lines = [line.strip() for line in raw_message.splitlines() if line.strip()][:8]
        return {
            "table": table,
            "succeeded": False,
            "exception_type": type(exc).__name__,
            "error_excerpt": "\n".join(first_lines),
        }


def main() -> None:
    spark = build_spark()
    spark.sparkContext.setLogLevel("WARN")
    results = {
        "spark_version": spark.version,
        "iceberg_runtime": "1.6.1",
        "probes": [
            probe_table(spark, "rest.analytics.orders_v2"),
            probe_table(spark, "rest.analytics.orders_v3"),
        ],
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    spark.stop()


if __name__ == "__main__":
    main()
