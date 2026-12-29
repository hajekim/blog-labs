# blog-labs

Reproducible lab code and verification harnesses for [haje.dev](https://haje.dev) (`hajekim.github.io`) technical blog posts.

Each directory is a self-contained project with pinned dependencies, `$0` offline unit tests, live cloud verification commands, a `README.md`, and a coding-agent guide (`AGENTS.md`).

## Catalog

| Date | Lab | Blog Post | Stack | Cost / Mode | Agent |
| --- | --- | --- | --- | --- | --- |
| `2026-12-29` | [`gemini-decisions-api-routing/`](./gemini-decisions-api-routing/) | Draft (upcoming) | `Python 3.12+` `uv` `Vertex AI` | `$0` `pytest` / live `< $0.10` | [AGENTS.md](./gemini-decisions-api-routing/AGENTS.md) |
| `2026-12-28` | [`saas-ai-security/`](./saas-ai-security/) | [Series](https://haje.dev/series/saas-ai-security/) ([Part 1](https://haje.dev/security/2026/12/28/third-party-dlp-saas-key-blast-radius/), [Part 2](https://haje.dev/security/2026/12/28/enterprise-ai-platform-connector-mcp-oauth-security/)) | `Python 3.12+` `uv` `Bash` `GCP` | `$0` `pytest` & CLI / cloud sandbox | [AGENTS.md](./saas-ai-security/AGENTS.md) |
| `2026-12-27` | [`apache-flink-production/`](./apache-flink-production/) | [Series](https://haje.dev/series/apache-flink/) ([Part 1](https://haje.dev/data/2026/12/27/flink-production-3-failure-modes-break-and-fix/), [Part 2](https://haje.dev/data/2026/12/28/flink-production-2-e2e-savepoint-oncall-gke-forst/)) | `Java 11+` `Flink 1.20 LTS` `Python 3.12+` `uv` `GKE` | `$0` `pytest` & local Flink / opt-in GCS | [AGENTS.md](./apache-flink-production/AGENTS.md) |

## For Coding Agents

This repository ships root and per-lab `AGENTS.md` files so AI coding agents can run offline verification safely without triggering unintended cloud spend or policy changes. Read [`AGENTS.md`](./AGENTS.md) and the target lab's `AGENTS.md` before executing commands.

## License

Licensed under the [Apache License 2.0](./LICENSE).
