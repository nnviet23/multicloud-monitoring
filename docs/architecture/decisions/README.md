# Architecture Decision Records (ADR) — Multi-Cloud Observability Platform

This directory contains the **13 Canonical Architecture Decision Records (ADRs)** for the **Multi-Cloud Observability & GitOps Platform** using the **SPEC RG TeaStore** benchmark across three `k3d` clusters (`hub-k3d`, `aws-k3d`, `azure-k3d`).

All normative configuration parameters, retention periods, WAN emulation parameters, and Zero-Trust security controls are embedded directly into their corresponding ADRs to ensure full traceability.

---

## 1. Index of 13 Canonical ADRs

| ADR ID | Title | Domain | Status |
| :--- | :--- | :--- | :--- |
| [ADR-0001](./ADR-0001-why-multi-cluster-hub-spoke.md) | Why Multi-Cluster Hub-Spoke Topology and WAN Emulation | Infrastructure & Network | `Accepted` |
| [ADR-0002](./ADR-0002-why-kyverno.md) | Why Kyverno for Policy-as-Code | DevSecOps & Compliance | `Accepted` |
| [ADR-0003](./ADR-0003-why-mtls-zero-trust-pki.md) | Why Native mTLS 1.3 and Zero-Trust PKI | Security & Zero-Trust | `Accepted` |
| [ADR-0004](./ADR-0004-why-argocd-and-applicationsets.md) | Why Argo CD, ApplicationSets, and App-of-Apps | GitOps & Delivery | `Accepted` |
| [ADR-0005](./ADR-0005-why-folder-over-branch-and-kustomize.md) | Why Folder-Over-Branch and Kustomize | Repository & Manifest Hygiene | `Accepted` |
| [ADR-0006](./ADR-0006-why-pyrra-and-robusta.md) | Why Pyrra and Robusta for SLOs and Smart Alerting | SRE & Smart Alerting | `Accepted` |
| [ADR-0007](./ADR-0007-why-opentelemetry-and-hub-spoke-pipeline.md) | Why OpenTelemetry and a Hub-Spoke Collector Pipeline | Telemetry & Processing | `Accepted` |
| [ADR-0008](./ADR-0008-why-thanos-loki-tempo.md) | Why Thanos, Loki, and Tempo for Observability Storage | Storage & Query Federation | `Accepted` |
| [ADR-0009](./ADR-0009-why-minio-object-storage.md) | Why MinIO for S3-Compatible Object Storage | Storage & Persistence | `Accepted` |
| [ADR-0010](./ADR-0010-why-teastore-and-locust.md) | Why SPEC RG TeaStore and Locust for Benchmarking | Benchmark & Workloads | `Accepted` |
| [ADR-0011](./ADR-0011-why-chaos-fault-injection.md) | Why Controlled Chaos Fault Injection | Chaos & Reliability | `Accepted` |
| [ADR-0012](./ADR-0012-why-telemetry-finops.md) | Why Multi-Cloud Telemetry FinOps Governance | FinOps & Economics | `Accepted` |
| [ADR-0013](./ADR-0013-why-ai-anomaly-detection-and-rca.md) | Why Closed-Loop AI Anomaly Detection and Trace RCA | AIOps & Intelligence | `Deferred / Archived` |

---

## 2. Traceability Matrix

