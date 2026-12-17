# Infrastructure Tech Stack & Version Matrix

> **Document Path:** `infra/README.md`  
> **Single Source of Truth:** `infra/versions.yaml`  
> **Scope:** Multi-Cloud Observability & DevSecOps Platform (`hub-k3d`, `aws-k3d`, `azure-k3d`)  
> **Immutability Principle:** Floating tags (`:latest`, `:stable`) are strictly prohibited across all manifests, Helm values, scripts, and workflows.

---

## 1. Architecture & Deployment Strategy

To operate reliably inside a **20 GB RAM workstation budget**, platform components follow a **Declarative Push-Based Python CD Model** (`python -m infra.cli deploy`, implemented in `infra/deploy.py`):

* **9 Runtime Helm Charts (`.cache/charts/`):** `cert-manager`, `kube-prometheus-stack`, `thanos`, `loki`, `tempo`, `grafana`, `pyrra`, `alertmanager`, `robusta`. *(Bitnami Sealed Secrets and live Kyverno admission controller charts are removed per ADR §3.1/§3.3; secrets use SOPS + `age` in RAM piped via `kubectl apply --server-side`, and Kyverno CEL runs shift-left via `kyverno-cli`.)*
* **17 Kustomize Overlays:** TeaStore workloads, MinIO object storage, OTel Edge & Hub Gateway, `alertmanager-loki-bridge`, PKI `Certificate`s, Grafana Master Dashboard & datasources, Prometheus alert/recording rules, Pyrra SLOs, and Zero-Trust `NetworkPolicy` manifests.

---

## 2. Pinned Version Matrix (Synchronized with `infra/versions.yaml`)

### Host & Cluster Runtime
| Component | Pinned Version | Artifact / Image Identifier | Role & Notes |
|---|---|---|---|
| **k3s (Kubernetes)** | `v1.37.2+k3s1` | `rancher/k3s:v1.37.2-k3s1` | Hub & Spoke clusters with `--secrets-encryption@server:*` & `--disable=traefik@server:0` |
| **k3d** | `v5.6.0` | `k3d version v5.6.0` | Multi-cluster k3s lifecycle manager on `mc-monitoring-net` (`172.28.0.0/16`) |

### Telemetry & Schema Governance
| Component | Pinned Version | Artifact / Image Identifier | Role & Notes |
|---|---|---|---|
| **OTel Java Agent** | `2.34.0` | `ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0@sha256:9e32040d5521bc5771c1290e7757131f7f4032fb3ecdece37781a5f118d4ae64` | Zero-code JVM auto-instrumentation for TeaStore |
| **OTel Collector Contrib** | `0.166.0` | `otel/opentelemetry-collector-contrib:0.166.0` | Edge (`spanmetrics`, `redaction`) & Hub Gateway (`servicegraph`, `tail_sampling >= 500ms`) |
| **OTel Semantic Conventions** | `v1.45.0` | Schema Specification (`v1.45.0`) | Canonical telemetry attribute normalization standard |
| **OTel Weaver** | `0.28.0` | `otel/weaver:v0.28.0` (CLI) | Schema validation & OPA Rego contract checks |

### Observability, Storage & Alerting
| Component | Chart Version | Image Tag / Digest | Role & Notes |
|---|---|---|---|
| **Prometheus** | `kube-prometheus-stack` `94.4.1` | `prom/prometheus:v3.16.0` | Direct rule eval, OTLP receiver, 10m OOO window, 2h blocks |
| **Thanos** | `thanos` `17.3.1` | `quay.io/thanos/thanos:v0.39.2` | Sidecar, Query, Store Gateway, Compactor (7d/30d/90d; matches chart `appVersion`) |
| **Grafana Loki** | `loki` `7.7.0` | `grafana/loki:3.6.20` | TSDB v13, `retention_stream` (7d app / 90d SARIF & Alert History) |
| **Grafana Tempo** | `tempo` `1.24.4` | `grafana/tempo:2.9.0` | Distributed tracing (`vParquet4`, 72h retention) |
| **Grafana** | `grafana` `10.5.15` | `grafana/grafana:12.3.1` + `kiwigrid/k8s-sidecar:2.14.3` | 1 Master Dashboard (`01 - Multi-Cloud Command Center`, Collapsed Rows) |
| **MinIO Server & `mc`** | Kustomize | `cgr.dev/chainguard/minio@sha256:379194...` / `minio-client@sha256:7ef915...` | 4 S3 buckets (`thanos`, `loki`, `tempo`, `raw`) |
| **Pyrra** | `pyrra` `1.16.1` | `ghcr.io/pyrra-dev/pyrra:v0.10.2` | Multi-Window Multi-Burn-Rate SLO Operator |
| **Alertmanager** | `alertmanager` `2.5.3` | `prom/alertmanager:v0.35.1` | Paging alert router + webhook to `alertmanager-loki-bridge` |
| **Alertmanager-Loki Bridge** | Kustomize | `python:3.12-alpine@sha256:cacea6413405af7efdaae645a67f890109dc8a3b5f138162491a2e56e87306a8` | Non-root `64Mi` stdlib bridge pushing Alert History (`firing`+`resolved`) to Loki |
| **Robusta Runner** | `robusta` `0.53.0` | `robustadev/robusta-runner:0.53.0` | Read-Only ChatOps (`kubewatch` disabled; Alertmanager single entrypoint) |
| **cert-manager** | `cert-manager` `v1.21.3` | `quay.io/jetstack/cert-manager-*:v1.21.3` | ECDSA P-256 Root CA & mTLS 1.3 leaf cert lifecycle (`crds.enabled: true`) |
| **Kyverno CLI** | CI / Local | `ghcr.io/kyverno/kyverno-cli:v1.20.0` | Shift-Left CEL validation (5 policies + tightly scoped TeaStore exceptions) |

### Workloads & Load Generation
| Component | Pinned Version | Artifact / Image Identifier | Role & Notes |
|---|---|---|---|
| **TeaStore Services (6)** | `1.4.1` | `descartesresearch/teastore-*:1.4.1@sha256:...` | Pinned by digest in `infra/versions.yaml` & `release-images/kustomization.yaml` |
| **TeaStore DB (MySQL)** | `1.4.1` | `descartesresearch/teastore-db:1.4.1@sha256:5272db9431be077e7bef27d224bc29c07cf839dc0051b0aab4975b7233b13878` | Azure Spoke relational DB (`--innodb-buffer-pool-size=256M`) |
| **Locust** | `2.24.0` | `locustio/locust:2.24.0` | Official workload generator (`deploy/workloads/teastore/loadgen/locustfile.py`) |

---

## 3. Version Governance & Local Python Setup

1. All version changes MUST start in `infra/versions.yaml` and pass `pytest tests/unit/test_version_matrix.py`.
2. Local setup: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.
3. Lifecycle commands: `make up`, `make validate`, `make status`, `make down`.
