# Agent Guide: `apache-flink-production`

Reproducible Apache Flink 1.20 LTS Break-and-Fix job (`FlinkOpsPlaybookJob`), REST API benchmark runner, and GKE `FlinkDeployment` + HA RBAC manifests for the two-part Apache Flink Production Playbook series.

## Environment and Layout

- Offline test & benchmark harness: `Python 3.12+` managed by `uv` (`pyproject.toml`, `uv.lock`).
- Flink DataStream job: `Java 11+` (`pom.xml` or `scripts/build_jar.sh`), `src/main/java/com/hajekim/flinkops/FlinkOpsPlaybookJob.java`.
- Kubernetes & image assets: `k8s/flink-gke-production.yaml`, `k8s/flink-ha-rbac.yaml`, `Dockerfile`.
- Tests: `tests/test_flink_lab.py`.

## Safe Offline Commands (`$0`, Run Immediately)

```bash
uv run pytest -v
uv run python scripts/run_benchmarks.py --dry-run
```

If an extracted Apache Flink 1.20.x directory is available locally (`$FLINK_HOME`), building the job JAR is also `$0` local-only:

```bash
export FLINK_HOME="/path/to/flink-1.20.4"
bash scripts/build_jar.sh
# or with Maven: mvn -q clean package
```

## Local Cluster Execution (`$0`, Local Only)

Runs Lab A (`idle`), Lab B (`backpressure`), and Lab C (`state-ttl`) against a local standalone Flink 1.20.x cluster (`file://` checkpoints, no cloud API calls):

```bash
export FLINK_HOME="/path/to/flink-1.20.4"
uv run python scripts/run_benchmarks.py --scenarios idle,backpressure,state-ttl
```

## Cloud-Calling Commands (Confirmation Required)

Ask the user for explicit confirmation (target `GOOGLE_CLOUD_PROJECT`, GCS bucket, and GKE cluster) before running either command:

1. **Live GCS Checkpointing verification (Lab D)** (writes checkpoint objects to GCS; requires `flink-gs-fs-hadoop` in `$FLINK_HOME/plugins/gs-fs-hadoop/` and ADC):
   ```bash
   export GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"
   uv run python scripts/run_benchmarks.py \
     --scenarios idle \
     --gcs-checkpoint-dir "gs://[YOUR_BUCKET]/flink-ops-lab/checkpoints"
   ```
2. **GKE FlinkDeployment apply**: Replace `YOUR_PROJECT` and `YOUR_BUCKET` placeholders in `k8s/flink-gke-production.yaml` and `k8s/flink-ha-rbac.yaml` before applying to a non-production cluster.
