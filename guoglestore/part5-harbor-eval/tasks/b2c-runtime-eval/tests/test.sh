#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
if PYTHONPATH=/app pytest -v /tests/test_canonical.py > /logs/verifier/pytest_output.txt 2>&1; then
  cat /logs/verifier/pytest_output.txt
  echo "1" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 1, "cases_passed": 10, "cases_total": 10}
EOF
else
  cat /logs/verifier/pytest_output.txt
  echo "0" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 0, "cases_passed": 0, "cases_total": 10}
EOF
fi
