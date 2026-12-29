# Agent Guide: `gemini-decisions-api-routing`

Compares Vertex AI Gemini Decisions API (`gemini-decision-2`) against a generative Structured JSON baseline (`gemini-helium`) across 12 closed-ended guardrail, routing, and scoring questions.

## Environment

- Runtime: `Python 3.12+` managed by `uv` (`pyproject.toml`, `uv.lock`).
- Entrypoint: `run_lab.py`; library code under `src/decisions_routing_lab/`; unit tests under `tests/test_decisions_routing_lab.py`.

## Safe Offline Verification (`$0`, Run Immediately)

```bash
uv run pytest -v
```

Validates pricing (`$0` output billing for `gemini-decision-2`), UTF-8 byte choice key-order guard, threshold-gated routing/guardrail logic, and interleaved A/B scheduling without GCP credentials.

## Live Cloud Benchmark (Paid, Confirmation Required)

Requires explicit user confirmation with target `GOOGLE_CLOUD_PROJECT` before execution. Estimated cost is about `$0.05` (well under `$0.10` for `--mode all --runs 5`; recorded run was `$0.053907`).

```bash
export GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"
uv run python run_lab.py --mode all --runs 5 --location global --format markdown
```

## Data Hygiene

- **Preserve `results/live_benchmark.json`** unless the user explicitly asks to overwrite the recorded benchmark artifact. Omit `--output results/live_benchmark.json` or write to a separate path during ad-hoc tests.
- Never commit private project IDs or credentials.

## Troubleshooting

- `403 PERMISSION_DENIED` on Vertex AI: confirm `aiplatform.googleapis.com` is enabled, caller has `roles/aiplatform.user` on the target project, and ADC quota project is set via `gcloud auth application-default set-quota-project "[YOUR_PROJECT_ID]" --quiet`.
- Running under a service account instead of user ADC: pass `--no-user-project-header` to omit `X-Goog-User-Project`.
