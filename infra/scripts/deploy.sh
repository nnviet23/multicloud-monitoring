#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

HUB_CTX="${HUB_CTX:-k3d-hub-k3d}"
AWS_CTX="${AWS_CTX:-k3d-aws-k3d}"
AZURE_CTX="${AZURE_CTX:-k3d-azure-k3d}"
CHARTS_DIR="${REPO_ROOT}/.cache/charts"

if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
else
  PYTHON_BIN="python"
fi

require_chart() {
  local chart_path="${CHARTS_DIR}/$1"
  if [ ! -f "${chart_path}" ]; then
    echo "[ERROR] Missing cached chart ${chart_path}. Run 'make cache-charts' first." >&2
    exit 1
  fi
}

wait_for_secret() {
  local ctx="$1"
  local ns="$2"
  local secret_name="$3"
  local timeout="${4:-30}"
  local elapsed=0

  while [ "${elapsed}" -lt "${timeout}" ]; do
    if kubectl --context "${ctx}" -n "${ns}" get secret "${secret_name}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
    elapsed=$((elapsed + 2))
  done
  return 1
}

echo "======================================================================"
echo " Direct Multi-Cloud Platform Deployment (No Argo CD)"
echo " Note: Live Kyverno admission controllers are intentionally omitted"
echo "       to preserve the 20 GB RAM workstation budget; Kyverno CEL"
echo "       policies remain enforced offline via 'make validate'."
echo "======================================================================"

echo "--> Checking cluster reachability (${HUB_CTX}, ${AWS_CTX}, ${AZURE_CTX})..."
for ctx in "${HUB_CTX}" "${AWS_CTX}" "${AZURE_CTX}"; do
  if ! kubectl --context "${ctx}" get nodes >/dev/null 2>&1; then
    echo "[ERROR] Cluster context '${ctx}' is unreachable. Run 'make infra' first." >&2
    exit 1
  fi
done

for chart in \
  cert-manager-v1.21.3.tgz \
  sealed-secrets-2.22.0.tgz \
  kube-prometheus-stack-94.4.1.tgz \
  thanos-17.3.1.tgz \
  loki-7.7.0.tgz \
  tempo-1.24.4.tgz \
  grafana-10.5.15.tgz \
  pyrra-1.16.1.tgz \
  alertmanager-2.5.3.tgz \
  robusta-0.53.0.tgz; do
  require_chart "${chart}"
done

echo ""
echo "[Step 1/4] Hub Core, PKI & SealedSecrets (${HUB_CTX})..."

echo "--> Installing cert-manager..."
helm upgrade --install cert-manager "${CHARTS_DIR}/cert-manager-v1.21.3.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace cert-manager \
  --create-namespace \
  -f "${REPO_ROOT}/deploy/platform/security/cert-manager/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing sealed-secrets on Hub..."
helm upgrade --install sealed-secrets "${CHARTS_DIR}/sealed-secrets-2.22.0.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace kube-system \
  -f "${REPO_ROOT}/deploy/platform/security/sealed-secrets/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Applying storage and monitoring namespaces on Hub..."
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/storage/namespace"
kubectl --context "${HUB_CTX}" apply -f "${REPO_ROOT}/deploy/platform/telemetry/otel-collector/gateway/00-namespace.yaml"

echo "--> Waiting for cert-manager-webhook readiness..."
kubectl --context "${HUB_CTX}" -n cert-manager rollout status deployment/cert-manager-webhook --timeout=180s

echo "--> Applying PKI Root CA and mTLS Certificates..."
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/security/pki"

echo "--> Waiting for cert-manager Certificates and syncing Spoke mTLS Secrets..."
"${PYTHON_BIN}" -m infra.cli sync-certs --no-restart --hub-context "${HUB_CTX}" --aws-context "${AWS_CTX}" --azure-context "${AZURE_CTX}"

echo "--> Applying Hub SealedSecrets..."
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/clusters/hub"

ALL_HUB_SECRETS_READY=true
for sec in grafana-admin-creds loki-s3-creds tempo-s3-creds thanos-s3-creds robusta-secrets; do
  if ! wait_for_secret "${HUB_CTX}" "monitoring" "${sec}" 30; then
    ALL_HUB_SECRETS_READY=false
    break
  fi
done
if [ "${ALL_HUB_SECRETS_READY}" = "true" ] && ! wait_for_secret "${HUB_CTX}" "storage" "minio-creds" 30; then
  ALL_HUB_SECRETS_READY=false
fi

