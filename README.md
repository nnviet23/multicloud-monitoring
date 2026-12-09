<!-- markdownlint-disable MD033 -->
<div align="center">

# Multi-Cloud Observability & AIOps Platform

**A reproducible Hub-Spoke observability platform using OpenTelemetry, three local k3d clusters, GitOps, and Deep Learning anomaly detection.**

![k3s](https://img.shields.io/badge/k3s-v1.31.2-blue)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-v0.114.0-blueviolet)
![Grafana](https://img.shields.io/badge/Grafana-11.5.0-orange)
![GitOps](https://img.shields.io/badge/Argo%20CD-v2.12.3-success)

</div>

> **Built from first principles for multi-cloud telemetry research.**
> Every pipeline, policy, dashboard, and alert rule is declarative, version-pinned, and reproducible locally on a 20 GB RAM workstation.

---

## Architecture Overview

The platform implements **Baseline Architecture A** (Edge-Filtered Ingestion with Centralized Processing & Batch Ingestion) across three simulated clusters connected over a `tc/netem` WAN bridge (`mc-monitoring-net`, `172.28.0.0/16`, 10ms ±2ms RTT, 0.1% loss):

```text
  aws-k3d (Compute Spoke)                     azure-k3d (Data Spoke)
  ┌──────────────────────────┐                ┌──────────────────────────┐
  │ TeaStore WebUI / Auth    │                │ TeaStore Persistence     │
  │ Recommender / Image /Reg │                │ MySQL (teastore-db)      │
  │ OTel Edge Collector      │                │ OTel Edge Collector      │
  └────────────┬─────────────┘                └────────────┬─────────────┘
               │  OTLP/gRPC + mTLS 1.3 (tc/netem WAN)      │
               └─────────────────────┬─────────────────────┘
                                     ▼
                     hub-k3d (Central Observability Hub)
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ OTel Hub Gateway (OTTL SemConv v1.45.0, ServiceGraph, Tail Sampling)    │
  │   ├── Metrics: Prometheus + Thanos Sidecar / Query / Store / Compact    │
  │   ├── Logs:    Grafana Loki         Traces: Grafana Tempo               │
  │   ├── Storage: MinIO S3 (thanos-metrics, loki-data, tempo-traces, raw)  │
  │   ├── SLO/UI:  Pyrra (API + K8s Operator) · Grafana (10 Dashboards)     │
  │   ├── Alerting: Alertmanager -> Robusta Runner -> Telegram              │
  │   └── PKI/Sec: cert-manager v1.16.2 · SealedSecrets · NetworkPolicies   │
  └──────────────────────────────────┬──────────────────────────────────────┘
                                     ▼
   AI Engine V4.6 (MC-CausalGraph-AIOps: MC-STGAT + Conformal/Martingale + Loki + Tempo RCA :9108)
```

---

## Pinned Tech Stack

All container images and tools are strictly pinned (no `:latest` tags); full details live in [infra/README.md](infra/README.md).

| Layer | Component | Pinned Version | Role |
|---|---|---|---|
| **Clusters** | `k3s` / `k3d` | `v1.31.2+k3s1` / `v5.6.0` | Local 3-cluster Hub-Spoke simulation (`hub-k3d`, `aws-k3d`, `azure-k3d`) |
| **Automation** | Python Platform CLI (`infra.cli`) / Kustomize | `3.12+` / `v5.3.0` | Declarative lifecycle, WAN emulation, and in-memory cert sync |
| **GitOps & PKI** | Argo CD / `cert-manager` / SealedSecrets | `v2.12.3` / `v1.16.2` / `v0.24.5` | Multi-cluster GitOps delivery and zero-host-key mTLS 1.3 PKI |
| **Telemetry** | OTel Collector Contrib / Java Agent | `0.114.0` / `2.10.0` | Edge tail-sampling, OTTL SemConv v1.45.0 normalization, Service Graph |
| **Backends** | Prometheus / Thanos / Loki / Tempo / MinIO | `v2.50.0` / `v0.36.1` / `2.9.4` / `2.4.0` | Tiered metrics, logs, traces, and immutable raw S3 storage |
| **Visualization & SLO** | Grafana / Pyrra / Alertmanager / Robusta | `11.5.0` / `v0.7.3` / `v0.27.0` / `0.53.0` | Upstream dashboards, Multi-Burn-Rate SLOs, and Telegram alerting |
| **Benchmark & AI** | Descartes TeaStore / PyTorch (`MC-STGAT V4.6` & `V3`) | `1.4.1` (`teastore-db:1.4.1`) / `2.x` | Microservice workload, stealth chaos (`tests/chaos/`), and multimodal causal RCA |

---

## Quick Start

Provisioning and lifecycle are orchestrated via `Makefile` and the **Python Platform CLI** (`python -m infra.cli`):

```bash
# 1. Create .env from .env.example and pre-pull all pinned container images
make setup

# 2. Provision the 3 k3d clusters, WAN bridge, CoreDNS, in-cluster cert-manager PKI, and import images
make infra

# 3. Deploy Hub & Spoke observability stacks and TeaStore benchmark
make deploy

# 4. Verify cluster nodes, workload pods, and simulated WAN connectivity
make verify

# 5. Open port-forwards for Grafana (:3000), Thanos (:9090), Pyrra (:9099), MinIO (:9001)
make ui

# Tear down clusters cleanly when finished
make teardown
```

### Common Commands

- **Daily Operate & Debug:** `make status`, `make verify`, `make ui`, `make reset-wan`, `make test-wan`
- **GitOps & Policies:** `make deploy-gitops`, `make register-spokes`, `make deploy-policies`
- **Offline Validation & Tests:** `make test`, `make lint`, `make test-scripts`, `make test-ai`, `make ai-benchmark`, `make validate-otel`, `make fmt`
- **AI Anomaly Engine:** `make ai-run-v4` (recommended V4.6 MC-CausalGraph-AIOps), `make ai-train-v4`, `make ai-benchmark-v4`, `make ai-benchmark-rcaeval`, `make ai-run` (`V3` backward-compatible default, `AI_METRICS_HOST=0.0.0.0` for in-cluster Prometheus scrape)
- **Live Cluster Smoke Tests:** `make e2e` (`verify` + `test-wan` + `test-ai`)
- **Cleanup:** `make clean`, `make teardown`, `make clean-images`, `make purge-all`

### All Makefile Commands

| Target | Category | Description |
|---|---|---|
| `env-setup` | Setup & Infra | Ensure `.env` file exists from `.env.example` |
| `pull-images` | Setup & Infra | Pre-pull all version-pinned container images on host |
| `preload-images` | Setup & Infra | Import pre-pulled images into all 3 k3d clusters |
| `pki-generate` | Setup & Infra | Generate Root CA and mTLS 1.3 certificates for Hub & Spokes |
| `setup` | Setup & Infra | Run complete prerequisites setup (`env-setup` + `pull-images`) |
| `infra` | Setup & Infra | Provision all 3 k3d clusters, WAN, PKI, and preload images |
| `deploy-hub` | Deploy & GitOps | Deploy complete Hub Observability Stack via Kustomize Overlay |
| `deploy-spokes` | Deploy & GitOps | Deploy TeaStore Workloads and Edge OTel Collectors on Spokes |
| `register-spokes` | Deploy & GitOps | Register Spoke clusters in Hub Argo CD |
| `deploy-argocd` | Deploy & GitOps | Deploy Argo CD engine, ApplicationSets, and register spokes |
| `deploy-local` | Deploy & GitOps | Deploy complete system locally via `kubectl`/`kustomize` |
| `deploy-gitops` | Deploy & GitOps | Deploy complete system via Argo CD GitOps ApplicationSets |
| `deploy` | Deploy & GitOps | Alias to `deploy-local` (default direct deployment) |
| `deploy-policies` | Deploy & GitOps | Deploy Kyverno `ClusterPolicies` across all 3 clusters |
| `status` | Verify & Operate | Show live cluster, pod, and WAN status via Platform CLI |
| `verify` | Verify & Operate | Run comprehensive health verification across all clusters |
| `reset-wan` | Verify & Operate | Reapply WAN emulation parameters (`tc/netem`) |
| `test-wan` | Verify & Operate | Test simulated WAN latency and packet loss between Spokes |
| `ui` | Verify & Operate | Port-forward Grafana, Thanos Query, Pyrra SLO, and MinIO UIs |
| `test-scripts` | Test & Lint | Run all platform verification and hardening test scripts |
| `test-ai` | Test & Lint | Run full offline AI Anomaly Detection Engine unit test suite (`tests/chaos/`) |
| `ai-benchmark` | Test & Lint | Run 11-scenario synthetic benchmark on Model v3 (`evaluate_test.py --benchmark`) |
| `ai-run` | Verify & Operate | Start real-time AI Anomaly Detector & Trace RCA Engine (default: Model v3) |
| `ai-train-v4` | AI Engine V4.6 | Train MC-STGAT V4.6 + calibrate Conformal-EVT, Martingale & Pairwise Traffic Conservation |
| `ai-benchmark-v4` | AI Engine V4.6 | Run 6-method head-to-head benchmark + Ablations + 5 Beyond-Rules stress tests |
| `ai-benchmark-rcaeval` | AI Engine V4.6 | Run external public peer-reviewed RCAEval multimodal benchmark (69 incidents) |
| `ai-run-v4` | AI Engine V4.6 | Start real-time MC-CausalGraph-AIOps V4.6 Engine (Prometheus + Tempo + Loki -> `:9108`) |
| `validate-dashboards` | Test & Lint | Validate JSON syntax of all Grafana Dashboards |
| `validate-kustomize` | Test & Lint | Dry-run Kustomize build across Hub, Spokes, Argo CD, and SLOs |
| `validate-policies` | Test & Lint | Validate Kyverno `ClusterPolicies` syntax via Kustomize |
| `validate-otel` | Test & Lint | Validate OTel Collector architectural rules and export OTelBin YAMLs |
| `fmt` | Test & Lint | Format Python code with `ruff` if installed |
| `lint` | Test & Lint | Run complete static code & manifest linting |
| `test` | Test & Lint | Run all offline automated tests (Scripts, AI, Dashboards, Manifests, Policies, OTel) |
| `e2e` | Test & Lint | Run live cluster smoke tests (`verify`, `test-wan`, `test-ai`) |
| `clean` | Cleanup | Remove local Python caches and temporary build artifacts |
| `clean-images` | Cleanup | Remove all project container images and prune dangling images |
| `teardown` | Cleanup | Destroy all 3 clusters and clean up resources |
| `purge-all` | Cleanup | Full deep clean (`teardown` + `clean-images`) |

### Service Endpoints

| Service | URL | Credentials |
|---|---|---|
| **TeaStore WebUI** | `http://localhost:8080/tools.descartes.teastore.webui/` | Anonymous |
| **Grafana** | `http://localhost:3000` | `admin` / see `.env` (`CHANGE_ME_GRAFANA_ADMIN_PASSWORD`) |
| **MinIO Console** | `http://localhost:9001` | `admin` / see `.env` (`CHANGE_ME_MINIO_PASSWORD`) |
| **Thanos Query** | `http://localhost:9090` | None |
| **Pyrra SLO UI** | `http://localhost:9099` | None |

---

## Standardized Grafana Dashboards

All dashboards are provisioned as code from [`deploy/platform/visualization-grafana/dashboards/`](deploy/platform/visualization-grafana/dashboards/) using official upstream templates:

1. `01-platform-overview-golden-signals.json` — **Platform Overview** (4 Golden Signals + AI Engine V4.6 Panels 7–10)
2. `02-host-compute-node-exporter.json` — **Node Exporter Full** (Community ID #1860)
3. `03-kubernetes-cluster-overview.json` — **Kubernetes / Compute Resources / Cluster** (Kubernetes Mixin)
4. `04-jvm-teastore-runtime.json` — **JVM (Micrometer)** (Community ID #4701)
5. `05-mysql-database-overview.json` — **MySQL Overview** (Community ID #7362)
6. `06-wan-network-latency.json` — **WAN Network & Inter-Cluster Latency** (`tc/netem` RTT & drops)
7. `07-cross-cluster-service-graph.json` — **Cross-Cluster Service Graph** (`traces_service_graph_request_total`)
8. `08-slo-governance-pyrra-list.json` — **Pyrra - List** (Official Pyrra SLO fleet overview)
9. `09-slo-governance-pyrra-detail.json` — **Pyrra - Detail** (Official Pyrra Multi-Window Burn Rate)
10. `10-logs-traces-deepdive.json` — **Logs & Traces Deep-Dive** (Loki LogQL + Tempo TraceQL + Exemplars)

---

## Chaos Engineering & WAN Fault Injection

Controlled fault-injection experiments validate observability coverage, SLO burn-rate alerts, and AI Anomaly Detection RCA:
- **WAN Degradation (`CHAOS-01`):** `python -m infra.cli wan` & `tests/chaos/run_live.py` inject `tc/netem` latency/packet loss on `mc-monitoring-net` with automatic watchdog cleanup.
- **Service & Data Faults (`CHAOS-02..04`):** `tests/chaos/run_service_faults.py` & `tests/chaos/java/FaultAgent.java` trigger HTTP 5xx/pod outages, MySQL `LOCK TABLES`, and JVM CPU/memory leaks.
- **Stealth & Adversarial Faults (`CHAOS-05`, V4.6):** `tests/chaos/run_stealth_faults.py` injects live sub-SLO faults with 0 error logs & HTTP 200 OK (34% CPU miner, 107ms DB lock jitter, 5× traffic amplification, silent `-96%` traffic blackhole, slow memory creep, 4.4× benign flash crowd, and simultaneous dual-entity cross-cloud faults).

---

## AI Engine V4.6 Documentation & Research Guides

- **📘 Beginner-to-Defense Complete Guide (Tiếng Việt — rất chi tiết cho người mới làm AI):** [`docs/ai-engine-v46-complete-guide.md`](docs/ai-engine-v46-complete-guide.md) — giải thích từ kiến thức AI cơ bản, toán học, kiến trúc 6 trụ cột + mở rộng V4.6, luồng mã nguồn, ví dụ tính tay đến 15 câu hỏi bảo vệ đồ án.
- **⚙️ AI Engine Reference & Runbook:** [`ai-engine/README.md`](ai-engine/README.md) — tóm tắt chỉ số V4.6, cấu trúc mã nguồn, lệnh chạy & đối chứng với V3.
- **📊 Full Empirical & Thesis Evaluation Report:** [`experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md`](experiments/reports/report_ai-engine-v4-thesis-evaluation_20261205.md) — báo cáo thực nghiệm toàn diện (Held-Out Lab, Ablations, RCAEval 69 sự cố, Live 3-cluster `run01`–`run05` & 6 biểu đồ).
- **🏛️ Architecture Decision Record:** [`docs/architecture/decisions/ADR-0013-why-ai-anomaly-detection-and-rca.md`](docs/architecture/decisions/ADR-0013-why-ai-anomaly-detection-and-rca.md).

---

## Project Structure

```text
multicloud-monitoring/
├── .github/workflows/          # CI validation & OpenSSF Scorecard
├── ai-engine/                  # AI Engine V4.6 (MC-CausalGraph-AIOps) & V3 Reference + Benchmarks
├── deploy/
│   ├── bootstrap/              # Root Argo CD App & ApplicationSets
│   ├── clusters/               # Cluster overlays (hub, aws, azure)
│   ├── platform/               # Core observability, PKI, and Argo CD manifests
│   ├── policies/               # NetworkPolicies & Kyverno ClusterPolicies
│   ├── slos/                   # Pyrra SLO-as-code definitions
│   └── workloads/              # TeaStore benchmark & loadgen
├── docs/
│   ├── architecture/
│   │   ├── cheatsheets/        # Operational & tooling cheatsheets
│   │   ├── concepts/           # Platform engineering concepts (01-14)
│   │   └── decisions/          # Canonical ADRs (ADR-0001..ADR-0013)
│   ├── planning/               # Task & milestone tracking (docs/planning/progress.md)
│   └── runbooks/               # Incident response runbooks
├── infra/                      # Python Platform CLI (infra/cli.py) & version matrix
└── tests/                      # Automated verification & chaos experiments
```

---

## Upstream References

Third-party reference repositories are excluded from Git via `.gitignore` and cataloged here for reproducibility:

| Reference | Upstream Source | Usage in This Platform |
|---|---|---|
| **Platform Engineering Zero to Production** | [`platform-engineering-zero-to-production`](https://github.com/platwright/platform-engineering-zero-to-production) | README structure, 4 Golden Signals dashboard, GitOps & SRE practices |
| **OpenTelemetry Collector Contrib** | [`open-telemetry/opentelemetry-collector-contrib`](https://github.com/open-telemetry/opentelemetry-collector-contrib) | Receiver `metadata.yaml` contracts, OTTL, `tail_sampling`, `servicegraph` |
| **OpenTelemetry Semantic Conventions** | [`open-telemetry/semantic-conventions`](https://github.com/open-telemetry/semantic-conventions) | Canonical attributes (`SemConv v1.45.0`) |
| **OpenTelemetry Operator** | [`open-telemetry/opentelemetry-operator`](https://github.com/open-telemetry/opentelemetry-operator) | Auto-instrumentation patterns & Phase 5 reference |
| **Kubernetes Mixin** | [`kubernetes-monitoring/kubernetes-mixin`](https://github.com/kubernetes-monitoring/kubernetes-mixin) | Cluster resource dashboard & Kubernetes alert rules |
| **Grafana Community Dashboards** | Grafana Labs (`#1860`, `#4701`, `#7362`) | Node Exporter Full, JVM Micrometer, MySQL Overview |
| **Awesome Prometheus Alerts** | [`samber/awesome-prometheus-alerts`](https://github.com/samber/awesome-prometheus-alerts) | 8 domain-modular Prometheus alert rule files |
| **Pyrra & Thanos** | [`pyrra-dev/pyrra`](https://github.com/pyrra-dev/pyrra) & [`thanos-io/thanos`](https://github.com/thanos-io/thanos) | Official SLO dashboards (`Pyrra - List`/`Detail`) & Thanos federation |
| **Grafana Loki & Tempo** | [`grafana/loki`](https://github.com/grafana/loki) & [`grafana/tempo`](https://github.com/grafana/tempo) | S3 MinIO tiered storage configs & trace exemplars |
| **Robusta & Kyverno Policies** | [`robusta-dev/robusta`](https://github.com/robusta-dev/robusta) & [`kyverno/policies`](https://github.com/kyverno/policies) | Telegram alert playbooks & Pod Security admission policies |
| **Descartes TeaStore** | [`DescartesResearch/TeaStore`](https://github.com/DescartesResearch/TeaStore) | Multi-tier microservice benchmark application (`v1.4.1`) |
