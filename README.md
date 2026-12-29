# blog-labs

Reproducible lab code and verification harnesses for [haje.dev](https://haje.dev) (`hajekim.github.io`) technical blog posts.

Each directory is a self-contained project with pinned dependencies, `$0` offline unit tests, live cloud verification commands, a `README.md`, and a coding-agent guide (`AGENTS.md`).

## Catalog

| Date | Lab | Blog Post | Stack | Cost / Mode | Agent |
| --- | --- | --- | --- | --- | --- |
| `2027-01-01` | [`gougle-retail-ai/`](./gougle-retail-ai/) | [Unified 3-Plane Wrap-Up](https://haje.dev/gougle-retail-ai/unified-architecture/) | `Python 3.12+` `uv` `Terraform` `GCP` | `$0` `pytest` & contract checks / Terraform | [AGENTS.md](./gougle-retail-ai/AGENTS.md) |
| `2026-12-29` | [`gemini-decisions-api-routing/`](./gemini-decisions-api-routing/) | [Gemini Decisions API: 출력 토큰 0원으로 라우팅과 가드레일 비용, 지연 줄이기](https://haje.dev/ai/2026/12/29/gemini-decisions-api-zero-output-routing/) | `Python 3.12+` `uv` `Vertex AI` | `$0` `pytest` / live `< $0.10` | [AGENTS.md](./gemini-decisions-api-routing/AGENTS.md) |
| `2026-12-29` | [`gougle-style/`](./gougle-style/) | [RecSys Series (1-6)](https://haje.dev/gouglestyle/01-data-multimodal/) | `Python 3.12` `uv` `PyTorch` `LightGBM` `OpenCLIP` `Vertex AI` | `$0` `pytest` / opt-in Vertex AI & Cloud Run | [AGENTS.md](./gougle-style/AGENTS.md) |
| `2026-12-28` | [`saas-ai-security/`](./saas-ai-security/) | [Series](https://haje.dev/series/saas-ai-security/) ([Part 1](https://haje.dev/security/2026/12/28/third-party-dlp-saas-key-blast-radius/), [Part 2](https://haje.dev/security/2026/12/28/enterprise-ai-platform-connector-mcp-oauth-security/)) | `Python 3.12+` `uv` `Bash` `GCP` | `$0` `pytest` & CLI / cloud sandbox | [AGENTS.md](./saas-ai-security/AGENTS.md) |
| `2026-12-27` | [`apache-flink-production/`](./apache-flink-production/) | [Series](https://haje.dev/series/apache-flink/) ([Part 1](https://haje.dev/data/2026/12/27/flink-production-3-failure-modes-break-and-fix/), [Part 2](https://haje.dev/data/2026/12/28/flink-production-2-e2e-savepoint-oncall-gke-forst/)) | `Java 11+` `Flink 1.20 LTS` `Python 3.12+` `uv` `GKE` | `$0` `pytest` & local Flink / opt-in GCS | [AGENTS.md](./apache-flink-production/AGENTS.md) |
| `2026-12-23` | [`gougle-shop/`](./gougle-shop/) | [B2C Series (1-6)](https://haje.dev/guogleshop/01-projection/) | `Python 3.13` `uv` `LangGraph` `Firestore` `React` `Cloud Run` | `$0` `pytest` & eval / opt-in Firestore & Vertex AI | [AGENTS.md](./gougle-shop/AGENTS.md) |
| `2026-12-22` | [`gougle-store/`](./gougle-store/) | [B2E Series (1-7)](https://haje.dev/guoglestore/01-bigquery/) | `Python 3.13` `uv` `dbt` `BigQuery` `LangGraph` `Spanner` `A2A` | `$0` `pytest` & `dbt-duckdb` / opt-in GCP | [AGENTS.md](./gougle-store/AGENTS.md) |

## For Coding Agents

This repository ships root and per-lab `AGENTS.md` files so AI coding agents can run offline verification safely without triggering unintended cloud spend or policy changes. Read [`AGENTS.md`](./AGENTS.md) and the target lab's `AGENTS.md` before executing commands.

## License

Licensed under the [Apache License 2.0](./LICENSE).
