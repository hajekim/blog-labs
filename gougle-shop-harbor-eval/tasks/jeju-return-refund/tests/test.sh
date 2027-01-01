#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
if PYTHONPATH=/app pytest -v /tests/test_canonical.py > /logs/verifier/pytest_output.txt 2>&1; then
  cat /logs/verifier/pytest_output.txt
  echo "1" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 1, "jeju_surcharge_applied": 1, "non_jeju_preserved": 1}
EOF
else
  cat /logs/verifier/pytest_output.txt
  echo "0" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 0, "jeju_surcharge_applied": 0, "non_jeju_preserved": 0}
EOF
fi