| Canonical ADR | Key Quantitative & Normative Parameters |
| :--- | :--- |
| **ADR-0001** (Hub-Spoke Topology & WAN) | Docker subnet `172.28.0.0/16`, `k3d v5.6.0` (`rancher/k3s:v1.37.2-k3s1`), CoreDNS `NodeHosts` (`hub-gateway.hub.multicloud.local`, `thanos-query.hub.multicloud.local`, `k3d-*-serverlb`), `nicolaka/netshoot:v0.13` `tc netem` (`10ms` delay, `2ms` jitter, `0.1%` loss), 20 GB RAM workstation budget (~9.1 GiB Pod requests). |
| **ADR-0002** (Kyverno Policy-as-Code) | Kyverno `v1.20.0` (Wave `-1`), 5 CEL `ValidatingPolicy` (`policies.kyverno.io/v1`) rules under `deploy/policies/kyverno/`, `PolicyException` files in `deploy/policies/spokes/`, Shift-Left `kyverno-cli:v1.20.0` in `make validate-kustomize`/`make validate-helm`. |
| **ADR-0003** (Zero-Trust PKI & mTLS 1.3) | `cert-manager v1.21.3` (Wave `-2`) + `hub-pki` (Wave `-1`) issuing Root CA (`otel-root-ca`) and 3 ECDSA P-256 certs (`hub-otel-gateway-tls`, `{aws,azure}-spoke-collector-tls`, 90d/15d renew), `make sync-certs` cross-cluster Secret distribution, OTLP mTLS 1.3, `SOPS + age` + `SealedSecrets v0.24.5`. |
| **ADR-0004** (Argo CD & ApplicationSets) | Argo CD `v3.6.2` on `hub-k3d` (`https://localhost:8443`), Hub Sync Waves `-2..2` (`cert-manager` -> PKI/security/`storage` NS -> secrets/MinIO/Prom/policies -> LGTM+Thanos/Pyrra/Alertmanager/Robusta/Workflows -> Wave 2 configs), Spoke Sync Waves `-1..2`. |
| **ADR-0005** (Folder-Over-Branch & Kustomize) | Single-branch Folder-Over-Branch layout (`deploy/{bootstrap,clusters,platform,policies,workloads}/`), SRP manifest numbering (`00-`–`07-`), 19 Kustomize targets + 13 Helm charts. |
| **ADR-0006** (Pyrra & Robusta) | Pyrra `v0.10.2` (`configMapMode.enabled: false`, querying `thanos-query:9090`), Alertmanager `v0.27.0` (`utf8-strict-mode`, inhibit rules), Robusta `0.53.0` (Grafana `http://localhost:3000` deep links, Telegram sink, `auto-remediate.yml` capped at `2048Mi`), 8 `PrometheusRule` CRDs. |
| **ADR-0007** (OpenTelemetry Hub-Spoke Pipeline) | OTel Collector `0.166.0`, Java Agent `2.34.0` on all 6 TeaStore Java workloads, Edge `filter/drop_noise` + `tail_sampling` (`100%` errors / `>=1500ms` / `20%` baseline), Hub `servicegraph` + `spanmetrics` pre-tail-sampling (`100%` after Edge), OTTL SemConv `v1.45.0` (`otel/weaver:v0.28.0`), `:8889` scrape. |
| **ADR-0008** (Thanos, Loki, Tempo) | Prometheus `v3.16.0` (`24h` TSDB, `disableCompaction: true`), Thanos `v0.42.0` (`7d` raw, `30d` 5m after `40h`, `90d` 1h after `10d`), Loki `v3.7.11` (`168h` Schema v13), Tempo `v3.1.1` (`24h` `vParquet5` + `local-blocks` remote-write), Grafana `13.3.2` (`k8s-sidecar:2.14.3`, **8** provisioned dashboards). |
| **ADR-0009** (MinIO Object Storage) | MinIO Server + `mc` Chainguard SHA-256 digests (`storage` NS at Wave `-1`), 7 buckets (`thanos`, `loki`, `loki-chunks`, `loki-ruler`, `loki-admin`, `tempo`, `raw`) via `07-job-init-buckets.yaml`. |
| **ADR-0010** (TeaStore & Locust) | TeaStore `1.4.1`: compute (`webui`, `auth`, `recommender`, `image`, `registry`) on `aws-k3d`, persistence (`persistence`, `teastore-db` MySQL) on `azure-k3d`; Locust `2.24.0` (`locustfile.py` targeting `http://localhost:8080/tools.descartes.teastore.webui/`). |
| **ADR-0011** (Chaos Fault Injection) | `tests/chaos/` bounded fault runners (`tc netem` WAN via `nicolaka/netshoot:v0.13`, `http_5xx`, `webui_outage`, `db_lock`, JVM `FaultAgent` `cpu`/`memory_leak`) + `make test-chaos` unit suite + `make reset-wan` recovery. |
| **ADR-0012** (Telemetry FinOps) | Multi-cloud WAN egress optimization: `filter/drop_noise`, `20%` baseline tail sampling (`100%` errors & `>=1500ms`), OTLP `gzip` compression, MinIO S3 tiered storage + Thanos downsampling. |
| **ADR-0013** (AI Anomaly Detection & Trace RCA) | **Deferred / Archived** to branch `archive/ai-engine` (GRU Autoencoder + TCN + Isolation Forest, `:9108`, Grafana Panel 7, `AIOpsAnomalyDetected`, `runbook-06` removed from `main` to preserve 20 GB RAM headroom). |

---

## 3. ADR Evolution Rules

1. Any change to technical architecture, platform components, or SLO/FinOps parameters must be reflected in the corresponding canonical ADR.
2. ADR lifecycle states: `Proposed` → `Accepted` → `Implemented` → `Verified` → `Deferred / Archived` or `Superseded`.
3. Every Kubernetes manifest under `deploy/` or infrastructure script under `infra/` must trace back to these ADRs.
