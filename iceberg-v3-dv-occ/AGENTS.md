# AGENTS.md — `iceberg-v3-dv-occ`

## Purpose
Local Docker lab (`apache/iceberg-rest-fixture:1.10.1` + `apache/spark:3.5.4-scala2.12-java17-python3-ubuntu`) verifying Iceberg v2 MoR vs v3 Puffin Deletion Vectors, legacy `1.6.1` reader failure, and OCC conflict separation (`ValidationException` vs `CommitFailedException`).

## Cost & Execution Modes
- **Offline `$0` verification (default)**: Run `uv run pytest -v`. Reads committed `results/lab_results.json` and runs pure-Python validators with zero Docker or cloud dependencies.
- **Local container run (`$0`)**: Run `./scripts/run_all.sh`. Requires Docker + Compose (`>= 4 CPU / 8 GB RAM`) and internet access once to pull images and download the two Iceberg Spark runtime JARs into gitignored `jars/`.
- **Cloud resources**: None. No GCP/AWS credentials or paid services are used.

## Safety & Hygiene Gates
- Always use `apache/spark:3.5.4-scala2.12-java17-python3-ubuntu` (Java 17); `apache/spark:3.5.4` bundles Java 11 and fails with `UnsupportedClassVersionError` (class file version 61.0) on Iceberg `1.12.0`.
- `scripts/run_all.sh` tears down containers and volumes (`docker compose down -v`) via `trap cleanup EXIT`. Do not leave orphan containers running.
- Never commit `jars/`, `.venv/`, or intermediate `results/lab_*_results.json` files; keep only `results/lab_results.json`.

## Troubleshooting
- **Colima `docker-credential-desktop` error during pull**: Pull images once with an empty `DOCKER_CONFIG` and `DOCKER_HOST="unix://$HOME/.colima/default/docker.sock"`, then run `./scripts/run_all.sh` normally.
- **Permission denied on `/warehouse`**: Both services run with `user: "0:0"` in `docker-compose.yml` so the shared local volume is writable across macOS/Linux hosts.
- **Slow or OOM Lab B**: Lab B spawns up to 3 concurrent local Spark JVMs (`1024m` driver memory each). Ensure Docker VM has at least `6-8 GB` RAM allocated.
