# Execute 10-Case B2C Deterministic Parity Suite in Harbor Sandbox

Run `/app/eval/run_b2c_eval.py` against `/app/eval/b2c_eval_queries.yaml` with `GUOGLESHOP_LIVE_MODE=0` and save the JSON output to `/app/b2c_eval_output.json`.

## Requirements
1. Execute `PYTHONPATH=/app GUOGLESHOP_LIVE_MODE=0 python3 /app/eval/run_b2c_eval.py > /app/b2c_eval_output.json`.
2. Ensure all 10 cases pass (`passed == 10`, `total == 10`).
