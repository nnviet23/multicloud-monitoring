#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

HUB_CONTEXT="k3d-hub-k3d"
ARGOCD_NAMESPACE="argocd"
ARGOCD_CHART_VERSION="10.19.0"
ARGOCD_VALUES="${REPO_ROOT}/deploy/platform/gitops/argo-cd/values.yaml"

if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
else
  PYTHON_BIN="python"
fi

echo "[1/4] Installing Argo CD (chart ${ARGOCD_CHART_VERSION} / app v3.6.2) on ${HUB_CONTEXT}..."
helm repo add argo https://argoproj.github.io/argo-helm >/dev/null 2>&1 || true
helm repo update argo >/dev/null

helm upgrade --install argocd argo/argo-cd \
  --version "${ARGOCD_CHART_VERSION}" \
  --kube-context "${HUB_CONTEXT}" \
  --namespace "${ARGOCD_NAMESPACE}" \
  --create-namespace \
  -f "${ARGOCD_VALUES}" \
  --wait

echo "[2/4] Waiting for Argo CD components to be ready..."
kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" \
  rollout status deployment/argocd-server --timeout=300s
kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" \
  rollout status deployment/argocd-repo-server --timeout=300s
kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" \
  rollout status deployment/argocd-applicationset-controller --timeout=300s
kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" \
  rollout status statefulset/argocd-application-controller --timeout=300s

echo "[3/4] Registering spoke clusters via register_argocd_spokes.py..."
"${PYTHON_BIN}" "${REPO_ROOT}/infra/scripts/register_argocd_spokes.py" \
  --hub-context "${HUB_CONTEXT}" \
  --argocd-namespace "${ARGOCD_NAMESPACE}"

echo "[4/4] Applying root bootstrap Application..."
kubectl --context "${HUB_CONTEXT}" apply -f "${REPO_ROOT}/deploy/bootstrap/root-app.yaml"

echo "Argo CD bootstrap complete."
