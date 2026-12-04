# ADR-0004: Why Argo CD, ApplicationSets, and App-of-Apps

## Status
Accepted

## Context
Managing three Kubernetes clusters (`hub-k3d`, `aws-k3d`, `azure-k3d`) across 13 Helm charts and 19 Kustomize targets requires a centralized, declarative GitOps engine. Hand-maintaining individual `Application` manifests for every cluster-workload pair invites drift, while imperative `kubectl apply` scripts lack continuous reconciliation and ordered dependency orchestration.

## Decision
We standardize on **Argo CD (`v3.6.2`, Helm chart `10.19.0`)** deployed centrally on `hub-k3d` (`server.insecure: false`, TLS UI on `https://localhost:8443`) as the single GitOps control plane, with Spokes registered via `infra/scripts/register_argocd_spokes.py` (`https://k3d-{aws,azure}-k3d-serverlb:6443`):
- **Sequential App-of-Apps + Wave 2 ApplicationSets (`deploy/bootstrap/apps/`):**
  - `root-app.yaml` reconciles `deploy/bootstrap/apps/` using `argocd-cm` Application health Lua checks (`resource.customizations.health.argoproj.io_Application`) and `annotation` resource tracking.
  - **Hub (`applications-hub-helm.yaml` + `applicationset-hub.yaml`):**
    - **Wave `-2`:** `cert-manager` (`v1.21.3`).
    - **Wave `-1`:** `hub-sealed-secrets`, `hub-kyverno`, `hub-pki`, `hub-storage-namespace`.
    - **Wave `0`:** `hub-k3d-secrets`, `minio`, `kube-prometheus-stack`, `hub-policies` (`deploy/policies/hub`).
    - **Wave `1`:** `thanos`, `loki`, `tempo`, `grafana`, `pyrra`, `alertmanager`, `robusta`, `argo-workflows`.
    - **Wave `2`:** `hub-observability-configs` (`otel-gateway`, `grafana-datasources`, `grafana-dashboards`, `prometheus-rules`, `pyrra-slos`).
  - **Spokes (`applications-spokes-sequential.yaml` + `applicationset-spokes.yaml`):**
    - **Wave `-1`:** `{aws,azure}-k3d-kyverno`, `azure-k3d-sealed-secrets`, `{aws,azure}-k3d-teastore-namespace`.
    - **Wave `0`:** `{aws,azure}-k3d-edge` (OTel Edge Collector + Azure SealedSecrets/MySQL receiver).
    - **Wave `1`:** `{aws,azure}-k3d-policies` (`deploy/policies/spokes`).
    - **Wave `2`:** `spoke-teastore-workloads` (`aws-spoke` and `azure-spoke`).

## Alternatives Considered
- **Flux v2:** Lightweight and Kubernetes-native, but its per-cluster controller model consumes extra Spoke RAM and lacks Argo CD's centralized Hub-Spoke UI.
- **Push-based CI (`kubectl apply` in GitHub Actions):** Exposes local/private cluster APIs and provides no continuous drift self-healing.

## Consequences
- **Positive:** Single pane of glass for multi-cluster sync/health; eliminates Spoke GitOps controller RAM; deterministic Sync Waves eliminate namespace and CRD deadlocks.
- **Negative:** Hub-to-spoke WAN outages pause new syncs (running Spoke workloads remain unaffected); changes in `deploy/bootstrap/apps/` affect all managed clusters.
