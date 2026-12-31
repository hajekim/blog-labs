# Apache Iceberg v2 MoR vs v3 Deletion Vectors & OCC Conflict Lab

Reproducible local Docker lab (`apache/iceberg-rest-fixture:1.10.1` + `apache/spark:3.5.4-scala2.12-java17-python3-ubuntu`) comparing Apache Iceberg Format Version 2 Merge-on-Read (MoR) positional deletes against Format Version 3 Puffin Deletion Vectors, legacy reader compatibility (`1.6.1`), and OCC conflict separation (`ValidationException` vs `CommitFailedException`).

- Blog post: [Iceberg v3 Deletion Vectors와 OCC 커밋 충돌: 읽기 개선, 쓰기 RMW, 동시성 한계 분리 테스트](https://haje.dev/data/2027/01/02/iceberg-v3-deletion-vectors-vs-occ-conflicts/)

## Architecture

```mermaid
flowchart LR
    subgraph Spark["Spark 3.5.4 (Java 17)"]
        V3["Iceberg 1.12.0<br/>Lab A & Lab B"]
        Legacy["Iceberg 1.6.1<br/>Legacy Reader Probe"]
        Worker["Concurrent Writer JVM<br/>Lab B OCC Worker"]
    end

    REST["apache/iceberg-rest-fixture:1.10.1<br/>REST Catalog (:8181)"]
    Vol[("Shared Volume<br/>/warehouse<br/>Parquet + Puffin DVs")]

    V3 --> REST
    Legacy --> REST
    Worker --> REST
    REST --> Vol
    V3 --> Vol
    Worker --> Vol
```

## Quick Start

### 1. Offline `$0` Verification (No Docker Required)

Validates the captured `results/lab_results.json`, exception classifier, and `delete_files` metadata SQL checker:

```bash
git clone https://github.com/hajekim/blog-labs.git
cd blog-labs/iceberg-v3-dv-occ
uv run pytest -v
```

### 2. Run Full Docker Container Lab (Local `$0`)

Requirements: Docker with Compose (`4 CPU / 8 GB RAM` recommended, `linux/arm64` or `linux/amd64`).

```bash
./scripts/run_all.sh
```

`scripts/run_all.sh` downloads `iceberg-spark-runtime-3.5_2.12-1.12.0.jar` and `1.6.1.jar` into `jars/`, starts the REST catalog and Spark runner, executes Lab A, the legacy `1.6.1` reader probe, and Lab B, writes `results/lab_results.json`, and runs `docker compose down -v` on exit.

## Captured Results Summary (`results/lab_results.json`)

| Check | Format v2 (`PARQUET`) | Format v3 (`PUFFIN` DV) |
| :--- | :--- | :--- |
| **`delete_files` metadata (`content=1`)** | 40 entries / 40 files (`PARQUET`) | 40 entries / 39 files (`PUFFIN`, `offset`/`size`/`referenced_data_file`) |
| **Full scan read median (7 rounds)** | `491.83 ms` (`472.68-545.38 ms`) | `221.50 ms` (`204.82-256.92 ms`, -55.0%) |
| **Hot partition read median (7 rounds)** | `421.51 ms` (`395.18-698.11 ms`) | `166.11 ms` (`157.83-189.99 ms`, -60.6%) |
| **Legacy `1.6.1` reader after v3 upgrade** | N/A | Fails with `RESTException` (`LoadTableResponse` parse failure) |
| **Overlapping compaction + `DELETE`** | `ValidationException` (3/14 failed) | `ValidationException` (2/14 failed) |
| **Non-overlapping CAS (`retries=0` -> `10`)** | N/A | `7/18` `CommitFailedException` -> `0/18` failures |
| **Closed-partition isolation** | 100% compaction + 8/8 active writes | 100% compaction (`removed_delete_files=2`) + 8/8 active writes |