if [ "${ALL_HUB_SECRETS_READY}" != "true" ]; then
  if [ "${AUTO_RESEAL:-false}" = "true" ] && [ -f "${REPO_ROOT}/.env.enc" ] && command -v sops >/dev/null 2>&1 && command -v kubeseal >/dev/null 2>&1; then
    echo "--> SealedSecrets did not decrypt with existing ciphertext; re-sealing Hub (AUTO_RESEAL=true)..."
    "${PYTHON_BIN}" -m infra.cli seal-secrets --cluster hub --env-file "${REPO_ROOT}/.env.enc"
    kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/clusters/hub"
    for sec in grafana-admin-creds loki-s3-creds tempo-s3-creds thanos-s3-creds robusta-secrets; do
      if ! wait_for_secret "${HUB_CTX}" "monitoring" "${sec}" 30; then
        echo "[ERROR] Timed out waiting for Secret/${sec} in monitoring on ${HUB_CTX}" >&2
        exit 1
      fi
    done
    if ! wait_for_secret "${HUB_CTX}" "storage" "minio-creds" 30; then
      echo "[ERROR] Timed out waiting for Secret/minio-creds in storage on ${HUB_CTX}" >&2
      exit 1
    fi
  else
    echo "[ERROR] Hub SealedSecrets failed to decrypt within 30s. Run 'make seal-secrets' locally (or re-run with AUTO_RESEAL=true)." >&2
    exit 1
  fi
fi
echo "[OK] All Hub Secrets decrypted and ready."

echo ""
echo "[Step 2/4] Hub Storage & Observability (${HUB_CTX})..."

echo "--> Deploying MinIO object storage and bucket initialization Job..."
kubectl --context "${HUB_CTX}" -n storage delete job minio-init-buckets --ignore-not-found >/dev/null 2>&1 || true
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/storage/minio"
kubectl --context "${HUB_CTX}" -n storage rollout status statefulset/minio --timeout=300s
kubectl --context "${HUB_CTX}" -n storage wait --for=condition=Complete job/minio-init-buckets --timeout=300s

echo "--> Installing kube-prometheus-stack..."
helm upgrade --install kube-prometheus-stack "${CHARTS_DIR}/kube-prometheus-stack-94.4.1.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/observability/prometheus/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Thanos..."
helm upgrade --install thanos "${CHARTS_DIR}/thanos-17.3.1.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/observability/thanos/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Loki..."
helm upgrade --install loki "${CHARTS_DIR}/loki-7.7.0.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/observability/loki/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Tempo..."
helm upgrade --install tempo "${CHARTS_DIR}/tempo-1.24.4.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/observability/tempo/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Grafana..."
helm upgrade --install grafana "${CHARTS_DIR}/grafana-10.5.15.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/observability/grafana/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Pyrra..."
helm upgrade --install pyrra "${CHARTS_DIR}/pyrra-1.16.1.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/slo/pyrra/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Alertmanager..."
helm upgrade --install alertmanager "${CHARTS_DIR}/alertmanager-2.5.3.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/alerting/alertmanager/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Installing Robusta..."
helm upgrade --install robusta "${CHARTS_DIR}/robusta-0.53.0.tgz" \
  --kube-context "${HUB_CTX}" \
  --namespace monitoring \
  -f "${REPO_ROOT}/deploy/platform/alerting/robusta/values.yaml" \
  --wait \
  --timeout 300s

echo ""
echo "[Step 3/4] Hub Telemetry Gateway, Configs & NetworkPolicies (${HUB_CTX})..."

kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/telemetry/otel-collector/gateway"
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/observability/grafana/datasources"
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/observability/grafana/dashboards"
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/observability/prometheus/rules"
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/platform/slo/pyrra/slos"

kubectl --context "${HUB_CTX}" apply -f "${REPO_ROOT}/deploy/policies/network/common/12-default-deny-monitoring-networkpolicy.yaml"
kubectl --context "${HUB_CTX}" apply -f "${REPO_ROOT}/deploy/policies/network/common/13-allow-monitoring-traffic-networkpolicy.yaml"
kubectl --context "${HUB_CTX}" apply -f "${REPO_ROOT}/deploy/policies/network/common/14-allow-robusta-egress-networkpolicy.yaml"
kubectl --context "${HUB_CTX}" apply -k "${REPO_ROOT}/deploy/policies/network/hub"

kubectl --context "${HUB_CTX}" -n monitoring rollout restart deployment/otel-collector-hub
kubectl --context "${HUB_CTX}" -n monitoring rollout status deployment/otel-collector-hub --timeout=180s

echo ""
echo "[Step 4/4] Spoke Clusters (${AWS_CTX} & ${AZURE_CTX})..."

echo "--> Applying teastore namespace on both Spokes..."
kubectl --context "${AWS_CTX}" apply -k "${REPO_ROOT}/deploy/workloads/teastore/namespace"
kubectl --context "${AZURE_CTX}" apply -k "${REPO_ROOT}/deploy/workloads/teastore/namespace"

