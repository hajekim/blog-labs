# blog-labs

Reproducible lab code and verification harnesses for [haje.dev](https://haje.dev) technical blog posts.

Each directory is a self-contained project with pinned dependencies, `$0` offline unit tests, live cloud verification commands, a `README.md`, and a coding-agent guide (`AGENTS.md`).

## Catalog

| Date | Lab | Blog Post | Stack | Cost / Mode | Agent |
| --- | --- | --- | --- | --- | --- |
| `2027-01-04` | [`guoglestore/part5-harbor-eval/`](./guoglestore/part5-harbor-eval/) | [구오글스토어 시리즈](https://haje.dev/series/guoglestore/) Part 5 ([검증 확장: Harbor Eval](https://haje.dev/guoglestore/part5-harbor-eval/gougle-shop-harbor-eval/)) | `Harbor 0.32.0` `ATIF 2.0.0` `Docker` `FastAPI` `Python 3.12+` `uv` | `$0` `pytest` / local Docker Harbor | [AGENTS.md](./guoglestore/part5-harbor-eval/AGENTS.md) |
| `2027-01-03` | [`harbor-sandbox-eval-verifier/`](./harbor-sandbox-eval-verifier/) | [Harbor 분리 Verifier로 에이전트 검증하기](https://haje.dev/ai/harbor-separate-verifier/) | `Harbor 0.32.0` `ATIF 2.0.0` `Docker` `Python 3.12+` `uv` | `$0` `pytest` / local Docker Harbor | [AGENTS.md](./harbor-sandbox-eval-verifier/AGENTS.md) |
| `2027-01-02` | [`iceberg-v3-dv-occ/`](./iceberg-v3-dv-occ/) | [Iceberg v3 Deletion Vectors와 OCC 충돌 경계](https://haje.dev/data/iceberg-v3-dv-occ/) | `Spark 3.5.4 (Java 17)` `Iceberg 1.12.0/1.6.1` `Docker` `Python 3.12+` `uv` | `$0` `pytest` / local Docker Compose | [AGENTS.md](./iceberg-v3-dv-occ/AGENTS.md) |
| `2027-01-01` | [`k8s-apiserver-write-throughput/`](./k8s-apiserver-write-throughput/) | [kube-apiserver 쓰기 병목과 Go GC Ceiling](https://haje.dev/cloud/k8s-apiserver-gc-ceiling/) | `Go 1.27` `k8s.io/api v0.38.0` `Python 3.12+` `uv` | `$0` `pytest` & Go benchmark / read-only `kubectl` | [AGENTS.md](./k8s-apiserver-write-throughput/AGENTS.md) |
| `2027-01-01` | [`guoglestore/part4-unified/`](./guoglestore/part4-unified/) | [구오글스토어 시리즈](https://haje.dev/series/guoglestore/) Part 4 ([3-Plane 통합 아키텍처](https://haje.dev/guoglestore/part4-unified/unified-architecture/)) | `Python 3.12+` `uv` `Terraform` `GCP` | `$0` `pytest` & contract checks / Terraform | [AGENTS.md](./guoglestore/part4-unified/AGENTS.md) |
| `2026-12-29` | [`gemini-decisions-api-routing/`](./gemini-decisions-api-routing/) | [Gemini Decisions API: 출력 토큰 0원으로 라우팅과 가드레일 비용, 지연 줄이기](https://haje.dev/ai/gemini-decisions-api/) | `Python 3.12+` `uv` `Vertex AI` | `$0` `pytest` / live `< $0.10` | [AGENTS.md](./gemini-decisions-api-routing/AGENTS.md) |
| `2026-12-29` | [`guoglestore/part3-recsys/`](./guoglestore/part3-recsys/) | [구오글스토어 시리즈](https://haje.dev/series/guoglestore/) Part 3 ([AI 추천 모델 1-6](https://haje.dev/guoglestore/part3-recsys/01-data-multimodal/)) | `Python 3.12` `uv` `PyTorch` `LightGBM` `OpenCLIP` `Vertex AI` | `$0` `pytest` / opt-in Vertex AI & Cloud Run | [AGENTS.md](./guoglestore/part3-recsys/AGENTS.md) |
| `2026-12-28` | [`saas-ai-security/`](./saas-ai-security/) | [Series](https://haje.dev/series/saas-ai-security/) ([Part 1](https://haje.dev/saas-security/01-dlp-blast-radius/), [Part 2](https://haje.dev/saas-security/02-ai-connectors/)) | `Python 3.12+` `uv` `Bash` `GCP` | `$0` `pytest` & CLI / cloud sandbox | [AGENTS.md](./saas-ai-security/AGENTS.md) |
| `2026-12-27` | [`apache-flink-production/`](./apache-flink-production/) | [Series](https://haje.dev/series/apache-flink/) ([Part 1](https://haje.dev/apache-flink/01-failure-modes/), [Part 2](https://haje.dev/apache-flink/02-savepoint-gke/)) | `Java 11+` `Flink 1.20 LTS` `Python 3.12+` `uv` `GKE` | `$0` `pytest` & local Flink / opt-in GCS | [AGENTS.md](./apache-flink-production/AGENTS.md) |
| `2026-12-23` | [`guoglestore/part2-b2c/`](./guoglestore/part2-b2c/) | [구오글스토어 시리즈](https://haje.dev/series/guoglestore/) Part 2 ([B2C 쇼핑 에이전트 1-6](https://haje.dev/guoglestore/part2-b2c/01-projection/)) | `Python 3.13` `uv` `LangGraph` `Firestore` `React` `Cloud Run` | `$0` `pytest` & eval / opt-in Firestore & Vertex AI | [AGENTS.md](./guoglestore/part2-b2c/AGENTS.md) |
| `2026-12-22` | [`guoglestore/part1-b2e/`](./guoglestore/part1-b2e/) | [구오글스토어 시리즈](https://haje.dev/series/guoglestore/) Part 1 ([B2E 엔터프라이즈 에이전트 1-7](https://haje.dev/guoglestore/part1-b2e/01-bigquery/)) | `Python 3.13` `uv` `dbt` `BigQuery` `LangGraph` `Spanner` `A2A` | `$0` `pytest` & `dbt-duckdb` / opt-in GCP | [AGENTS.md](./guoglestore/part1-b2e/AGENTS.md) |

## For Coding Agents

This repository ships root and per-lab `AGENTS.md` files so AI coding agents can run offline verification safely without triggering unintended cloud spend or policy changes. Read [`AGENTS.md`](./AGENTS.md) and the target lab's `AGENTS.md` before executing commands.

## License

Licensed under the [Apache License 2.0](./LICENSE).
