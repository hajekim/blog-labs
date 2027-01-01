#!/usr/bin/env bash
set -euo pipefail

PYTHONPATH=/app GUOGLESHOP_LIVE_MODE=0 python3 /app/eval/run_b2c_eval.py > /app/b2c_eval_output.json
