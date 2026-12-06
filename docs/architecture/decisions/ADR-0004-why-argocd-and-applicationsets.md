# ADR-0004: Direct Makefile & GitHub Actions Delivery (Superseding Argo CD)

## Status
Superseded (Argo CD & ApplicationSets replaced by direct `Makefile` + `infra/scripts/deploy.sh` and `.github/workflows/deploy-local.yml`)

## Context
Originally, managing three Kubernetes clusters (`hub-k3d`, `aws-k3d`, `azure-k3d`) used a centralized Argo CD (`v3.6.2`) control plane with Sequential App-of-Apps and ApplicationSets. However, operating Argo CD (`argocd-server`, `argocd-repo-server`, `argocd-application-controller`, `argocd-applicationset-controller`, `redis`) plus Argo Workflows inside a single **20 GB RAM** local workstation budget consumed ~2–3 GB of memory, increased reconciliation latency over `k3d` bridges, and added extra failure modes during local iteration.

## Decision
We **superseded Argo CD and Argo Workflows** in favor of deterministic, ordered direct deployment via `Makefile` (`make deploy` -> `infra/scripts/deploy.sh`) paired with a self-hosted GitHub Actions runner (`.github/workflows/deploy-local.yml`):
- **Four-Step Ordered Deployment (`infra/scripts/deploy.sh`):**
  1. **Step 1 (Hub Core, PKI & SealedSecrets):** Preflight cluster reachability check; install `cert-manager` (`v1.21.3`) and `sealed-secrets` (`2.14.1`); apply `storage`/`monitoring` namespaces and `deploy/platform/security/pki`; wait and sync Spoke mTLS Secrets via `infra.cli sync-certs`; apply and verify Hub SealedSecrets (with optional `.env.enc` SOPS + `kubeseal` re-seal fallback).
  2. **Step 2 (Hub Storage & Observability):** Deploy MinIO + `minio-init-buckets` Job, then `helm upgrade --install --wait` for `kube-prometheus-stack`, `thanos`, `loki`, `tempo`, `grafana`, `pyrra`, `alertmanager`, and `robusta` from cached `.tgz` archives.
  3. **Step 3 (Hub Gateway, Configs & NetworkPolicies):** Apply `otel-collector/gateway`, `grafana/{datasources,dashboards}`, `prometheus/rules`, `pyrra/slos`, and Hub NetworkPolicies (`12-*`, `13-*`, `policies/network/hub`).
  4. **Step 4 (Spokes):** Apply `teastore` namespace, `sealed-secrets` on `azure-k3d`, OTel Edge collectors (`clusters/aws`, `clusters/azure`), Spoke NetworkPolicies (`policies/network/common`), and TeaStore Data (`azure-spoke`) + Compute (`aws-spoke`) tiers.
- **Automated Continuous Delivery:** `.github/workflows/deploy-local.yml` triggers on `push` to `main` / `feat/architecture-v2-gitops` and `workflow_dispatch`, executing `make deploy` on the local `self-hosted` runner with a `concurrency` lock.

## Alternatives Considered
- **Retain Argo CD App-of-Apps:** Provides continuous drift self-healing UI, but consumes ~2–3 GB RAM on `hub-k3d` and complicates rapid local `k3d` rebuilds.
- **Flux v2:** Lightweight, but still runs permanent reconciliation controllers in-cluster.

## Consequences
- **Positive:** Frees ~2–3 GB RAM on `hub-k3d`; removes `argocd` cluster registration/RBAC complexity and Helm repo-server timeouts; deterministic linear execution with explicit `rollout status` and `--wait` gates.
- **Negative:** No continuous in-cluster Git drift polling between `make deploy` / workflow runs; drift must be reconciled by re-running `make deploy` or pushing to trigger `deploy-local.yml`.
