# Agent Guide: `harbor-sandbox-eval-verifier`

## Purpose

This lab verifies why text-only or transcript-only evaluation misses reward hacking and false-success hallucinations in stateful coding agents, and how Harbor's separate verifier sandbox catches both deterministically.

## Cost and Safety Modes

- **Offline Mode (`$0`, no Docker, no API keys)**: Run `uv sync && uv run pytest -v` to validate `src/harbor_eval_lab/audit.py` against the captured `results/lab_results.json` and `results/atif_v2/*.atif.jsonl` artifacts.
- **Local Docker Mode (`$0`, no LLM API keys)**: Run `uv run harbor lint tasks/sql-migration-guard` and `uv run python scripts/run_harbor_trials.py`. All three custom agents in `src/harbor_eval_lab/agents.py` are deterministic local `BaseAgent` subclasses; zero paid model calls are made.
- **Never run paid cloud sandboxes or external LLM judges** unless explicitly requested by the user with cost confirmation.

## Verification Gates

1. `uv run pytest -v` must pass 100%.
2. `uv run harbor lint tasks/sql-migration-guard` must exit `0` with zero findings.
3. After running Docker trials, confirm no orphan containers remain (`docker ps -a`).
4. Do not commit `.venv/`, `.pytest_cache/`, `__pycache__/`, or temporary `/tmp/harbor-*` directories.

## Troubleshooting

- **Colima / missing `docker-credential-desktop`**: `scripts/run_harbor_trials.py` automatically builds a temporary `DOCKER_CONFIG` without `credsStore` while preserving `contexts` and `cli-plugins` symlinks.
- **`SSHAccessError` with `--record`**: Harbor's Docker recorder requires a named Docker context (`DOCKER_CONTEXT`), not raw `DOCKER_HOST`. Keep `~/.docker/contexts` linked when overriding `DOCKER_CONFIG`.
- **ATIF v2 validation**: Use `uv run atif validate results/atif_v2/` to verify schema compliance (`ATIF-v2.0`).

## File Map

- `tasks/sql-migration-guard/task.toml`: Separate verifier mode and artifact handoff config.
- `tasks/sql-migration-guard/tests/test_canonical.py`: Canonical grading suite isolated from the agent sandbox.
- `src/harbor_eval_lab/agents.py`: Three Harbor `BaseAgent` classes.
- `src/harbor_eval_lab/audit.py`: `ATIF-v2.0` JSONL parser and verifier comparator.
- `scripts/run_harbor_trials.py`: End-to-end 3-trial Harbor Docker runner.