echo "--> Installing sealed-secrets on ${AZURE_CTX}..."
helm upgrade --install sealed-secrets "${CHARTS_DIR}/sealed-secrets-2.22.0.tgz" \
  --kube-context "${AZURE_CTX}" \
  --namespace kube-system \
  -f "${REPO_ROOT}/deploy/platform/security/sealed-secrets/values.yaml" \
  --wait \
  --timeout 300s

echo "--> Deploying OTel Edge Collector on ${AWS_CTX}..."
kubectl --context "${AWS_CTX}" apply -k "${REPO_ROOT}/deploy/clusters/aws"

echo "--> Deploying OTel Edge Collector, MySQL Receiver & Azure SealedSecrets on ${AZURE_CTX}..."
kubectl --context "${AZURE_CTX}" apply -k "${REPO_ROOT}/deploy/clusters/azure"

if ! wait_for_secret "${AZURE_CTX}" "teastore" "teastore-mysql-secret" 30 || \
   ! wait_for_secret "${AZURE_CTX}" "monitoring" "teastore-mysql-secret" 30; then
  if [ "${AUTO_RESEAL:-false}" = "true" ] && [ -f "${REPO_ROOT}/.env.enc" ] && command -v sops >/dev/null 2>&1 && command -v kubeseal >/dev/null 2>&1; then
    echo "--> Azure SealedSecrets did not decrypt with existing ciphertext; re-sealing Azure (AUTO_RESEAL=true)..."
    "${PYTHON_BIN}" -m infra.cli seal-secrets --cluster azure --env-file "${REPO_ROOT}/.env.enc"
    kubectl --context "${AZURE_CTX}" apply -k "${REPO_ROOT}/deploy/clusters/azure"
    kubectl --context "${AZURE_CTX}" -n monitoring rollout restart deployment/otel-collector-spoke || true
    if ! wait_for_secret "${AZURE_CTX}" "teastore" "teastore-mysql-secret" 30 || \
       ! wait_for_secret "${AZURE_CTX}" "monitoring" "teastore-mysql-secret" 30; then
      echo "[ERROR] Azure SealedSecrets (teastore-mysql-secret) did not decrypt on ${AZURE_CTX} after re-sealing." >&2
      exit 1
    fi
  else
    echo "[ERROR] Azure SealedSecrets (teastore-mysql-secret) failed to decrypt on ${AZURE_CTX}. Run 'make seal-secrets' locally (or re-run with AUTO_RESEAL=true)." >&2
    exit 1
  fi
fi

kubectl --context "${AWS_CTX}" -n monitoring rollout restart deployment/otel-collector-spoke
kubectl --context "${AZURE_CTX}" -n monitoring rollout restart deployment/otel-collector-spoke
kubectl --context "${AWS_CTX}" -n monitoring rollout status deployment/otel-collector-spoke --timeout=180s
kubectl --context "${AZURE_CTX}" -n monitoring rollout status deployment/otel-collector-spoke --timeout=180s

echo "--> Applying Zero-Trust NetworkPolicies on Spokes..."
kubectl --context "${AWS_CTX}" apply -k "${REPO_ROOT}/deploy/policies/network/common"
kubectl --context "${AZURE_CTX}" apply -k "${REPO_ROOT}/deploy/policies/network/common"

echo "--> Deploying TeaStore Data Tier (MySQL + Persistence) on ${AZURE_CTX}..."
kubectl --context "${AZURE_CTX}" apply -k "${REPO_ROOT}/deploy/workloads/teastore/azure-spoke"
kubectl --context "${AZURE_CTX}" -n teastore rollout status statefulset/teastore-db --timeout=300s

echo "--> Deploying TeaStore Frontend & Core Tier on ${AWS_CTX}..."
kubectl --context "${AWS_CTX}" apply -k "${REPO_ROOT}/deploy/workloads/teastore/aws-spoke"
kubectl --context "${AWS_CTX}" -n teastore rollout status deployment/teastore-registry --timeout=300s
kubectl --context "${AZURE_CTX}" -n teastore rollout status deployment/teastore-persistence --timeout=300s
for dep in teastore-auth teastore-image teastore-recommender teastore-webui; do
  kubectl --context "${AWS_CTX}" -n teastore rollout status "deployment/${dep}" --timeout=300s
done

echo ""
echo "======================================================================"
echo " Direct Deployment Completed Successfully!"
echo " Direct LoadBalancer UIs:"
echo "   - Grafana:        http://localhost:3000"
echo "   - MinIO Console:  http://localhost:9001"
echo "   - Thanos Query:   http://localhost:9090"
echo "   - Pyrra SLOs:     http://localhost:9099"
echo "   - TeaStore WebUI: http://localhost:8080/tools.descartes.teastore.webui/"
echo "======================================================================"
