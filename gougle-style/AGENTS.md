# AGENTS.md — Coding Agent Guide for `gougle-style`

> **Monorepo Guardrails (`hajekim/blog-labs`)**: Read [`../AGENTS.md`](../AGENTS.md) first. Stay inside `gougle-style/`, run `$0` offline `uv run pytest -v` first, parameterize cloud IDs via `GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"`, and require explicit user confirmation before any paid GCP call or resource mutation.

## Repository Invariants
1. **Strict 4-Window Out-of-Time Cascade (`T1 -> T2 -> T3 -> T4`)**:
   - Never train Stage 1 retrievers (`style_models/retrieval.py`) on `T2`, `T3`, or `T4`.
   - Never fit Stage 2 LightGBM (`style_models/ranker.py`) on `T1` or `T4`.
   - Never leak `is_cold_start` item interactions into `T1`, `T2`, or `T3`.
2. **Production Stage Ordering**:
   - Hard global stockout filtering (`in_stock_global == True`) happens at Stage 1->2.
   - Decision Model (`style_decision/`) runs BEFORE async/optional LLM explanation so Bandit-explored items receive reasons and core serving latency stays `< 50ms`.
3. **Copyright & Data Hygiene**:
   - Never commit raw Amazon CSV/JSONL files, product images, or `.npy`/`.parquet` artifacts (`data/` is gitignored).
   - Keep `tests/test_recsys_pipeline.py` 100% offline and zero-network using deterministic synthetic fixtures.
4. **Verification Gate**:
   - Run `.venv/bin/pytest tests/ -v` after every change.
