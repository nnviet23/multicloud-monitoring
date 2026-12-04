# Infrastructure Tech Stack & Version Matrix

> **Document Path:** `infra/README.md`  
> **Scope:** Multi-Cloud Observability & GitOps Platform (`hub-k3d`, `aws-k3d`, `azure-k3d`)  
> **Immutability Principle:** **Floating tags (e.g., `:latest`, `:stable`) are strictly prohibited** across all Kubernetes manifests, Helm values, Dockerfiles, and automation scripts. Every artifact must be strictly version-pinned (by semantic tag or immutable SHA-256 digest) to guarantee deterministic, reproducible builds.

---

## 1. Architecture & Deployment Strategy

To minimize configuration drift and operational overhead on a 20 GB RAM workstation, platform components follow a **Hybrid GitOps Deployment Model**:

* **Helm Charts:** Used for third-party infrastructure engines with complex CRDs, Admission Webhooks, and RBAC matrices (`cert-manager`, `Kyverno`, `SealedSecrets`, `Argo CD`, `Grafana`, `Loki`, `Tempo`, `Prometheus`, `Thanos`, `Pyrra`, `Robusta`).
* **Kustomize Overlays:** Used for custom multi-cluster workloads split across the simulated WAN (`TeaStore`), load generation (`Locust`), lightweight lab object storage (`MinIO`), custom OTel Collector pipelines, and declarative glue resources (`ClusterIssuer`, `ClusterPolicy`, `ServiceLevelObjective`, `ApplicationSet`).

---

## 2. Pinned Version Matrix

### Host & Cluster Runtime
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **Ubuntu Linux** | `26.04 LTS` | Host OS Platform | Host | Workstation operating system |
| **Docker Engine** | `29.8.2` | Docker Engine Community `29.8.2` | Host | Container runtime daemon |
| **Docker Desktop** | `v4.95.0` | Docker Desktop `v4.95.0` | Host | Local Docker VM & management suite |
| **k3s (Kubernetes)** | `v1.37.2+k3s1` | `rancher/k3s:v1.37.2-k3s1` | CLI (`k3d`) | Lightweight Kubernetes distribution for Hub & Spokes |
| **k3d** | `v5.6.0` | `k3d version v5.6.0` | Host CLI | Multi-cluster k3s lifecycle manager in Docker |

### Telemetry
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **OTel Java Agent** | `2.34.0` | `ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0` | Kustomize | Zero-code JVM auto-instrumentation for TeaStore |
| **OTel Collector Contrib** | `0.166.0` | `otel/opentelemetry-collector-contrib:0.166.0` | Helm / Kustomize | Edge tail-sampling (Spokes) & Hub Gateway (OTTL, ServiceGraph) |
| **OTel Semantic Conventions** | `v1.45.0` | Schema Specification (`v1.45.0`) | Policy / OTTL | Canonical telemetry attribute normalization standard |
| **OTel Weaver** | `0.28.0` | `otel/weaver:v0.28.0` (CLI) | CI / Local | Schema validation, registry resolution, and telemetry contract checks |

### Observability & Aggregator
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **Prometheus** | `v3.16.0` | `prom/prometheus:v3.16.0` | Helm | Metrics scraping, TSDB, and Remote Write ingestion |
| **Thanos** | `v0.42.0` | `quay.io/thanos/thanos:v0.42.0` | Helm | Long-term metrics federation (Sidecar, Query, Store, Compact) |
| **Grafana Loki** | `v3.7.11` | `grafana/loki:3.7.11` | Helm (SingleBinary) | Schema v13 TSDB log aggregation with native OTLP ingestion |
| **Grafana Tempo** | `v3.1.1` | `grafana/tempo:3.1.1` | Helm (SingleBinary) | Distributed tracing backend with Parquet blocks & TraceQL |
| **Grafana** | `13.3.2` | `grafana/grafana:13.3.2` | Helm | Unified visualization UI (8 provisioned dashboards) |
| **K8s Sidecar** | `2.14.3` | `kiwigrid/k8s-sidecar:2.14.3` | Helm (Grafana) | Dynamic ConfigMap discovery for dashboards & datasources |

### Object Storage
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **MinIO Server** | `sha256:379194...` | `cgr.dev/chainguard/minio@sha256:37919418497f2f8ac6ef5c18760fcd01d1c8f2d17d36723fae0cb2fae67d8093` | Kustomize | S3-compatible tiered storage (`thanos`, `loki`, `tempo`, `raw`) |
| **MinIO Client (`mc`)** | `sha256:7ef915...` | `cgr.dev/chainguard/minio-client@sha256:7ef91570af4952075a0443f8f936a6e4360066a78f022ab12b4d27a2004bb44b` | Kustomize (Job) | Automated bucket provisioning Job on cluster bootstrap |

### SLO
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **Pyrra** | `v0.10.2` | `ghcr.io/pyrra-dev/pyrra:v0.10.2` | Helm | Multi-Window Multi-Burn-Rate SLO API & Kubernetes Operator |

### Alerting & Remediation
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **Alertmanager** | `v0.27.0` | `prom/alertmanager:v0.27.0` | Helm | Alert deduplication, grouping, and webhook routing to Robusta |
| **Robusta Runner** | `0.53.0` | `robustadev/robusta-runner:0.53.0` | Helm | Automated alert enrichment, Telegram routing & GitHub Actions remediation |
| **Robusta Forwarder** | `0.53.0` | `robustadev/robusta-forwarder:0.53.0` | Helm | Kubernetes API Server event listener for Robusta playbooks |

