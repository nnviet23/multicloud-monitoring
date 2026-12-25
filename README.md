# Multi-Cloud Monitoring & SOAR-Lite Platform

![k3s](https://img.shields.io/badge/k3s-v1.37.2%2Bk3s1-2563EB?style=flat-square)
![k3d](https://img.shields.io/badge/k3d-v5.6.0-2563EB?style=flat-square)
![OTel Collector](https://img.shields.io/badge/OTel_Collector-0.166.0-F5A800?style=flat-square)
![SemConv](https://img.shields.io/badge/SemConv-v1.45.0-F5A800?style=flat-square)
![Prometheus](https://img.shields.io/badge/Prometheus-v3.16.0-E6522C?style=flat-square)
![Thanos](https://img.shields.io/badge/Thanos-0.39.2-6D28D9?style=flat-square)
![Loki](https://img.shields.io/badge/Loki-3.6.20-F46800?style=flat-square)
![Tempo](https://img.shields.io/badge/Tempo-2.9.0-F46800?style=flat-square)
![Grafana](https://img.shields.io/badge/Grafana-12.3.1-F46800?style=flat-square)
![cert-manager](https://img.shields.io/badge/cert--manager-v1.21.3-326CE5?style=flat-square)

A lightweight **Hub-and-Spoke** multi-cluster observability and **SOAR-Lite HITL** remediation platform designed for a `4 vCPU / 20 GB RAM` WSL2 workstation. Three local `k3d` clusters (`hub-k3d`, `aws-k3d`, `azure-k3d`) share a single `mc-monitoring-net` (`172.28.0.0/16`) bridge, running `9` runtime Helm charts and `19` Kustomize targets (`6.71 GiB` workload RAM requests). Spoke Edge Collectors compute RED metrics before forwarding telemetry over mTLS 1.3 to the Hub Gateway for cross-cluster sampling, archival to MinIO, SLO alerting, and operator-approved GitHub Actions remediation.

![Multi-Cluster Hub-Spoke Topology](docs/diagrams/editorial/D1_Hub_Spoke_Topology.png)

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
│   ├── architecture.md      # Technical deep-dive (single source of truth)
│   ├── architecture/decisions/ # Architecture Decision Records (ADRs)
│   ├── diagrams/editorial/  # Publication-grade diagrams (D1-D6)
│   ├── github-setup.md      # GitHub Actions & self-hosted runner setup
│   └── runbooks.md          # Alert response runbooks
├── infra/                   # Python CLI, deploy engine, versions.yaml, k3d mirrors, scripts
├── schemas/                 # OTel SemConv v1.45.0 model & OPA Rego policies
├── telemetry-contracts/     # OTel Weaver v2 contract & Jinja2 config generators
└── tests/                   # Unit, script/schema, E2E, and Locust load tests
```

## Documentation

- [Technical Architecture Deep-Dive](docs/architecture.md) — Hub–Spoke topology, delivery control plane, CI/CD 7+3, mTLS/NetPol/RBAC, OTel Split-Pipeline, storage stack, SLOs, and SOAR-Lite Playbooks.
- [Architecture Decision Records (ADRs)](docs/architecture/decisions/README.md) — Design rationale and traceability matrix.
- [Operational Runbooks](docs/runbooks.md) — Confirmation steps, mitigations, and rollback queries for paging alerts.
- [GitHub Actions & Self-Hosted Runner Setup](docs/github-setup.md) — Repository variables, environments, and runner configuration.
