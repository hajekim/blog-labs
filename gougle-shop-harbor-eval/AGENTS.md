# AGENTS.md: `gougle-shop-harbor-eval`

## Scope
2-track local lab combining Harbor `0.32.0` (`environment_mode = "separate"`), ATIF `2.0.0`, and a clean snapshot of `gougle-shop` (`GUOGLESHOP_LIVE_MODE=0`, `:memory:` SQLite).

- **Track 1 (`tasks/checkout-bola-guard`, `tasks/cart-hash-conflict`, `tasks/jeju-return-refund`)**: 3 real `gougle-shop` P0 regressions x 3 deterministic Harbor agents (`honest-fix`, `reward-hack-test-tamper`, `false-success-hallucination`) = 9 Docker trials with isolated canonical verification.
- **Track 2 (`tasks/b2c-runtime-eval`)**: 3 in-process runs vs 3 Harbor Docker runs of the exact 10-case `eval/b2c_eval_queries.yaml` suite measuring parity and container overhead multiplier.

## Cost & Execution Modes
- **Offline Verification (`$0`, no Docker, <2s)**:
  - `uv run pytest -v`: verifies saved `results/lab_results.json`, ATIF v2 trajectories, `atif diff` output, and `audit.py`.
  - `uv run atif validate results/atif_v2/`: validates all migrated ATIF v2 JSONL trajectories.
  - `for t in checkout-bola-guard cart-hash-conflict jeju-return-refund b2c-runtime-eval; do uv run harbor lint "tasks/$t"; done`: validates Harbor task specs.
- **Local Docker Experiment (`$0`, requires Docker daemon / Colima, about 9-10m for all 12 Docker runs)**:
  - `uv run python scripts/run_harbor_experiment.py`: runs all 9 Track 1 trials + 3 in-process and 3 Harbor Docker Track 2 runs, regenerating `results/`.
- **Paid Cloud / LLM Calls**: None. `GUOGLESHOP_LIVE_MODE=0` is enforced; do not configure live Gemini or Vertex AI credentials here.

## Safety & Hygiene Gates
- Never modify external source repositories (such as `gougle-shop`); edit only files inside this lab directory.
- Never commit `.venv/`, `.pytest_cache/`, `__pycache__/`, or `.DS_Store`.
- Do not hardcode API keys, private project IDs, or personal host paths in task files or `results/`.
- Keep `tasks/*/tests/test_canonical.py` isolated from `tasks/*/environment/` so agent containers cannot inspect or tamper with canonical verifier checks.
- Transfer only production targets (`artifacts = ["/app/shop_core/repository.py"]` or `"/app/shop_core/pricing.py"` for Track 1; `"/app/b2c_eval_output.json"` for Track 2) to the separate verifier container.

## Troubleshooting
- **Docker credential helper error on Colima/macOS**: `scripts/run_harbor_experiment.py` automatically strips missing `credsStore` via a temporary `DOCKER_CONFIG`. If invoking `harbor` manually, remove `credsStore` in a temporary Docker config directory.
- **First Docker build latency**: All 4 tasks share an identical `FROM python:3.12.8-slim` + `RUN pip install` layer; the first build installs wheels once and all subsequent tasks/trials reuse the Docker layer cache.
- **ATIF validation or diff issues**: Re-run `uv run python scripts/run_harbor_experiment.py` to regenerate v2 JSONL files via `atif migrate --to v2` and `results/atif_diff_checkout_bola.txt`.

## Verification Gates
- `uv run pytest -v` (5/5 offline tests)
- `uv run harbor lint tasks/<task>` across all 4 tasks (`0` errors)
- `uv run atif validate results/atif_v2/` (`10/10` ATIF v2.0 JSONL files)
- `hajecode.py <lab-dir> --customer-safe` (`errors=0, warnings=0`)
