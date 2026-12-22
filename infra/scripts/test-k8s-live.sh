#!/usr/bin/env bash
# Optional live Kubernetes smoke-test harness for GradeLLM sandbox grading workloads.
# Usage:
#   ./infra/scripts/test-k8s-live.sh [--dry-run]
#
# Environment variables:
#   GRADELLM_K8S_TEST_NAMESPACE  Test namespace to create and clean up (default: gradellm-live-test)
#   GRADELLM_K8S_CREATE_KIND     Set to 1 to create/delete an ephemeral kind cluster
#   GRADELLM_K8S_KIND_CLUSTER    Name of the temporary kind cluster (default: gradellm-live-test)
#   GRADELLM_K8S_SMOKE_IMAGE     Image used for the non-root smoke pod (default: python:3.12-slim)

set -euo pipefail

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
fi

NAMESPACE="${GRADELLM_K8S_TEST_NAMESPACE:-gradellm-live-test}"
CREATE_KIND="${GRADELLM_K8S_CREATE_KIND:-0}"
KIND_CLUSTER="${GRADELLM_K8S_KIND_CLUSTER:-gradellm-live-test}"
SMOKE_IMAGE="${GRADELLM_K8S_SMOKE_IMAGE:-python:3.12-slim}"
POD_NAME="gradellm-smoke-check"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
KUSTOMIZE_DIR="${REPO_ROOT}/infra/sandbox-kubernetes"

run() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

cleanup() {
  if [[ "${DRY_RUN}" == "1" ]]; then
    echo "[dry-run] cleanup namespace ${NAMESPACE}"
    if [[ "${CREATE_KIND}" == "1" ]]; then
      echo "[dry-run] kind delete cluster --name ${KIND_CLUSTER}"
    fi
    return 0
  fi
  if command -v kubectl >/dev/null 2>&1; then
    kubectl -n "${NAMESPACE}" delete pod "${POD_NAME}" --ignore-not-found --wait=false >/dev/null 2>&1 || true
    kubectl delete namespace "${NAMESPACE}" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  fi
  if [[ "${CREATE_KIND}" == "1" ]] && command -v kind >/dev/null 2>&1; then
    kind delete cluster --name "${KIND_CLUSTER}" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

if [[ "${DRY_RUN}" == "0" ]]; then
  command -v kubectl >/dev/null 2>&1 || { echo "Error: kubectl is required." >&2; exit 1; }
  if [[ "${CREATE_KIND}" == "1" ]]; then
    command -v kind >/dev/null 2>&1 || { echo "Error: kind is required when GRADELLM_K8S_CREATE_KIND=1." >&2; exit 1; }
  fi
fi

if [[ "${CREATE_KIND}" == "1" ]]; then
  run kind create cluster --name "${KIND_CLUSTER}"
fi

echo "Validating Kustomize manifests in ${KUSTOMIZE_DIR}..."
run kubectl kustomize "${KUSTOMIZE_DIR}" >/dev/null

echo "Creating isolated test namespace: ${NAMESPACE}..."
run kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml
if [[ "${DRY_RUN}" == "0" ]]; then
  kubectl create namespace "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f -
fi

echo "Running non-root smoke grading workload pod (${POD_NAME})..."
if [[ "${DRY_RUN}" == "1" ]]; then
  echo "[dry-run] kubectl -n ${NAMESPACE} run ${POD_NAME} --image=${SMOKE_IMAGE} --restart=Never --rm -i --overrides=<restricted-nonroot-spec> -- python3 -c \"print('gradellm-k8s-smoke-ok')\""
else
  kubectl -n "${NAMESPACE}" run "${POD_NAME}" \
    --image="${SMOKE_IMAGE}" \
    --restart=Never \
    --rm -i \
    --overrides='{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":65532,"seccompProfile":{"type":"RuntimeDefault"}},"containers":[{"name":"gradellm-smoke-check","image":"'"${SMOKE_IMAGE}"'","command":["python3","-c","print(\"gradellm-k8s-smoke-ok\")"],"securityContext":{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]},"readOnlyRootFilesystem":true}}]}}' \
    | grep -q "gradellm-k8s-smoke-ok"
fi

echo "Live Kubernetes smoke test completed successfully."
