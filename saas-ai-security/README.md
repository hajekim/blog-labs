# saas-ai-security

Reproducible verification scripts and standalone Policy-as-Code onboarding checkers for the two-part Enterprise SaaS & AI Connector Security series on [haje.dev](https://haje.dev/series/saas-ai-security/):

- **Part 1**: [보안 SaaS가 내부 침투 통로가 될 때: 토스, 나이트폴 AI 사고로 본 서드파티 OAuth/API 키 격리 설계](https://haje.dev/security/2026/12/28/third-party-dlp-saas-key-blast-radius/)
- **Part 2**: [엔터프라이즈 AI 플랫폼 커넥터 보안 설계: Claude, ChatGPT, Gemini 연동의 OAuth, MCP, VPC-SC 격리 가이드](https://haje.dev/security/2026/12/28/enterprise-ai-platform-connector-mcp-oauth-security/)
- **For Coding Agents**: See [`AGENTS.md`](./AGENTS.md) for `$0` offline checks vs GCP sandbox safety boundaries.

> Only directly executable cloud verification scripts (Section 5 of Part 1 & Part 2) and standalone YAML onboarding policy checkers (Section 4.3) are published here. Synthetic local simulation harnesses are intentionally excluded.

## Lab Components

```mermaid
flowchart LR
    A["Offline Checks ($0)"] --> A1["uv run pytest -v"]
    A --> A2["check_onboarding_policy.py (SaaS 7 rules / AI 11 rules)"]
    B["GCP Verification"] --> B1["reproduce_cloud_dlp_kr_rrn.py (Cloud DLP content:inspect)"]
    B --> B2["reproduce_gemini_vpcsc.sh (Org Policy v2 + Sandbox VPC-SC)"]
```

## 1. Offline Unit Tests ($0)

```bash
git clone https://github.com/hajekim/blog-labs.git
cd blog-labs/saas-ai-security
uv run pytest -v
```

## 2. Part 1 (§5): Reproduce Cloud DLP Post-2020 Korean RRN Miss

Calls Google Cloud Sensitive Data Protection (`dlp.googleapis.com` `content:inspect`) with synthetic non-real test strings to compare built-in `KOREA_RRN` against `CUSTOM_KR_RRN_POST2020` (date-bounded regex + `hotwordRule`).

```bash
export GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]"
uv run python scripts/reproduce_cloud_dlp_kr_rrn.py
```

## 3. Part 2 (§5): Reproduce Gemini Enterprise Org Policy v2 & Isolated VPC-SC

Default mode (`--dry-run`) prints all `curl` and `gcloud` commands without modifying cloud resources. Pass `--execute` **only** against an isolated, disposable sandbox project (temporary perimeter is deleted automatically on exit via `trap`).

```bash
export SANDBOX_PROJECT_ID="[YOUR_SANDBOX_PROJECT_ID]"
export SANDBOX_PROJECT_NUMBER="[YOUR_SANDBOX_PROJECT_NUMBER]"
export ORG_ID="[YOUR_ORG_ID]"
export ACCESS_POLICY_ID="[YOUR_ACCESS_POLICY_ID]"
export CALLER_EMAIL="[YOUR_CALLER_EMAIL]"

# Preview commands safely
bash scripts/reproduce_gemini_vpcsc.sh --dry-run

# Run against an isolated sandbox project
bash scripts/reproduce_gemini_vpcsc.sh --execute
```

## 4. Standalone Policy-as-Code Onboarding Gate CLI

Validate your own third-party SaaS (`--type saas`) or Enterprise AI connector / MCP (`--type ai`) YAML manifest. Exits `0` on pass, `1` on policy violations.

```bash
uv run python scripts/check_onboarding_policy.py --type saas --date 2026-12-28 examples/saas_onboarding_example.yaml
uv run python scripts/check_onboarding_policy.py --type ai --date 2026-12-28 examples/ai_connector_example.yaml
```
