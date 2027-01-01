# Repository Agent Guide (`hajekim/blog-labs`)

This repository hosts self-contained, reproducible labs for technical blog posts.

## Working Rules

1. **Stay inside the target lab directory.** Each lab directory (`<lab>/` or grouped series `<series>/<part>/`, e.g. `guoglestore/part1-b2e/`) has its own `pyproject.toml`, `uv.lock`, tests, and scripts. Do not share virtual environments across labs.
2. **Read before running.** Before executing any command in `<lab>/`, read `<lab>/AGENTS.md` and `<lab>/README.md`.
3. **Verify offline first.** Run the lab's `$0` offline `pytest` suite (and any local read-only CLI checks) before discussing or attempting cloud execution.

## Cost and Safety Guardrails

- **Safe to run immediately (`$0`, local only):**
  - `uv run pytest -v` inside any lab directory.
  - Local Policy-as-Code YAML validators and `--dry-run` command previews.
- **Requires explicit user confirmation first:**
  - Any paid cloud API call (Vertex AI, Cloud DLP, or other billable GCP APIs).
  - Any live benchmark run (`run_lab.py --mode ...`).
  - Any GCP Org Policy, Access Context Manager, VPC-SC, or resource-mutating script (`--execute`).
  - Before running a cloud command, state the target `GOOGLE_CLOUD_PROJECT` (or sandbox project/org IDs), the exact command, and the estimated cost, and wait for user approval.
- **No secrets or private identifiers:**
  - Never hardcode personal/company GCP project IDs, organization IDs, emails, API keys, or OAuth tokens in source files, tests, docs, or committed JSON outputs.
  - Always parameterize via environment variables (`GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"`).

## Pre-Commit Checks

When adding or modifying a lab:

1. Run `uv run pytest -v` in every affected lab and confirm 100% pass.
2. Verify `git status` excludes `.venv/`, `.pytest_cache/`, `__pycache__/`, and `.env*`.
3. Keep each lab's `README.md`, `AGENTS.md`, and the root `README.md` catalog table in sync.
