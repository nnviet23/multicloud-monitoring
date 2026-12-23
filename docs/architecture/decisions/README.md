# Architecture Decision Records (ADR) — Multi-Cloud Observability Platform

> **Note:** These 13 ADRs are preserved as **historical thesis decision records**. The canonical live runtime architecture and metric contract is [`docs/architecture/architecture.md`](../architecture.md), and the active version matrix is [`infra/versions.yaml`](../../../infra/versions.yaml).

---

## 1. Index of 13 Canonical ADRs

| ADR ID | Title | Domain | Status |
| :--- | :--- | :--- | :--- |
| [ADR-0001](./ADR-0001-why-multi-cluster-hub-spoke.md) | Why Multi-Cluster Hub-Spoke Topology | Infrastructure & Network | `Accepted` |
| [ADR-0002](./ADR-0002-why-kyverno.md) | Why Kyverno for Policy-as-Code (Shift-Left CLI) | DevSecOps & Compliance | `Accepted` |
| [ADR-0003](./ADR-0003-why-mtls-zero-trust-pki.md) | Why Native mTLS 1.3 and Zero-Trust PKI | Security & Zero-Trust | `Accepted` |
| [ADR-0004](./ADR-0004-why-argocd-and-applicationsets.md) | Declarative Push-Based Python CD (Superseding Argo CD) | Delivery & Automation | `Superseded` |
| [ADR-0005](./ADR-0005-why-folder-over-branch-and-kustomize.md) | Why Folder-Over-Branch and Kustomize | Repository & Manifest Hygiene | `Accepted` |
| [ADR-0006](./ADR-0006-why-pyrra-and-robusta.md) | Why Pyrra and Robusta for SLOs and Smart Alerting | SRE & Smart Alerting | `Accepted` |
| [ADR-0007](./ADR-0007-why-opentelemetry-and-hub-spoke-pipeline.md) | Why OpenTelemetry and a Hub-Spoke Split-Pipeline | Telemetry & Processing | `Accepted` |
| [ADR-0008](./ADR-0008-why-thanos-loki-tempo.md) | Why Thanos, Loki, and Tempo for Observability Storage | Storage & Query Federation | `Accepted` |
| [ADR-0009](./ADR-0009-why-minio-object-storage.md) | Why MinIO for S3-Compatible Object Storage | Storage & Persistence | `Accepted` |
| [ADR-0010](./ADR-0010-why-teastore-and-locust.md) | Why SPEC RG TeaStore and Locust for Benchmarking | Benchmark & Workloads | `Accepted` |
| [ADR-0011](./ADR-0011-why-chaos-fault-injection.md) | Why Controlled Chaos Fault Injection | Chaos & Reliability | `Deferred / Clean Local Network` |
| [ADR-0012](./ADR-0012-why-telemetry-finops.md) | Why Multi-Cloud Telemetry FinOps Governance | FinOps & Economics | `Deferred` |
| [ADR-0013](./ADR-0013-why-ai-anomaly-detection-and-rca.md) | Why Closed-Loop AI Anomaly Detection and Trace RCA | AIOps & Intelligence | `Deferred / Archived` |

---

## 2. Traceability Matrix

| Canonical ADR | Current Runtime State (`HEAD`) |
| :--- | :--- |
| **ADR-0001** (Hub-Spoke Topology) | Docker subnet `172.28.0.0/16` (`mc-monitoring-net`), 3 `k3d` clusters with `--secrets-encryption@server:*` and 3 pull-through registry mirrors (`mc-registry-{dockerhub,quay,ghcr}`). `tc netem`/`netshoot` removed for clean local baseline. |
| **ADR-0002** (Kyverno Policy-as-Code) | 5 CEL `ValidatingPolicy` rules + 2 scoped `PolicyException`s (`teastore-db`, Tomcat), enforced Shift-Left via `kyverno-cli` in CI/`make validate`. |
| **ADR-0003** (Zero-Trust PKI & mTLS 1.3) | `cert-manager` (`otel-root-ca`, ECDSA P-256) issuing mTLS 1.3 certs + `SOPS + age` RAM decryption with `kubectl apply --server-side` (SealedSecrets removed). |
| **ADR-0004** (Direct Push-Based CD) | Argo CD superseded by `infra/cli.py` + `infra/deploy.py` (`--delta`, `max_workers=2`) and 4 public `Makefile` commands (`up`, `validate`, `status`, `down`). `deploy.sh` removed. |
| **ADR-0005** (Folder-Over-Branch & Kustomize) | `deploy/{clusters,platform,policies,workloads}/`, **9 runtime Helm charts** and **19 Kustomize targets** pinned in `infra/versions.yaml`. |
| **ADR-0006** (Pyrra & Robusta) | Pyrra 2 user-facing SLOs (`99.5%` avail, `95% < 500ms` latency), 8 static + 2 Fast-Burn paging alerts, `alertmanager-loki-bridge` (90d), Read-Only Robusta `0.53.0` (`kubewatch: false`), SOAR Playbooks 0/1/2 (`remediate.yml`, `remediate-quarantine.yml`, `remediate-block-ip.yml`). |
| **ADR-0007** (OpenTelemetry Split-Pipeline) | Collector `0.166.0`, Java Agent `2.34.0`: Spoke Edge runs `resourcedetection` → `redaction` → `spanmetrics` (100% valid spans); Hub Gateway runs `transform/normalize_cloud` (with `nil`/`""` guards) → `servicegraph` → `tail_sampling` (`ERROR`, `>=500ms`, `20%`). |
| **ADR-0008** (Thanos, Loki, Tempo) | Prometheus + Thanos (`Sidecar`, `Query`, `Store Gateway`, `Compactor`), Loki `3.6.20` (`TSDB v13`, local Ruler, 7d app / 90d audit retention), Tempo `2.9.0` (`vParquet4`, `72h`), **3 role-based Grafana dashboards** (`01-command-center.json`, `02-observability-infra.json`, `03-devsecops-governance.json`). |
| **ADR-0009** (MinIO Object Storage) | **4 MinIO buckets** (`thanos`, `loki`, `tempo` unversioned; `raw` versioned + 30d noncurrent ILM; `tempo` 3d ILM). |
| **ADR-0010** (TeaStore & Locust) | TeaStore `1.4.1` (`-XX:MaxRAMPercentage=65.0`, `startupProbe`, JSON `AccessLogValve` `/dev/stdout` + NodePort `externalTrafficPolicy: Local` on `webui`), MySQL `256M` pool; Locust load generator. |
| **ADR-0011** (Chaos Fault Injection) | **Deferred / Clean Local Network** (`tc netem`/`netshoot` removed from runtime path). |
| **ADR-0012** (Telemetry FinOps) | **Deferred** (out of scope for current architecture doc; basic OTLP `gzip` & `filter/drop_noise` active). |
| **ADR-0013** (AI Anomaly Detection & RCA) | **Deferred / Archived** to branch `archive/ai-engine` to preserve 20 GB RAM headroom. |

---

## 3. ADR Evolution Rules

1. Any change to technical architecture, platform components, or SLO parameters must be reflected in `docs/architecture/architecture.md`.
2. ADR lifecycle states: `Proposed` → `Accepted` → `Implemented` → `Verified` → `Deferred / Archived` or `Superseded`.
3. Every Kubernetes manifest under `deploy/` or infrastructure script under `infra/` must trace back to `docs/architecture/architecture.md` and `infra/versions.yaml`.
