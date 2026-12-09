#!/usr/bin/env bash
# ==============================================================================
# Script: clean_images.sh
# Purpose: Clean up all project container images (from infra/cli.py), k3d helpers,
#          CI/validation tool images, and stale older tags from Docker host.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
[ -x "${PYTHON_BIN}" ] || PYTHON_BIN="python3"

# 1. Read canonical project images from infra/cli.py
mapfile -t PROJECT_IMAGES < <("${PYTHON_BIN}" -c '
import sys; sys.path.insert(0, "'"${REPO_ROOT}"'")
from infra.cli import CLUSTER_IMAGES
imgs = sorted({img for lst in CLUSTER_IMAGES.values() for img in lst})
print("\n".join(imgs))
')

# 2. CI / Validation tool images from Makefile
CI_IMAGES=(
  "alpine/helm:3.17.3"
  "ghcr.io/yannh/kubeconform:v0.8.0"
  "ghcr.io/kyverno/kyverno-cli:v1.20.0"
  "ghcr.io/kyverno/kyverno:v1.20.0"
  "ghcr.io/kyverno/reports-controller:v1.20.0"
  "ghcr.io/kyverno/background-controller:v1.20.0"
  "ghcr.io/kyverno/cleanup-controller:v1.20.0"
  "ghcr.io/kyverno/kyvernopre:v1.20.0"
  "otel/weaver:v0.28.0"
  "aquasec/trivy:0.76.2"
  "aquasec/trivy:0.69.3"
  "ghcr.io/zizmorcore/zizmor:1.22.0"
  "koalaman/shellcheck:stable"
  "rhysd/actionlint:latest"
  "curlimages/curl:8.11.1"
)

# 3. Stale repo patterns (catches older tags like alertmanager:v0.27.0, sealed-secrets:v0.24.5)
STALE_REPOS=(
  "rancher/k3*"
  "ghcr.io/k3d-io/k3d-*"
  "prom/alertmanager"
  "bitnami/sealed-secrets-controller"
)

echo "======================================================================"
echo "Cleaning ${#PROJECT_IMAGES[@]} project + ${#CI_IMAGES[@]} CI/tool images..."
echo "======================================================================"

for img in "${PROJECT_IMAGES[@]}" "${CI_IMAGES[@]}"; do
  docker rmi -f "${img}" 2>/dev/null || true
done

for repo in "${STALE_REPOS[@]}"; do
  mapfile -t REPO_IDS < <(docker images "${repo}" -q | sort -u)
  if [ "${#REPO_IDS[@]}" -gt 0 ]; then
    docker rmi -f "${REPO_IDS[@]}" 2>/dev/null || true
  fi
done

echo "--> Pruning dangling Docker images..."
docker image prune -f
echo "All project, k3d, CI, and dangling images cleaned."