### Security & PKI
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **cert-manager** | `v1.21.3` | `quay.io/jetstack/cert-manager-{controller,webhook,cainjector}:v1.21.3` | Helm | In-cluster Root CA & automated mTLS 1.3 x509 certificate lifecycle |
| **Kyverno** | `v1.20.0` | `ghcr.io/kyverno/{kyverno,kyvernopre,background-controller,cleanup-controller,reports-controller}:v1.20.0` | Helm | Policy-as-Code Admission Controller (`ValidatingPolicy` with CEL) |
| **Kyverno CLI** | `v1.20.0` | `ghcr.io/kyverno/kyverno-cli:v1.20.0` | CI / Local | Offline `kyverno apply` / `kyverno test` validation against CEL policies |
| **Bitnami Sealed Secrets** | `v0.24.5` | `bitnami/sealed-secrets-controller:v0.24.5` | Helm | Asymmetric encryption for GitOps-safe Kubernetes Secrets |

### CI/CD & GitOps
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **Argo CD** | `v3.6.2` | `quay.io/argoproj/argocd:v3.6.2` | Helm | Centralized Hub-Spoke GitOps continuous delivery engine |
| **Redis (Argo CD)** | `7.2.7-alpine` | `redis:7.2.7-alpine` | Helm (Argo CD) | Internal state caching for Argo CD repo-server & controller |
| **Argo Workflows** | `v4.1.6` | `quay.io/argoproj/{workflow-controller,argocli}:v4.1.6` | Helm | Kubernetes-native workflow automation on Hub |
| **Kustomize** | `v5.3.0` | `registry.k8s.io/kustomize/kustomize:v5.3.0` | Host / CI | Declarative manifest overlays and patch composition |

### Benchmark & Chaos Engineering
| Component | Pinned Version | Artifact / Image Identifier | Deployment | Role & Notes |
|---|---|---|---|---|
| **Descartes TeaStore** | `1.4.1` | `descartesresearch/teastore-{webui,registry,auth,image,recommender,persistence}:1.4.1` | Kustomize | Multi-tier microservice benchmark split across `aws-k3d` and `azure-k3d` |
| **TeaStore DB (MySQL)** | `1.4.1` | `descartesresearch/teastore-db:1.4.1` | Kustomize | Relational database backing TeaStore Persistence on `azure-k3d` |
| **Locust** | `2.24.0` | `locustio/locust:2.24.0` | Kustomize | Distributed Python load generator targeting TeaStore WebUI |
| **WAN Emulator (`tc`)** | `v0.13` | `nicolaka/netshoot:v0.13` | CLI (`infra.cli`) | Sidecar container injecting `tc/netem` WAN latency & packet loss |

---

## 3. Version Governance & Upgrade Policy

1. **Zero Floating Tags:**
   * All manifests and Helm `values.yaml` files must reference explicit semantic tags or SHA-256 digests.
   * When installing via Helm, both the **Chart Version** (`--version`) and **Image Tag** must be pinned and synchronized with `PINNED_IMAGES` in `infra/cli.py`.
2. **Change Management Workflow:**
   * Upgrading any platform component requires:
     1. Updating the version table in `infra/README.md` and `PINNED_IMAGES` in `infra/cli.py`.
     2. Documenting breaking changes and compatibility impact in an Architecture Decision Record (`docs/architecture/decisions/`).
     3. Running offline validation (`make test` / `make validate-otel`) and OTel Weaver schema checks before live deployment.
3. **Scientific Reproducibility:**
   * Benchmark runs and chaos evaluations must record pinned container image versions/digests to ensure 100% reproducible telemetry datasets. *(AI anomaly detection components from `ADR-0013` are archived on branch `archive/ai-engine`.)*

---

## 4. Local Python Environment Setup (`.venv`)

The Platform CLI (`infra/cli.py`) and automated test suites require Python `3.12+` inside an isolated virtual environment:

```bash
# 1. Install python3-venv (Ubuntu/Debian)
sudo apt update && sudo apt install -y python3-venv

# 2. Create and activate the virtual environment at the repository root
python3 -m venv .venv
source .venv/bin/activate

# 3. Install pinned Python dependencies
pip install -r requirements.txt
```

---

## 5. Infrastructure Lifecycle & Teardown Runbook

All cluster provisioning, WAN emulation, mTLS certificate distribution, and image preloading are managed declaratively via `python -m infra.cli` (wrapped by `Makefile`):

### Standard Provisioning
```bash
make setup         # Pre-pull pinned images, cache 13 Helm charts, download OTel SemConv
make infra         # Create 3 k3d clusters, sync CoreDNS hosts, apply tc/netem WAN, preload images
make deploy-gitops # Bootstrap Argo CD, register Spokes, apply Root App, wait & sync mTLS certs
make seal-secrets  # Decrypt .env.enc in-memory (SOPS+age) and seal cluster Secrets
make status        # Verify cluster nodes and tc/netem WAN parameters
make validate      # Run YAML lint, secret checks, Kustomize/Helm Kyverno, OTel & Trivy gates
```

### Clean Teardown
To safely destroy all clusters, Docker networks, volumes, and in-cluster PKI secrets without leaving orphaned processes:

```bash
python -m infra.cli down
# or
make teardown
```

**Automated Cleanup Sequence:**
1. Safely deletes `hub-k3d`, `aws-k3d`, and `azure-k3d` via `k3d cluster delete`.
2. Force-removes any lingering `k3d-*` containers.
3. Removes the simulated WAN Docker bridge network (`mc-monitoring-net`).
4. Prunes dangling Docker volumes (reclaiming MinIO and MySQL storage).
5. Revokes and cleans up in-cluster mTLS secrets and local temporary certificate caches.