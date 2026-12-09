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

# 2. Repo patterns for k3d helpers, CI/validation tools, and older stale tags
CLEANUP_REPOS=(
  "rancher/k3*"
  "ghcr.io/k3d-io/k3d-*"
  "prom/alertmanager"
  "bitnami/sealed-secrets-controller"
  "alpine/helm"
  "ghcr.io/yannh/kubeconform"
  "ghcr.io/kyverno/*"
  "otel/weaver"
  "aquasec/trivy"
  "ghcr.io/zizmorcore/zizmor"
  "koalaman/shellcheck"
  "rhysd/actionlint"
  "curlimages/curl"
)

echo "======================================================================"
echo "Cleaning ${#PROJECT_IMAGES[@]} project images + ${#CLEANUP_REPOS[@]} tool/k3d repo patterns..."
echo "======================================================================"

for img in "${PROJECT_IMAGES[@]}"; do
  docker rmi -f "${img}" 2>/dev/null || true
done

for repo in "${CLEANUP_REPOS[@]}"; do
  mapfile -t REPO_IDS < <(docker images "${repo}" -q | sort -u)
  if [ "${#REPO_IDS[@]}" -gt 0 ]; then
    docker rmi -f "${REPO_IDS[@]}" 2>/dev/null || true
  fi
done

echo "--> Pruning dangling Docker images..."
docker image prune -f
echo "All project, k3d, CI, and dangling images cleaned."
