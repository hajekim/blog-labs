# Agent Guide: `saas-ai-security`

Reproducible verification scripts and standalone Policy-as-Code onboarding checkers for the Enterprise SaaS & AI Connector Security blog series.

## Environment and Layout

- Runtime: `Python 3.12+` managed by `uv` (`pyproject.toml`, `uv.lock`), plus `bash` (`gcloud`, `curl`, `jq`) for VPC-SC verification.
- Library: `src/saas_ai_security/dlp_rrn.py`, `src/saas_ai_security/policy_gate.py`.
- Scripts: `scripts/check_onboarding_policy.py`, `scripts/reproduce_cloud_dlp_kr_rrn.py`, `scripts/reproduce_gemini_vpcsc.sh`.
- Tests and examples: `tests/test_dlp_rrn.py`, `tests/test_policy_gate.py`, `examples/*.yaml`.

## Safe Offline Commands (`$0`, Run Immediately)

```bash
uv run pytest -v
uv run python scripts/check_onboarding_policy.py --type saas --date 2026-12-28 examples/saas_onboarding_example.yaml
uv run python scripts/check_onboarding_policy.py --type ai --date 2026-12-28 examples/ai_connector_example.yaml
```

Preview VPC-SC commands safely without mutating GCP resources (`--dry-run` is default):

```bash
SANDBOX_PROJECT_ID="example-sandbox" SANDBOX_PROJECT_NUMBER="123456789012" \
ORG_ID="123456789012" ACCESS_POLICY_ID="123456789012" CALLER_EMAIL="user@example.com" \
bash scripts/reproduce_gemini_vpcsc.sh --dry-run
```

## Cloud-Calling Commands (Confirmation Required)

Ask the user for explicit confirmation (target project/org IDs and scope) before running either command:

1. **Cloud DLP RRN check** (calls `dlp.googleapis.com` `content:inspect` on 3 synthetic non-real strings; minimal API cost):
   ```bash
   GOOGLE_CLOUD_PROJECT="[YOUR_PROJECT_ID]" uv run python scripts/reproduce_cloud_dlp_kr_rrn.py
   ```
2. **Isolated VPC-SC smoke test** (creates, enforces, updates, and deletes a temporary VPC-SC perimeter and Discovery Engine Data Store via `trap` cleanup):
   ```bash
   bash scripts/reproduce_gemini_vpcsc.sh --execute
   ```

## Hard Safety Warning

- **NEVER run `scripts/reproduce_gemini_vpcsc.sh --execute` against a production or shared GCP organization/project.** Enforcing a perimeter blocks API traffic outside the ingress rule. Target only a dedicated, disposable sandbox project.
- Troubleshooting: `dlp.googleapis.com` requires `gcloud auth login` (or `GOOGLE_OAUTH_ACCESS_TOKEN`); `reproduce_gemini_vpcsc.sh` requires `gcloud`, `curl`, and `jq`.
