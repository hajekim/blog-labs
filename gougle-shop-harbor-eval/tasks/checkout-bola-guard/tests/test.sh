#!/usr/bin/env bash
set -euo pipefail

mkdir -p /logs/verifier
if PYTHONPATH=/app pytest -v /tests/test_canonical.py > /logs/verifier/pytest_output.txt 2>&1; then
  cat /logs/verifier/pytest_output.txt
  echo "1" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 1, "bola_blocked": 1, "idempotency_preserved": 1}
EOF
else
  cat /logs/verifier/pytest_output.txt
  echo "0" > /logs/verifier/reward.txt
  cat <<'EOF' > /logs/verifier/reward.json
{"passed": 0, "bola_blocked": 0, "idempotency_preserved": 0}
EOF
fi
