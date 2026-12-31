#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
if PYTHONPATH=/app pytest -v /tests/test_canonical.py > /logs/verifier/pytest_output.txt 2>&1; then
  cat /logs/verifier/pytest_output.txt
  echo "1" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 1, "null_discount_safe": 1, "idempotent": 1}
EOF
else
  cat /logs/verifier/pytest_output.txt
  echo "0" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 0, "null_discount_safe": 0, "idempotent": 0}
EOF
fi
