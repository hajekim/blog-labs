#!/usr/bin/env bash
# Reproduce Part 2 Section 5: Gemini Enterprise Org Policy v2 & isolated sandbox VPC-SC smoke test.
#
# Safety defaults:
#   - Default mode prints commands without executing (--dry-run).
#   - Pass --execute ONLY against a dedicated, isolated sandbox GCP project.
#   - Never target a shared or production project.
#   - Automatically deletes the temporary perimeter on exit via trap.

set -euo pipefail

MODE="dry-run"
if [[ "${1:-}" == "--execute" ]]; then
  MODE="execute"
elif [[ "${1:-}" != "" && "${1:-}" != "--dry-run" ]]; then
  echo "Usage: $0 [--dry-run | --execute]" >&2
  exit 2
fi

: "${SANDBOX_PROJECT_ID:?Set SANDBOX_PROJECT_ID to an isolated sandbox GCP project ID}"
: "${SANDBOX_PROJECT_NUMBER:?Set SANDBOX_PROJECT_NUMBER to the sandbox GCP project number}"
: "${ORG_ID:?Set ORG_ID to your GCP Organization ID}"
: "${ACCESS_POLICY_ID:?Set ACCESS_POLICY_ID to your Access Context Manager policy ID}"
: "${CALLER_EMAIL:?Set CALLER_EMAIL to the caller identity email for smoke Ingress}"

PERIMETER_NAME="${PERIMETER_NAME:-ge_vpcsc_lab_perimeter}"
DATA_STORE_ID="${DATA_STORE_ID:-vpcsc-smoke-ds}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INGRESS_TMPL="${SCRIPT_DIR}/../examples/ingress_smoke.yaml.tmpl"

run_or_echo() {
  if [[ "$MODE" == "dry-run" ]]; then
    printf '[DRY-RUN] %s\n' "$*"
  else
    eval "$@"
  fi
}

TMP_INGRESS=""
PERIMETER_CREATED=0

cleanup() {
  if [[ "$MODE" == "execute" && "$PERIMETER_CREATED" -eq 1 ]]; then
    echo "[CLEANUP] Deleting temporary VPC-SC perimeter: ${PERIMETER_NAME}"
    gcloud access-context-manager perimeters delete "${PERIMETER_NAME}" \
      --policy="${ACCESS_POLICY_ID}" --quiet || true
  fi
  if [[ -n "$TMP_INGRESS" && -f "$TMP_INGRESS" ]]; then
    rm -f "$TMP_INGRESS"
  fi
}
trap cleanup EXIT

echo "=== Step 1: Query Org Policy v2 discoveryengine.managed.* constraints ==="
run_or_echo "curl -sS -H \"Authorization: Bearer \$(gcloud auth print-access-token)\" \
  -H \"X-Goog-User-Project: ${SANDBOX_PROJECT_ID}\" \
  \"https://orgpolicy.googleapis.com/v2/organizations/${ORG_ID}/constraints?pageSize=200\" \
  | jq '.constraints[] | select(.name | contains(\"discoveryengine.managed.\")) | {name, actionType: .booleanConstraint.customConstraintDefinition.actionType, condition: .booleanConstraint.customConstraintDefinition.condition}'"

echo "=== Step 2: Create Dry-Run VPC-SC perimeter ==="
run_or_echo "gcloud access-context-manager perimeters dry-run create \"${PERIMETER_NAME}\" \
  --policy=\"${ACCESS_POLICY_ID}\" \
  --perimeter-title=\"GE VPC-SC Sandbox Lab\" \
  --perimeter-type=\"regular\" \
  --perimeter-resources=\"projects/${SANDBOX_PROJECT_NUMBER}\" \
  --perimeter-restricted-services=\"discoveryengine.googleapis.com,connectors.googleapis.com\" \
  --quiet"
if [[ "$MODE" == "execute" ]]; then
  PERIMETER_CREATED=1
fi

echo "=== Step 3: Enforce perimeter and verify HTTP 403 from outside ==="
run_or_echo "gcloud access-context-manager perimeters dry-run enforce \"${PERIMETER_NAME}\" \
  --policy=\"${ACCESS_POLICY_ID}\" --quiet"

BASE_URL="https://discoveryengine.googleapis.com/v1/projects/${SANDBOX_PROJECT_ID}/locations/global/collections/default_collection/dataStores"
run_or_echo "curl -i -sS -H \"Authorization: Bearer \$(gcloud auth print-access-token)\" \
  -H \"X-Goog-User-Project: ${SANDBOX_PROJECT_ID}\" \
  \"${BASE_URL}\""

echo "=== Step 4: Apply sandbox smoke Ingress rule and verify Data Store CRUD ==="
if [[ "$MODE" == "execute" ]]; then
  TMP_INGRESS="$(mktemp)"
  sed -e "s|<CALLER_EMAIL>|${CALLER_EMAIL}|g" \
      -e "s|<SANDBOX_PROJECT_NUMBER>|${SANDBOX_PROJECT_NUMBER}|g" \
      "${INGRESS_TMPL}" > "${TMP_INGRESS}"
  gcloud access-context-manager perimeters update "${PERIMETER_NAME}" \
    --policy="${ACCESS_POLICY_ID}" \
    --set-ingress-policies="${TMP_INGRESS}" --quiet
else
  echo "[DRY-RUN] Render ${INGRESS_TMPL} and update perimeter ${PERIMETER_NAME} with --set-ingress-policies"
fi

run_or_echo "curl -sS -X POST -H \"Authorization: Bearer \$(gcloud auth print-access-token)\" \
  -H \"X-Goog-User-Project: ${SANDBOX_PROJECT_ID}\" \
  -H \"Content-Type: application/json\" \
  \"${BASE_URL}?dataStoreId=${DATA_STORE_ID}\" \
  -d '{\"displayName\":\"${DATA_STORE_ID}\",\"industryVertical\":\"GENERIC\",\"contentConfig\":\"NO_CONTENT\"}'"

run_or_echo "curl -sS -H \"Authorization: Bearer \$(gcloud auth print-access-token)\" \
  -H \"X-Goog-User-Project: ${SANDBOX_PROJECT_ID}\" \
  \"${BASE_URL}/${DATA_STORE_ID}\""

run_or_echo "curl -sS -X DELETE -H \"Authorization: Bearer \$(gcloud auth print-access-token)\" \
  -H \"X-Goog-User-Project: ${SANDBOX_PROJECT_ID}\" \
  \"${BASE_URL}/${DATA_STORE_ID}\""

echo "=== Done (${MODE}) ==="
