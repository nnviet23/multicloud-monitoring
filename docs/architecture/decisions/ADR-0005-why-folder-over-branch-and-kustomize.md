# ADR-0005: Why Folder-Over-Branch and Kustomize

## Status
Accepted

## Context
A multi-cluster GitOps repository must represent `hub-k3d`, `aws-k3d`, and `azure-k3d` clearly without configuration drift or merge conflicts. Long-lived environment branches (`aws`, `azure`, `hub`) inevitably diverge, and mixing monolithic YAML files or automated image updates with human-edited patches complicates reviews.

## Decision
We adopt a **Folder-Over-Branch** strategy on `main`, combining Helm (for 13 third-party charts) with **Kustomize** and **Single Responsibility Principle (SRP)** manifest hygiene for all internal resources:
- **Directory Layout (`deploy/`):**
  - `deploy/bootstrap/`: Root App (`root-app.yaml`) and Wave definitions (`apps/`).
  - `deploy/clusters/{hub,aws,azure}/`: Per-cluster overlays, `sealed-secrets.yaml`, and identity patches (`patch-cluster-identity.yaml`).
  - `deploy/platform/`: Shared Helm `values.yaml` and Kustomize bases organized by domain (`alerting/`, `gitops/`, `observability/`, `security/`, `slo/`, `storage/`, `telemetry/`).
  - `deploy/policies/`: Kyverno CEL rules (`kyverno/`), Zero-Trust `NetworkPolicy` files (`network/{common,hub}/`), and cluster-scoped overlays (`hub/`, `spokes/`).
  - `deploy/workloads/teastore/`: Split workloads (`namespace/`, `aws-spoke/`, `azure-spoke/`, `release-images/`, `loadgen/`).
- **SRP & Ordered Naming:** One Kubernetes resource per file (`00-namespace.yaml` .. `07-job-*.yaml`) with image digests isolated in `deploy/workloads/teastore/release-images/kustomization.yaml`.

## Alternatives Considered
- **Branch-per-Environment:** Causes silent configuration drift between branches and cumbersome cross-cluster diffs.
- **Polyrepo:** Enforces isolation at the cost of heavy cross-repo coordination.
- **Custom Helm Charts for Internal Workloads:** Adds Go-templating overhead where Kustomize bases and strategic-merge patches are cleaner.

## Consequences
- **Positive:** Zero environment-branch drift; clean per-cluster diffs; automated validation across 19 Kustomize targets in `make validate-kustomize`.
- **Negative:** Increases total YAML file count and requires strict discipline on directory placement and Kustomize directory boundaries.
