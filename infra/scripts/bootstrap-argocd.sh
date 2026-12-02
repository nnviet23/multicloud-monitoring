#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

HUB_CONTEXT="k3d-hub-k3d"
ARGOCD_NAMESPACE="argocd"
ARGOCD_IMAGE="quay.io/argoproj/argocd"
ARGOCD_TAG="v3.6.2"
REDIS_IMAGE="redis"
REDIS_TAG="7.2.7-alpine"

echo "[1/4] Installing Argo CD (${ARGOCD_TAG}) on ${HUB_CONTEXT}..."
helm repo add argo https://argoproj.github.io/argo-helm >/dev/null 2>&1 || true
helm repo update argo >/dev/null

helm upgrade --install argocd argo/argo-cd \
  --kube-context "${HUB_CONTEXT}" \
  --namespace "${ARGOCD_NAMESPACE}" \
  --create-namespace \
  --set "global.image.repository=${ARGOCD_IMAGE}" \
  --set "global.image.tag=${ARGOCD_TAG}" \
  --set "redis.image.repository=${REDIS_IMAGE}" \
  --set "redis.image.tag=${REDIS_TAG}" \
  --wait

echo "[2/4] Waiting for Argo CD components to be ready..."
kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" \
  rollout status deployment/argocd-server --timeout=300s
kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" \
  rollout status statefulset/argocd-application-controller --timeout=300s

register_cluster() {
  local cluster_name="$1"
  local kube_context="$2"
  local internal_server="$3"

  echo "Registering cluster ${cluster_name} (${internal_server})..."
  local ca_data cert_data key_data
  ca_data="$(kubectl config view --raw --minify --context="${kube_context}" -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')"
  cert_data="$(kubectl config view --raw --minify --context="${kube_context}" -o jsonpath='{.users[0].user.client-certificate-data}')"
  key_data="$(kubectl config view --raw --minify --context="${kube_context}" -o jsonpath='{.users[0].user.client-key-data}')"

  kubectl --context "${HUB_CONTEXT}" -n "${ARGOCD_NAMESPACE}" apply -f - <<EOF
apiVersion: v1
kind: Secret
metadata:
  name: cluster-${cluster_name}
  namespace: ${ARGOCD_NAMESPACE}
  labels:
    argocd.argoproj.io/secret-type: cluster
type: Opaque
stringData:
  name: ${cluster_name}
  server: ${internal_server}
  config: |
    {
      "tlsClientConfig": {
        "insecure": false,
        "caData": "${ca_data}",
        "certData": "${cert_data}",
        "keyData": "${key_data}"
      }
    }
EOF
}

echo "[3/4] Registering spoke clusters in ${ARGOCD_NAMESPACE}..."
register_cluster "aws-k3d" "k3d-aws-k3d" "https://k3d-aws-k3d-server-0:6443"
register_cluster "azure-k3d" "k3d-azure-k3d" "https://k3d-azure-k3d-server-0:6443"

echo "[4/4] Applying root bootstrap Application..."
kubectl --context "${HUB_CONTEXT}" apply -f "${REPO_ROOT}/deploy/bootstrap/root-app.yaml"

echo "Argo CD bootstrap complete."
