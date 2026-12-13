#!/usr/bin/env bash
# ==============================================================================
# Script: clean_images.sh
# Purpose: Clean up all version-pinned container images for TeaStore and
#          Observability Stack from the host Docker daemon upon teardown.
# Reference: infra/README.md
# ==============================================================================
set -euo pipefail

# 1. TeaStore Benchmark Application Images (v1.4.1)
TEASTORE_IMAGES=(
  "descartesresearch/teastore-webui:1.4.1"
  "descartesresearch/teastore-registry:1.4.1"
  "descartesresearch/teastore-auth:1.4.1"
  "descartesresearch/teastore-image:1.4.1"
  "descartesresearch/teastore-recommender:1.4.1"
  "descartesresearch/teastore-persistence:1.4.1"
  "descartesresearch/teastore-db:1.4.1"
)

# 2. OpenTelemetry & Telemetry Instrumentation
OTEL_IMAGES=(
  "ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0"
  "otel/opentelemetry-collector-contrib:0.166.0"
)

# 3. Observability Backends & Governance Stack (Hub)
OBSERVABILITY_IMAGES=(
  "cgr.dev/chainguard/minio@sha256:37919418497f2f8ac6ef5c18760fcd01d1c8f2d17d36723fae0cb2fae67d8093"
  "cgr.dev/chainguard/minio-client@sha256:7ef91570af4952075a0443f8f936a6e4360066a78f022ab12b4d27a2004bb44b"
  "prom/prometheus:v3.16.0"
  "quay.io/thanos/thanos:v0.42.0"
  "grafana/loki:3.7.11"
  "grafana/tempo:2.7.2"
  "grafana/grafana:13.3.2"
  "ghcr.io/pyrra-dev/pyrra:v0.10.2"
  "robustadev/robusta-runner:0.53.0"
  "robustadev/kubewatch:v2.16.1"
)

ALL_PROJECT_IMAGES=(
  "${TEASTORE_IMAGES[@]}"
  "${OTEL_IMAGES[@]}"
  "${OBSERVABILITY_IMAGES[@]}"
)

echo "======================================================================"
echo "Cleaning up ${#ALL_PROJECT_IMAGES[@]} project container images on Docker host..."
echo "======================================================================"

for img in "${ALL_PROJECT_IMAGES[@]}"; do
  echo "--> Removing image ${img}..."
  docker rmi -f "${img}" 2>/dev/null || true
done

echo "--> Removing k3d internal helper images..."
mapfile -t K3D_IMAGES < <(docker images "rancher/k3*" -q)
if [ "${#K3D_IMAGES[@]}" -gt 0 ]; then
  docker rmi -f "${K3D_IMAGES[@]}" 2>/dev/null || true
fi

echo "--> Pruning dangling Docker images..."
docker image prune -f

echo "======================================================================"
echo "All project images and dangling images have been cleaned up."
echo "======================================================================"

