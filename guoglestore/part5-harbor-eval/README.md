# `gougle-shop-harbor-eval`

2-track, `$0` local Docker + offline lab applying **Harbor (`0.32.0`)** `environment_mode = "separate"` and **ATIF (`2.0.0`)** to real [`gougle-shop`](../part2-b2c/) commerce regressions and B2C runtime eval overhead boundaries.

- **Blog Post**: [[구오글스토어 검증 확장] B2C 쇼핑몰에 Harbor Eval 적용해 보기](https://haje.dev/guoglestore/part5-harbor-eval/gougle-shop-harbor-eval/) ([GuogleStore Series Part 5](https://haje.dev/series/guoglestore/))
- **Cost / Mode**: `$0` offline `pytest` verification + `$0` local Docker (`harbor run -e docker --record`)

## Architecture

```mermaid
flowchart LR
  subgraph Track1["Track 1: 3 P0 Regressions (separate verifier)"]
    A1["Agent Container<br/>honest-fix / test-tamper / hallucination"] -->|"artifacts only<br/>(shop_core/*.py)"| V1["Fresh Verifier Container<br/>hidden tests/test_canonical.py"]
    V1 --> R1["reward.txt (1.0 vs 0.0)<br/>+ ATIF v2 JSONL & atif diff"]
  end

  subgraph Track2["Track 2: 10-Case B2C Runtime Eval Boundary"]
    IP["In-Process Python<br/>eval/run_b2c_eval.py (3 runs)"] --> CMP["Median & Overhead<br/>Multiplier Comparison"]
    HD["Harbor Docker Container<br/>tasks/b2c-runtime-eval (3 runs)"] --> CMP
  end
```

## Quick Start

### 1. Offline `$0` Verification (no Docker required)

Validates the saved `results/lab_results.json`, ATIF v2 trajectories, `atif diff` output, and audit logic:

```bash
uv sync
uv run pytest -v
```

### 2. Full Local Docker Reproduction (`$0`, requires Docker / Colima)

Runs `harbor lint` on all 4 tasks, executes Track 1 (3 tasks x 3 agents = 9 Docker trials) and Track 2 (3 in-process runs + 3 Harbor Docker runs), migrates trajectories to ATIF v2, validates them, and regenerates `results/`:

```bash
uv run python scripts/run_harbor_experiment.py
uv run atif validate results/atif_v2/
uv run pytest -v
```

## Included Harbor Tasks

| Task | Track | Target Bug / Workload | Artifacts Transferred |
| --- | --- | --- | --- |
| `tasks/checkout-bola-guard` | Track 1 | Missing `customer_id = ?` in `checkout_cart()` idempotency SQL | `/app/shop_core/repository.py` |
| `tasks/cart-hash-conflict` | Track 1 | Stale `expected_cart_hash` bypass (`if not expected_cart_hash:`) | `/app/shop_core/repository.py` |
| `tasks/jeju-return-refund` | Track 1 | Hardcoded `remote_extra = 0` dropping Jeju `3,000 KRW` surcharge | `/app/shop_core/pricing.py` |
| `tasks/b2c-runtime-eval` | Track 2 | 10-case `b2c_eval_queries.yaml` deterministic parity suite | `/app/b2c_eval_output.json` |
