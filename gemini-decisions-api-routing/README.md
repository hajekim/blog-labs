# Gemini Decisions API (`gemini-decision-2`) Routing & Guardrail Benchmark Lab

Reader-reproducible Python (`uv`, `Python 3.12+`) verification lab comparing **Gemini Decisions API (`gemini-decision-2`)** against a generative Structured JSON baseline (`gemini-helium` with `thinking_level="minimal"`) on Vertex AI (`global` endpoint).

- **Blog Post**: [출력 토큰 0원의 비생성 라우팅과 Eval: Gemini Decisions API (gemini-decision-2) 기반 가드레일과 LLM Judge 비용, 지연 절감 가이드](https://haje.dev/ai/2026/12/29/gemini-decisions-api-zero-output-routing/)
- **For Coding Agents**: See [`AGENTS.md`](./AGENTS.md) for `$0` offline vs paid live execution guardrails and troubleshooting.

## Architecture & Flow

```mermaid
flowchart LR
    A["4 Enterprise Cases (12 Closed-Ended Questions)"] --> B["Interleaved A/B Runner (run_lab.py)"]
    B --> C["Gemini Decisions API (gemini-decision-2, $0 output)"]
    B --> D["Generative JSON Baseline (gemini-helium, minimal thinking)"]
    C --> E["Latency, Token, Cost & Quirk Summary"]
    D --> E
    E --> F["results/live_benchmark.json"]
```

## What This Lab Verifies

1. **Interleaved A/B Live Benchmark (`--mode benchmark`)**:
   - Evaluates 4 enterprise support & guardrail inputs across **12 simultaneous closed-ended questions** (`6 noul` guardrails/flags, `3 choice` routing labels, `3 score` rubrics) over `N >= 5` interleaved A/B runs (`40` total API calls, total estimated cost `< $0.10`; recorded run `$0.053752`, or `$0.053907` with quirk checks).
   - Measures wall-clock latency (median and min-max range), input/output/thinking tokens, estimated USD cost, schema parse errors, API errors, and HTTP 429 rate limits.
2. **Documented Quirk Verification (`--mode quirks`)**:
   - `noul` calibration range on `gemini-decision-2` (`[0, 1]` vs Decision 1 `[0.01, 0.99]`).
   - `score` spread-aware `confidence` vs `max(probabilities)`.
   - `choice` UTF-8 byte alphabetical key sorting (`none_of_the_above` sorted ahead of `security` vs `z_other` sorted last).
   - Sibling-question batch packing delta (`solo` vs `+12` sibling questions).
3. **Offline Unit Tests (`pytest`, `$0` cost)**:
   - Verifies token-to-USD pricing (`$0` output billing for `gemini-decision-2`), threshold-gated guardrail/routing logic, UTF-8 byte key-ordering guard, and interleaved A/B schedule/statistics.

## Prerequisites

- Google Cloud project with Vertex AI API (`aiplatform.googleapis.com`) enabled.
- IAM role `roles/aiplatform.user` granted to the caller principal on the target project.
- Application Default Credentials configured (`gcloud auth application-default login`) with quota project set:
  ```bash
  gcloud auth application-default set-quota-project "[YOUR_PROJECT_ID]" --quiet
  ```
- `uv` installed (`https://docs.astral.sh/uv/`).
- When running with a service account instead of user ADC, pass `--no-user-project-header` to omit `X-Goog-User-Project`.

## Run

Offline unit tests (`$0` cost, no GCP credentials required):

```bash
uv run pytest -v
```

Live Vertex AI benchmark and quirk verification:

```bash
export GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"
uv run python run_lab.py --mode all --runs 5 --location global --output results/my_benchmark.json --format markdown
```

You can also compare against `gemini-3.5-flash-lite` via `--baseline-model`:

```bash
GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]" uv run python run_lab.py --mode benchmark --runs 5 --baseline-model gemini-3.5-flash-lite --format markdown
```
