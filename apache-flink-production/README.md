# apache-flink-production

Reproducible Java DataStream Break-and-Fix job (`FlinkOpsPlaybookJob`), REST API metric runner, and GKE `FlinkDeployment` manifests for the two-part Apache Flink Production Playbook series on [haje.dev](https://haje.dev/series/apache-flink/):

- **Part 1**: [[Apache Flink 실전 1/2] 3대 장애 Break-and-Fix, 메모리 모델, Flink SQL 튜닝](https://haje.dev/data/2026/12/27/flink-production-3-failure-modes-break-and-fix/)
- **Part 2**: [[Apache Flink 실전 2/2] E2E 2PC, Savepoint, 3 AM 런북과 GKE, ForSt](https://haje.dev/data/2026/12/28/flink-production-2-e2e-savepoint-oncall-gke-forst/)
- **For Coding Agents**: See [`AGENTS.md`](./AGENTS.md) for `$0` offline checks vs optional GCS/GKE boundaries.

## Lab Components

```mermaid
flowchart LR
    A["Offline Checks ($0)"] --> A1["uv run pytest -v (Manifest + CLI unit tests)"]
    A --> A2["run_benchmarks.py --dry-run"]
    B["Local Flink 1.20 Cluster ($0)"] --> B1["Lab A: idle (--fix=false vs true, Late DLQ 150)"]
    B --> B2["Lab B: backpressure (Aligned vs Unaligned + Debloat)"]
    B --> B3["Lab C: state-ttl (No TTL vs RocksDB CompactFilter)"]
    C["Google Cloud (Opt-in)"] --> C1["--gcs-checkpoint-dir gs://... (GCS Checkpointing)"]
    C --> C2["k8s/flink-gke-production.yaml + flink-ha-rbac.yaml"]
```

## 1. Offline Unit Tests ($0)

```bash
git clone https://github.com/hajekim/blog-labs.git
cd blog-labs/apache-flink-production
uv run pytest -v
uv run python scripts/run_benchmarks.py --dry-run
```

## 2. Build `flink-ops-playbook.jar`

Requires JDK 11+ (Java 17 recommended for production) and Apache Flink 1.20.x (1.20.4 LTS recommended).

```bash
# Option A: Maven
mvn clean package

# Option B: Zero-Maven fallback using javac + jar against $FLINK_HOME/lib
export FLINK_HOME="/path/to/flink-1.20.4"
bash scripts/build_jar.sh
```

## 3. Reproduce Part 1 Labs (Lab A / B / C) on Local Flink

```bash
export FLINK_HOME="/path/to/flink-1.20.4"

# Run all three Break-and-Fix pairs (fix=false vs fix=true) and save REST API metrics
uv run python scripts/run_benchmarks.py --scenarios idle,backpressure,state-ttl
```

You can also submit a single scenario directly to an already-running Flink cluster:

```bash
"$FLINK_HOME/bin/flink" run -d -c com.hajekim.flinkops.FlinkOpsPlaybookJob \
  target/flink-ops-playbook.jar \
  --scenario=state-ttl --fix=true --parallelism=4
```

## 4. Optional Part 2: GCS Checkpointing & GKE Manifests

Enable `flink-gs-fs-hadoop` in `$FLINK_HOME/plugins/gs-fs-hadoop/` and pass `--gcs-checkpoint-dir` explicitly:

```bash
export GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"
uv run python scripts/run_benchmarks.py \
  --scenarios idle \
  --gcs-checkpoint-dir "gs://[YOUR_BUCKET]/flink-ops-lab/checkpoints"
```

GKE production deployment assets:
- [`k8s/flink-ha-rbac.yaml`](./k8s/flink-ha-rbac.yaml): Workload Identity `ServiceAccount` + Kubernetes HA ConfigMap CRUD `Role`/`RoleBinding`.
- [`k8s/flink-gke-production.yaml`](./k8s/flink-gke-production.yaml): Flink 1.20.4 `FlinkDeployment` with Local NVMe SSD `emptyDir.sizeLimit`, RocksDB guardrails, and Autoscaler bounds.
- [`Dockerfile`](./Dockerfile): `flink:1.20.4-java17` image enabling `flink-gs-fs-hadoop` and bundling `flink-ops-playbook.jar`.
