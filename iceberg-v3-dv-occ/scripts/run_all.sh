#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

DOCKER_BIN="${DOCKER_BIN:-docker}"
mkdir -p jars results

JAR_V3="jars/iceberg-spark-runtime-3.5_2.12-1.12.0.jar"
JAR_V2="jars/iceberg-spark-runtime-3.5_2.12-1.6.1.jar"

if [[ ! -f "$JAR_V3" ]]; then
  curl -fSL -o "$JAR_V3" \
    "https://repo1.maven.org/maven2/org/apache/iceberg/iceberg-spark-runtime-3.5_2.12/1.12.0/iceberg-spark-runtime-3.5_2.12-1.12.0.jar"
fi

if [[ ! -f "$JAR_V2" ]]; then
  curl -fSL -o "$JAR_V2" \
    "https://repo1.maven.org/maven2/org/apache/iceberg/iceberg-spark-runtime-3.5_2.12/1.6.1/iceberg-spark-runtime-3.5_2.12-1.6.1.jar"
fi

cleanup() {
  "$DOCKER_BIN" compose down -v >/dev/null 2>&1 || true
}
trap cleanup EXIT

"$DOCKER_BIN" compose up -d

for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8181/v1/config >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
curl -fsS http://127.0.0.1:8181/v1/config >/dev/null

"$DOCKER_BIN" compose exec -T spark-runner /opt/spark/bin/spark-submit \
  --master "local[2]" \
  --driver-memory 2048m \
  --jars /opt/lab/jars/iceberg-spark-runtime-3.5_2.12-1.12.0.jar \
  /opt/lab/scripts/run_lab_a.py

"$DOCKER_BIN" compose exec -T spark-runner /opt/spark/bin/spark-submit \
  --master "local[2]" \
  --driver-memory 1024m \
  --jars /opt/lab/jars/iceberg-spark-runtime-3.5_2.12-1.6.1.jar \
  /opt/lab/scripts/run_lab_legacy_reader.py

"$DOCKER_BIN" compose exec -T spark-runner /opt/spark/bin/spark-submit \
  --master "local[2]" \
  --driver-memory 2048m \
  --jars /opt/lab/jars/iceberg-spark-runtime-3.5_2.12-1.12.0.jar \
  /opt/lab/scripts/run_lab_b.py

python3 -c '
import json
from pathlib import Path

root = Path("results")
merged = {
    "lab_a": json.loads((root / "lab_a_results.json").read_text(encoding="utf-8")),
    "lab_legacy_reader": json.loads((root / "lab_legacy_results.json").read_text(encoding="utf-8")),
    "lab_b": json.loads((root / "lab_b_results.json").read_text(encoding="utf-8")),
}
(root / "lab_results.json").write_text(json.dumps(merged, indent=2), encoding="utf-8")
'
