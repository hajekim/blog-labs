#!/usr/bin/env bash
set -euo pipefail

LAB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FLINK_HOME="${FLINK_HOME:-}"

if [[ -z "${FLINK_HOME}" ]]; then
  for candidate in "${LAB_DIR}"/.flink/flink-1.20.*; do
    if [[ -d "${candidate}/lib" ]]; then
      FLINK_HOME="${candidate}"
      break
    fi
  done
fi

if [[ -z "${FLINK_HOME}" || ! -d "${FLINK_HOME}/lib" ]]; then
  echo "ERROR: Set FLINK_HOME to an extracted Apache Flink 1.20.x directory (e.g. export FLINK_HOME=/path/to/flink-1.20.4)." >&2
  exit 1
fi

CLASSES_DIR="${LAB_DIR}/target/classes"
OUT_JAR="${LAB_DIR}/target/flink-ops-playbook.jar"

rm -rf "${CLASSES_DIR}"
mkdir -p "${CLASSES_DIR}"

CLASSPATH=""
for jar in "${FLINK_HOME}"/lib/*.jar; do
  CLASSPATH="${CLASSPATH:+${CLASSPATH}:}${jar}"
done

javac -cp "${CLASSPATH}" -d "${CLASSES_DIR}" \
  "${LAB_DIR}/src/main/java/com/hajekim/flinkops/FlinkOpsPlaybookJob.java"

jar cfe "${OUT_JAR}" com.hajekim.flinkops.FlinkOpsPlaybookJob -C "${CLASSES_DIR}" .
echo "Built ${OUT_JAR}"
