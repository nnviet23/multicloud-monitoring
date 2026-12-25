# Multi-Cloud Monitoring & SOAR-Lite Platform

**Cluster, Infrastructure & Delivery**  
[![Kubernetes](https://img.shields.io/badge/k3s-v1.37.2--k3s1-326CE5?logo=kubernetes&logoColor=white)](https://github.com/k3s-io/k3s)
[![k3d](https://img.shields.io/badge/k3d-v5.6.0-326CE5?logo=kubernetes&logoColor=white)](https://github.com/k3d-io/k3d)
[![Docker](https://img.shields.io/badge/Docker_Desktop-v4.95.0%2F16-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/desktop/release-notes/)
![Python](https://img.shields.io/badge/Python_CLI-3.12%2B-3776AB?logo=python&logoColor=white)
![Netshoot](https://img.shields.io/badge/netshoot_tc%2Fnetem-v0.13-4B5563)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-Self--Hosted_Deploy-2088FF?logo=githubactions&logoColor=white)](https://docs.github.com/en/actions/concepts/runners/self-hosted-runners)

**Security, PKI & Policy-as-Code**  
[![cert-manager](https://img.shields.io/badge/cert--manager-v1.21.3-326CE5?logo=kubernetes&logoColor=white)](https://github.com/cert-manager/cert-manager)
[![Sealed Secrets](https://img.shields.io/badge/Sealed_Secrets-v0.41.2-326CE5?logo=kubernetes&logoColor=white)](https://github.com/bitnami/sealed-secrets)
![SOPS](https://img.shields.io/badge/SOPS_%2B_age-In--Memory_Decrypt-1F2937)
[![Kyverno](https://img.shields.io/badge/Kyverno-v1.20.0-4F46E5)](https://github.com/kyverno/kyverno)
![NetworkPolicy](https://img.shields.io/badge/NetworkPolicy-Zero--Trust_Default--Deny-059669)

**Storage & Telemetry Pipeline**  
[![MinIO](https://img.shields.io/badge/MinIO-Chainguard_Distroless-C72E49?logo=minio&logoColor=white)](https://images.chainguard.dev/directory/image/minio/versions)
[![OpenTelemetry Collector](https://img.shields.io/badge/OTel_Collector-0.166.0-F5A800?logo=opentelemetry&logoColor=white)](https://github.com/open-telemetry/opentelemetry-collector-contrib)
[![OpenTelemetry Java Agent](https://img.shields.io/badge/OTel_Java_Agent-2.34.0-F5A800?logo=opentelemetry&logoColor=white)](https://github.com/open-telemetry/opentelemetry-java-instrumentation)

**Observability, SLO & Alerting**  
[![Prometheus](https://img.shields.io/badge/Prometheus-v3.16.0-E6522C?logo=prometheus&logoColor=white)](https://github.com/prometheus/prometheus)
[![Thanos](https://img.shields.io/badge/Thanos-v0.39.2-7B42BC)](https://github.com/thanos-io/thanos)
[![Grafana Loki](https://img.shields.io/badge/Loki-3.6.20-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/loki)
[![Grafana Tempo](https://img.shields.io/badge/Tempo-2.9.0-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/tempo)
[![Grafana](https://img.shields.io/badge/Grafana-12.3.1-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/grafana)
[![Pyrra](https://img.shields.io/badge/Pyrra_SLO-v0.10.2-0EA5E9)](https://github.com/prometheus-community/pyrra)
[![Alertmanager](https://img.shields.io/badge/Alertmanager-v0.35.1-E6522C?logo=prometheus&logoColor=white)](https://github.com/prometheus/alertmanager)
[![Robusta](https://img.shields.io/badge/Robusta-0.53.0-2563EB)](https://github.com/robusta-dev/robusta)
![Telegram](https://img.shields.io/badge/Telegram-ChatOps_Alerts-26A5E4?logo=telegram&logoColor=white)

A lightweight **Hub-and-Spoke** multi-cluster observability and **SOAR-Lite HITL** remediation platform designed for a `4 vCPU / 20 GB RAM` WSL2 workstation. Three local `k3d` clusters (`hub-k3d`, `aws-k3d`, `azure-k3d`) share a single `mc-monitoring-net` (`172.28.0.0/16`) bridge, running `9` runtime Helm charts and `23` Kustomize targets (`6.71 GiB` workload RAM requests). Spoke Edge Collectors compute RED metrics before forwarding telemetry over mTLS 1.3 to the Hub Gateway for cross-cluster sampling, archival to MinIO, SLO alerting, and operator-approved GitHub Actions remediation.

![Multi-Cluster Hub-Spoke Topology](docs/diagrams/00_SystemArchitecture.png)

## Quickstart

**Prerequisites:** Docker, `k3d v5.6.0`, `kubectl`, `helm`, Python 3.12+, and `sops` + `age` (for decrypting `.env.enc` in RAM).

```bash
# 1. Start pull-through mirrors, create 3 k3d clusters, and bootstrap the platform
make up

# 2. Run static validation (Kustomize, OTel rules, YAML, Ruff, unit tests)
make validate

# 3. Inspect mirrors, pods, probe/OOM diagnostics, and Spoke mTLS cert expiry
make status
# Show only unhealthy pods/issues:
ONLY_ISSUES=1 make status

# 4. Tear down the 3 k3d clusters (preserves mirror cache volumes for fast rebuilds)
make down
```

## Local UI URLs

| Service | URL | Notes |
| :--- | :--- | :--- |
| Grafana | `http://localhost:3000` | 3 role-based dashboards (`01-command-center`, `02-observability-infra`, `03-devsecops-governance`) |
| Thanos Query | `http://localhost:9090` | Unified query across Prometheus (`24h`) and MinIO long-term blocks |
| Pyrra SLO UI | `http://localhost:9099` | TeaStore WebUI Availability (`99.5%`) & Latency (`95%`) SLOs |
| MinIO Console | `http://localhost:9001` | Object storage UI (S3 API at `http://localhost:9000`; buckets: `thanos`, `loki`, `tempo`, `raw`) |
| TeaStore WebUI | `http://localhost:8080/tools.descartes.teastore.webui/` | `aws-k3d` `NodePort 30088` (`externalTrafficPolicy: Local`) |
| Locust Loadgen | `http://localhost:8089` | Available when load generator is running |

## Repository Structure

```text
.
├── .github/workflows/       # CI 7-stage, CD 3-stage, and SOAR remediation workflows
├── deploy/
│   ├── clusters/            # Spoke-specific cluster patches (aws, azure)
│   ├── platform/            # Observability, storage (MinIO), PKI, alerting, OTel Collector
│   ├── policies/            # Kyverno CLI policies, NetworkPolicies, SOAR RBAC
│   └── workloads/teastore/  # TeaStore split across aws-spoke and azure-spoke
├── docs/
│   ├── architecture/        # v4.0 index, 6 domain deep-dives, glossary, and ADRs
│   ├── diagrams/editorial/  # Publication-grade diagrams (D1-D9)
│   ├── github-setup.md      # GitHub Actions & self-hosted runner setup
│   └── runbooks.md          # Alert response runbooks
├── infra/                   # Python CLI, deploy engine, versions.yaml, k3d mirrors, scripts
├── schemas/                 # OTel SemConv v1.45.0 model & OPA Rego policies
├── telemetry-contracts/     # OTel Weaver v2 contract & Jinja2 config generators
└── tests/                   # Unit, script/schema, E2E, and Locust load tests
```

## Documentation

- [Architecture Index (`v4.0`)](docs/architecture/architecture.md) — Hub-Spoke topology, navigation index, scope after Waves 1–6, and Appendix A metric contract.
  - [01 — Delivery, CI/CD & Governance](docs/architecture/01-delivery-cicd-governance.md)
  - [02 — Security & Trust Boundaries](docs/architecture/02-security-trust-boundaries.md)
  - [03 — Telemetry Pipeline & DNS](docs/architecture/03-telemetry-pipeline-dns.md)
  - [04 — Observability, Storage & Dashboards](docs/architecture/04-observability-storage-dashboards.md)
  - [05 — SLO, Alerting & SOAR-Lite](docs/architecture/05-slo-alerting-soar.md)
  - [06 — Evaluation & Benchmarks](docs/architecture/06-evaluation-benchmarks.md)
  - [Appendix B & C — Traceability & Glossary](docs/architecture/appendix-glossary.md)
- [Architecture Decision Records (ADRs)](docs/architecture/decisions/README.md) — Design rationale and traceability matrix.
- [Operational Runbooks](docs/runbooks.md) — Confirmation steps, mitigations, and rollback queries for paging alerts.
- [GitHub Actions & Self-Hosted Runner Setup](docs/github-setup.md) — Repository variables, environments, and runner configuration.
