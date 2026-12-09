# Multi-Cloud Kubernetes Observability & GitOps-Style Platform

> End-to-end multi-cluster observability, zero-trust policy enforcement, and GitOps-ready declarative manifests with push-based local delivery simulating AWS and Azure spokes connected to a central Hub on local `k3d` clusters within a **20 GB RAM** workstation budget.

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
[![Thanos](https://img.shields.io/badge/Thanos-v0.42.0-7B42BC)](https://github.com/thanos-io/thanos)
[![Grafana Loki](https://img.shields.io/badge/Loki-3.7.11-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/loki)
[![Grafana Tempo](https://img.shields.io/badge/Tempo-2.9.0-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/tempo)
[![Grafana](https://img.shields.io/badge/Grafana-13.3.2-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/grafana)
[![Pyrra](https://img.shields.io/badge/Pyrra_SLO-v0.10.2-0EA5E9)](https://github.com/prometheus-community/pyrra)
[![Alertmanager](https://img.shields.io/badge/Alertmanager-v0.35.1-E6522C?logo=prometheus&logoColor=white)](https://github.com/prometheus/alertmanager)
[![Robusta](https://img.shields.io/badge/Robusta-0.53.0-2563EB)](https://github.com/robusta-dev/robusta)
![Telegram](https://img.shields.io/badge/Telegram-ChatOps_Alerts-26A5E4?logo=telegram&logoColor=white)

**Workloads, Chaos & CI/CD Gates**  
[![TeaStore](https://img.shields.io/badge/TeaStore-1.4.1-10B981)](https://github.com/DescartesResearch/TeaStore)
![Locust](https://img.shields.io/badge/Locust-2.24.0-16A34A)
[![Helm](https://img.shields.io/badge/Helm-v3.17.3-0F1689?logo=helm&logoColor=white)](https://github.com/helm/helm)
[![Kubeconform](https://img.shields.io/badge/Kubeconform-v0.8.0-326CE5)](https://github.com/yannh/kubeconform)
[![Trivy](https://img.shields.io/badge/Trivy-Vuln_%26_Misconfig-1904DA)](https://github.com/aquasecurity/trivy)
[![OpenSSF Scorecard](https://img.shields.io/badge/OpenSSF-Scorecard-111827)](https://github.com/ossf/scorecard)

---

## 1. System Architecture Overview

This repository implements a multi-cluster research prototype simulating AWS (`aws-k3d`, region `us-east-1`) and Azure (`azure-k3d`, region `southeastasia`) spoke clusters connected to a central control and observability hub (`hub-k3d`, region `local-datacenter`) over an isolated Docker bridge (`mc-monitoring-net`, `172.28.0.0/16`) shaped with Linux `tc netem`. Telemetry from split-tier SPEC RG TeaStore workloads is filtered and tail-sampled at Spoke OpenTelemetry Edge Collectors (20% probabilistic baseline with 100% error and high-latency preservation), streamed over mutual TLS 1.3 to `hub-gateway.hub.multicloud.local:4317`, pre-aggregated into service-graph and span metrics, stored across Prometheus/Thanos, Loki, and Tempo backed by MinIO S3 storage, and governed by Pyrra error-budget SLOs and Robusta ChatOps alerting.

```mermaid
flowchart LR
    subgraph AWS["aws-k3d Spoke (us-east-1)"]
        AWS_TS["TeaStore Frontend & Core (WebUI, Auth, Image, Recommender, Registry :30080)"]
        AWS_OTEL["OTel Edge Collector (Tail Sampling: 100% errors/slow + 20% baseline)"]
        AWS_TS -->|"OTLP gRPC :4317"| AWS_OTEL
    end

    subgraph AZURE["azure-k3d Spoke (southeastasia)"]
        AZ_TS["TeaStore Data Tier (Persistence :31111, MySQL)"]
        AZ_OTEL["OTel Edge Collector (Tail Sampling: 100% errors/slow + 20% baseline)"]
        AZ_TS -->|"OTLP gRPC :4317"| AZ_OTEL
    end

    subgraph HUB["hub-k3d Control & Observability Hub (local-datacenter)"]
        PKI["cert-manager v1.21.3 (Root CA & Leaf Certs)"]
        GW["OTel Hub Gateway (mTLS 1.3 :4317)"]
        PROM["Prometheus & Thanos"]
        LOKI["Grafana Loki"]
        TEMPO["Grafana Tempo"]
        MINIO["MinIO S3 Storage (:9000)"]
        GRAF["Grafana & Pyrra SLOs"]
        ALERT["Alertmanager & Robusta"]

        GW --> LOKI
        GW --> TEMPO
        PROM -->|"Scrape :8889"| GW
        PROM --> MINIO
        LOKI --> MINIO
        TEMPO --> MINIO
        PROM --> GRAF
        LOKI --> GRAF
        TEMPO --> GRAF
        PROM --> ALERT
    end

    AWS_TS <-->|"Cross-Cluster HTTP / NodePort (172.28.0.0/16)"| AZ_TS
    AWS_OTEL -->|"mTLS 1.3 over WAN tc/netem"| GW
    AZ_OTEL -->|"mTLS 1.3 over WAN tc/netem"| GW
    RUNNER["Self-Hosted Runner (make deploy)"] -->|"Helm + Kustomize"| HUB
    RUNNER -->|"Kustomize + SealedSecrets"| AWS
    RUNNER -->|"Kustomize + SealedSecrets"| AZURE
    ALERT -->|"ChatOps Webhook"| TG["Telegram Bot"]
```

---

## 2. Domain Architecture & Workflows

### 2.1. Cluster Infrastructure, CLI & WAN Emulation (`infra/`)

The Python Platform CLI ([`cli.py`](infra/cli.py)) wrapped by [`Makefile`](Makefile) handles deterministic multi-cluster provisioning: pre-pulling pinned images and caching 11 Helm charts plus OTel Semantic Conventions (`make setup`), creating all three `k3d` clusters on `172.28.0.0/16`, syncing CoreDNS `NodeHosts` records (`hub-gateway.hub.multicloud.local`, `thanos-query.hub.multicloud.local`, `k3d-*-serverlb`), shaping Spoke `eth0` interfaces with `tc netem` (`10ms` delay, `2ms` jitter, `0.1%` loss via `nicolaka/netshoot:v0.13`), running ordered direct Helm + Kustomize deployment with automatic Spoke mTLS Secret propagation (`make deploy` -> [`deploy.sh`](infra/scripts/deploy.sh) -> `make sync-certs`), and sealing runtime secrets from `.env.enc` in RAM (`make seal-secrets`).

```mermaid
flowchart LR
    ENV[".env.enc (SOPS + age)"] -->|"In-Memory Decrypt"| SEAL["make seal-secrets"]
    SETUP["make setup (Images, 11 Charts, SemConv)"] --> INFRA["make infra (up, sync-hosts, wan, preload-images)"]
    INFRA --> DEPLOY["make deploy (deploy.sh + sync-certs)"]
    DEPLOY -.->|"Standalone Re-Sync"| SYNC["make sync-certs (Spoke mTLS Secrets)"]
    DEPLOY --> SEAL
    SEAL --> READY["All 3 Clusters Deployed & Healthy"]
```

### 2.2. Direct Multi-Cluster Delivery (`Makefile`, `infra/scripts/deploy.sh`, `.github/workflows/deploy-local.yml`)

Platform delivery runs directly via [`deploy.sh`](infra/scripts/deploy.sh) (`make deploy`) locally or through the `self-hosted` runner workflow ([`deploy-local.yml`](.github/workflows/deploy-local.yml)), eliminating Argo CD controller RAM overhead while preserving strict dependency ordering:

```mermaid
flowchart LR
    S1["Step 1: Hub Core & PKI (cert-manager, sealed-secrets, PKI, sync-certs, Hub SealedSecrets)"] --> S2["Step 2: Hub Storage & Observability (MinIO + init-buckets, Prometheus, Thanos, Loki, Tempo, Grafana, Pyrra, Alertmanager, Robusta)"]
    S2 --> S3["Step 3: Hub Gateway, Configs & NetworkPolicies (OTel Gateway, Dashboards, Rules, Pyrra SLOs)"]
    S3 --> S4["Step 4: Spokes (aws-k3d & azure-k3d OTel Edge, Azure SealedSecrets, NetworkPolicies, TeaStore Data & Compute)"]
```

### 2.3. Zero-Trust Security, PKI & Policy-as-Code (`deploy/platform/security/`, `deploy/policies/`)

Zero-Trust enforcement combines in-cluster PKI, admission control, encrypted GitOps secrets, and default-deny networking:
* **Automated mTLS 1.3 PKI:** `cert-manager` on `hub-k3d` issues an ECDSA P-256 Root CA ([`01-root-ca.yaml`](deploy/platform/security/pki/01-root-ca.yaml)) and three 90-day leaf certificates ([`02-otel-certificates.yaml`](deploy/platform/security/pki/02-otel-certificates.yaml)): `hub-otel-gateway-tls` (including `hub-gateway.hub.multicloud.local`), `aws-spoke-collector-tls`, and `azure-spoke-collector-tls`. `infra.cli sync-certs` waits for `Ready=True`, strips cluster metadata, and copies client TLS Secrets to `monitoring` on both Spokes.
* **Kyverno CEL & NetworkPolicies:** Five `ValidatingPolicy` (`policies.kyverno.io/v1`) rules enforce image pinning, CPU/memory requests & memory limits, non-root execution, `allowPrivilegeEscalation: false`, and health probes offline in `make validate` / CI (`kyverno-cli:v1.20.0`), paired with default-deny and least-privilege `NetworkPolicy` overlays ([`network/common`](deploy/policies/network/common/kustomization.yaml) and [`network/hub`](deploy/policies/network/hub/kustomization.yaml)) applied in-cluster. (Live Kyverno controllers are intentionally omitted from `deploy.sh` to preserve the 20 GB RAM workstation budget.)

```mermaid
sequenceDiagram
    participant CM as cert-manager (Hub)
    participant HUB_SEC as Hub monitoring Secrets
    participant CLI as infra.cli sync-certs
    participant SPOKE as AWS & Azure Spokes
    participant EDGE as OTel Edge Collector
    participant GW as OTel Hub Gateway

    CM->>CM: Bootstrap selfsigned-bootstrap & otel-root-ca
    CM->>HUB_SEC: Issue hub-otel-gateway-tls (server auth)
    CM->>HUB_SEC: Issue aws-spoke-collector-tls & azure-spoke-collector-tls (client auth)
    CLI->>HUB_SEC: Wait Certificate Ready=True & read ca.crt, tls.crt, tls.key
    CLI->>SPOKE: Strip cluster metadata & apply client TLS Secrets to monitoring
    EDGE->>GW: TLS 1.3 Handshake (SNI hub-gateway.hub.multicloud.local)
    GW-->>EDGE: Verify Client Cert against otel-root-ca
    EDGE->>GW: Stream OTLP gRPC (Traces, Metrics, Logs)
```

### 2.4. Telemetry Pipeline & Object Storage (`deploy/platform/telemetry/`, `deploy/platform/storage/`)

All six TeaStore Java microservices inject the OTel Java Agent `2.34.0` (`-Xms64m -Xmx192m`) via `initContainer` and send telemetry to local Spoke OTel Edge Collectors ([`02-configmap.yaml`](deploy/platform/telemetry/otel-collector/edge/02-configmap.yaml)). Spokes drop noisy `/isready`, `/finished`, and `/status` probes (`filter/drop_noise`), retain `100%` of errors and traces `>=1500ms` alongside a `20%` baseline (`tail_sampling`), and stream `gzip`-compressed OTLP/gRPC over mTLS 1.3. On `hub-k3d`, the Central Gateway ([`03-configmap.yaml`](deploy/platform/telemetry/otel-collector/gateway/03-configmap.yaml)) normalizes attributes to OTel SemConv `v1.45.0`, builds cross-cluster `servicegraph` and `spanmetrics` on `100%` of the Edge-sampled trace stream (no secondary Hub tail-sampling; Pyrra SLOs rely on Prometheus application/HTTP metrics for unbiased RPS and error rates) on `:8889` for Prometheus scraping, writes traces to Tempo (`:4317`, `24h` retention + `local-blocks` remote-write to Prometheus), and exports logs to Loki (`:3100/otlp`, `168h` Schema v13). MinIO (`cgr.dev/chainguard/minio`) hosts 7 buckets (`thanos`, `loki`, `loki-chunks`, `loki-ruler`, `loki-admin`, `tempo`, `raw`) initialized by Job [`07-job-init-buckets.yaml`](deploy/platform/storage/minio/07-job-init-buckets.yaml).

```mermaid
flowchart LR
    JAVA["TeaStore Pods (OTel Java Agent 2.34.0)"] --> EDGE["OTel Edge Collector (Spokes)"]
    LOGS["/var/log/pods & kubeletstats"] --> EDGE
    MYSQL["MySQL Receiver (azure-k3d)"] --> EDGE
    EDGE -->|"OTLP/gRPC mTLS 1.3 :4317"| GW["OTel Hub Gateway"]
    GW -->|"Traces (Tail Sampled)"| TEMPO["Tempo (:4317)"]
    PROM["Prometheus"] -->|"Scrape :8889 (ServiceGraph & SpanMetrics)"| GW
    TEMPO -.->|"Remote Write local-blocks (:9090)"| PROM
    GW -->|"Normalized Logs"| LOKI["Loki (:3100/otlp)"]
    PROM -->|"Thanos Sidecar"| MINIO["MinIO S3 (:9000)"]
    TEMPO -->|"vParquet4 Blocks"| MINIO
    LOKI -->|"Schema v13 Chunks"| MINIO
```

### 2.5. Observability, SLOs & ChatOps Alerting (`deploy/platform/observability/`, `slo/`, `alerting/`)

Thanos Query (`:9090`) federates live `24h` Prometheus TSDB series with compacted MinIO historical blocks (`7d` raw, `30d` 5m after `40h`, `90d` 1h after `10d`), paired in Grafana (`13.3.2`) with Loki (`:3100`) and Tempo (`:3200`) across 8 OTel-native dashboards. Pyrra (`v0.10.2`, [`teastore-slos.yaml`](deploy/platform/slo/pyrra/slos/teastore-slos.yaml)) compiles `ServiceLevelObjective` CRDs into multi-window multi-burn-rate `PrometheusRule` alerts, Alertmanager (`v0.35.1` with `utf8-strict-mode`) groups and inhibits cascading alerts before calling Robusta Runner (`:80 -> :5000`), and Robusta enriches incidents with Thanos graphs, pod logs, and `http://localhost:3000` Grafana deep links (accessible from the local k3d host) for Telegram ChatOps—plus optional PR dispatch to [`auto-remediate.yml`](.github/workflows/auto-remediate.yml) for `OOMKilled` limits up to `2048Mi`.

```mermaid
flowchart LR
    THANOS["Thanos Query (:9090)"] --> GRAF["Grafana (8 Dashboards)"]
    LOKI["Loki (:3100)"] --> GRAF
    TEMPO["Tempo (:3200)"] --> GRAF
    PROM["Prometheus Rules & Pyrra SLOs"] --> AM["Alertmanager (:9093)"]
    AM -->|"Inhibit & Group Alerts"| ROB["Robusta Runner (:80 -> :5000)"]
    ROB -->|"Enriched Diagnostics & Deep Links"| TG["Telegram Channel"]
    ROB -->|"OOMKilled Dispatch"| PR["GitHub auto-remediate.yml PR"]
```

### 2.6. Multi-Cluster TeaStore Workloads & Chaos Engineering (`deploy/workloads/`, `tests/chaos/`)

TeaStore (`1.4.1`) spans both simulated clouds: `teastore-webui`, `teastore-auth`, `teastore-recommender`, `teastore-image`, and `teastore-registry` (exposed via NodePort `:30080`) run on `aws-k3d`, while `teastore-persistence` (NodePort `:31111`) and `teastore-db` MySQL run on `azure-k3d`. `aws-k3d` services call `teastore-registry:8080` inside the cluster, `teastore-persistence` registers across clusters via `k3d-aws-k3d-server-0:30080`, and `webui`/`auth`/`recommender` invoke `k3d-azure-k3d-serverlb:31111` across the emulated WAN while Locust (`:8080`) drives realistic browse/cart/checkout traffic.

```mermaid
flowchart LR
    LOCUST["Locust CLI / Host (:8080)"] -->|"HTTP"| WEBUI["teastore-webui (aws-k3d)"]
    WEBUI --> AUTH["teastore-auth (aws-k3d)"]
    WEBUI --> REC["teastore-recommender (aws-k3d)"]
    WEBUI --> IMG["teastore-image (aws-k3d)"]
    WEBUI <-->|"ClusterIP :8080"| REG["teastore-registry (aws-k3d, NodePort :30080)"]
    AUTH -->|"Cross-Cluster NodePort :31111"| PERS["teastore-persistence (azure-k3d)"]
    REC -->|"Cross-Cluster NodePort :31111"| PERS
    WEBUI -->|"Cross-Cluster NodePort :31111"| PERS
    PERS <-->|"Register via server-0:30080"| REG
    PERS -->|"TCP :3306"| DB["teastore-db MySQL (azure-k3d)"]
```

### 2.7. Offline & CI/CD Validation Gates (`Makefile`, `.github/workflows/`)

Local `make validate` mirrors all four jobs of [`.github/workflows/ci.yml`](.github/workflows/ci.yml): YAML linting and anti-plaintext-secret verification, Trivy (`vuln,secret,misconfig`) + Zizmor workflow static analysis, pytest + chaos evaluation unit tests + OTel pipeline/Weaver schema validation, strict Kubernetes `1.37.2` Kubeconform across all 17 Kustomize targets and 11 cached Helm charts, offline Kyverno `ValidatingPolicy` evaluation, and `promtool`/`amtool` rule verification.

```mermaid
flowchart LR
    DEV["Developer / PR"] --> LINT["YAML Lint & Secret Hygiene"]
    LINT --> SEC["Trivy (Vuln, Secret, Misconfig) & Zizmor"]
    SEC --> PY["Pytest, Chaos Unit Tests & OTel Weaver"]
    PY --> K8S["Kustomize (17 Targets), 11 Helm Charts, Kubeconform 1.37.2 & Kyverno CEL"]
    K8S --> RULES["Promtool & Amtool Rule Checks"]
    RULES --> PASS["Merge Ready"]
```

---

## 3. Pinned Technology & Version Matrix

All tags, Helm chart revisions, and SHA-256 digests below are synchronized with [`infra/README.md`](infra/README.md), [`cli.py`](infra/cli.py), [`Makefile`](Makefile), and [`deploy.sh`](infra/scripts/deploy.sh); floating `:latest` tags are disallowed.

| Domain | Component | Pinned Version / Image / Chart | Cluster / Namespace |
|---|---|---|---|
| **Runtime & Host** | Ubuntu Linux / Docker Engine / Desktop | `26.04 LTS` / `29.8.2` / `v4.95.0` | Workstation Host |
| **Runtime & Host** | k3s (Kubernetes) & k3d | `rancher/k3s:v1.37.2-k3s1` (`v1.37.2+k3s1`) / `k3d v5.6.0` | `hub-k3d`, `aws-k3d`, `azure-k3d` |
| **Network Emulation** | WAN Emulator (`tc/netem`) | `nicolaka/netshoot:v0.13` | `aws-k3d`, `azure-k3d` (`eth0` sidecar) |
| **Security & PKI** | cert-manager | `quay.io/jetstack/cert-manager-{controller,webhook,cainjector}:v1.21.3` (chart `v1.21.3`) | `hub-k3d` / `cert-manager` |
| **Security & PKI** | Bitnami Sealed Secrets | `bitnami/sealed-secrets-controller:0.41.2` (chart `2.22.0`) | `hub-k3d`, `azure-k3d` / `kube-system` |
| **Security & Policy** | Kyverno & Kyverno CLI | `ghcr.io/kyverno/*:v1.20.0` (chart `3.10.0`), `kyverno-cli:v1.20.0` | Shift-left CI / `make validate` |
| **Object Storage** | MinIO Server (`Chainguard`) | `cgr.dev/chainguard/minio@sha256:37919418497f2f8ac6ef5c18760fcd01d1c8f2d17d36723fae0cb2fae67d8093` | `hub-k3d` / `storage` |
| **Object Storage** | MinIO Client (`mc`, `Chainguard`) | `cgr.dev/chainguard/minio-client@sha256:7ef91570af4952075a0443f8f936a6e4360066a78f022ab12b4d27a2004bb44b` | `hub-k3d` / `storage` (Job) |
| **Telemetry** | OpenTelemetry Collector Contrib | `otel/opentelemetry-collector-contrib:0.166.0` | All 3 clusters / `monitoring` |
| **Telemetry** | OpenTelemetry Java Agent | `ghcr.io/open-telemetry/opentelemetry-operator/autoinstrumentation-java:2.34.0` | `aws-k3d`, `azure-k3d` / `teastore` |
| **Telemetry** | OTel Weaver & SemConv | `otel/weaver:v0.28.0` / Schema `v1.45.0` | CI & [`schemas/`](schemas/) |
| **Observability** | Prometheus (`kube-prometheus-stack`) | `prom/prometheus:v3.16.0` (chart `94.4.1`) | `hub-k3d` / `monitoring` |
| **Observability** | Thanos | `quay.io/thanos/thanos:v0.42.0` (chart `17.3.1`) | `hub-k3d` / `monitoring` |
| **Observability** | Grafana Loki | `grafana/loki:3.7.11` (chart `7.7.0`) | `hub-k3d` / `monitoring` |
| **Observability** | Grafana Tempo | `grafana/tempo:2.9.0` (chart `1.24.4`) | `hub-k3d` / `monitoring` |
| **Observability** | Grafana + K8s Sidecar | `grafana/grafana:13.3.2` + `kiwigrid/k8s-sidecar:2.14.3` (chart `10.5.15`) | `hub-k3d` / `monitoring` |
| **SLO & Alerting** | Pyrra SLO Operator | `ghcr.io/pyrra-dev/pyrra:v0.10.2` (chart `1.16.1`) | `hub-k3d` / `monitoring` |
| **SLO & Alerting** | Alertmanager | `prom/alertmanager:v0.35.1` (chart `2.5.3`) | `hub-k3d` / `monitoring` |
| **SLO & Alerting** | Robusta Runner & Forwarder | `robustadev/robusta-runner:0.53.0`, `robustadev/kubewatch:v2.16.1` (chart `0.53.0`) | `hub-k3d` / `monitoring` |
| **Benchmark** | SPEC RG TeaStore & MySQL DB | `descartesresearch/teastore-{webui,registry,auth,image,recommender,persistence,db}:1.4.1` | `aws-k3d`, `azure-k3d` / `teastore` |
| **Load & Validation** | Locust | `locustio/locust:2.24.0` | Host / Loadgen (`teastore`) |
| **CI Tooling** | Helm / Kustomize / Kubeconform / Trivy / Zizmor | `3.17.3` / `v5.3.0` / `v0.8.0` / `0.76.2` / `1.22.0` | `Makefile` & `.github/workflows/` |

---

## 4. Repository Structure

```text
.
├── .github/workflows/       # CI gates (ci.yml), self-hosted deploy (deploy-local.yml), Scorecard & OOMKilled auto-remediate
├── deploy/
│   ├── clusters/            # Cluster-specific overlays & SealedSecrets (hub, aws, azure)
│   ├── platform/            # Security (PKI, Kyverno, SealedSecrets), Storage, Telemetry, Observability, SLO, Alerting
│   ├── policies/            # Kyverno ValidatingPolicies, PolicyExceptions, Hub overlay & Zero-Trust NetworkPolicies
│   └── workloads/           # TeaStore manifests (namespace, aws-spoke, azure-spoke, release-images) & Locust loadgen
├── docs/                    # Architecture Decision Records (ADRs) & Operational Runbooks
├── infra/                   # Python CLI (`infra.cli`) & `deploy.sh` for k3d lifecycle, direct deploy, SOPS/SealedSecrets, PKI sync & WAN tc/netem
├── schemas/                 # OTel Weaver schema registry & SemConv v1.45.0 policies
├── tests/                   # Pytest validation suite (`tests/scripts/`) & Chaos engineering (`tests/chaos/`)
├── .sops.yaml               # SOPS encryption rule binding `.env.enc` to age public key
├── .trivyignore.yaml        # Narrowly scoped Trivy misconfiguration exceptions
├── .yamllint.yaml           # YAML linting profile for .github and deploy
└── Makefile                 # Unified entrypoint for setup, provisioning, UI access, validation & teardown
```

---

## 5. Prerequisites & Resource Budget

* **Hardware:** Workstation with **20 GB RAM** (`>= 4` vCPU and `>= 30 GB` free disk space recommended).
* **Required CLI Tools:** `Docker` (`29.8.2`), `k3d` (`v5.6.0`), `kubectl` (`v1.37.2`), `helm` (`v3.17.3`), `sops`, `age`, `kubeseal`, and `Python 3.12+` (with `.venv` or `requirements-dev.txt`).

### Cluster Resource Allocation

Summed directly from rendered Helm templates and Kustomize manifests under [`deploy/`](deploy/) (note: `otel-collector-hub` sets `limits.cpu: 1000m` and `otel-collector-spoke` sets `limits.cpu: 500m` to prevent CPU starvation on `k3s`/Prometheus during load spikes):

| Cluster | Primary Workloads | CPU Requests / Limits | Memory Requests / Limits |
|---|---|---|---|
| `hub-k3d` | cert-manager, SealedSecrets, MinIO, OTel Gateway, Prometheus, Thanos, Loki, Tempo, Grafana, Pyrra, Alertmanager, Robusta | `1550m` / `8200m` | `3712Mi` / `8256Mi` |
| `aws-k3d` | OTel Edge Collector, TeaStore (`webui`, `auth`, `image`, `recommender`, `registry`) | `300m` / `2700m` | `1856Mi` / `3072Mi` |
| `azure-k3d` | SealedSecrets, OTel Edge Collector, TeaStore (`persistence`, `teastore-db` MySQL) | `200m` / `1400m` | `768Mi` / `1792Mi` |
| **Total (3 Clusters)** | **Full Multi-Cloud Prototype Stack** | **`2050m` Req / `12300m` Lim** | **`6336Mi` (~6.19 GiB) Req / `13120Mi` (~12.81 GiB) Lim** |

---

## 6. Quickstart Deployment

### 6.1. Configure Encrypted Secrets & Pre-pull Images

Create `.env` from `.env.example`, configure your Telegram/MinIO/Grafana credentials and `age` public key in [`.sops.yaml`](.sops.yaml), encrypt into `.env.enc`, remove plaintext `.env`, and run `make setup`:

```bash
cp .env.example .env
# Edit .env and update .sops.yaml with your age public key, then encrypt:
sops -e .env > .env.enc && rm .env

make setup
```

### 6.2. Provision Multi-Cluster Infrastructure & WAN Shaping

Provision `hub-k3d`, `aws-k3d`, and `azure-k3d`, synchronize CoreDNS `NodeHosts`, apply Spoke `tc netem` WAN parameters, and preload cached Docker images:

```bash
make infra
```

### 6.3. Deploy Platform, Sync mTLS Certificates & Seal Secrets

Run direct multi-cluster deployment via [`deploy.sh`](infra/scripts/deploy.sh) (which installs `cert-manager`, `sealed-secrets`, distributes Spoke mTLS Secrets via `infra.cli sync-certs`, installs all Hub observability charts, and deploys OTel Edge Collectors + TeaStore workloads across both Spokes), if clusters were recreated (generating new SealedSecrets controller keys), re-seal `.env.enc` with `make seal-secrets` (or run `AUTO_RESEAL=true make deploy`), otherwise `deploy.sh` exits when SealedSecrets fail to decrypt:

```bash
make deploy
make seal-secrets  # Required after cluster recreation (new SealedSecrets keys); or run AUTO_RESEAL=true make deploy
```

You can run `make sync-certs` standalone anytime to re-synchronize `aws-spoke-collector-tls` and `azure-spoke-collector-tls` after certificate renewal, or `make reset-wan` to reapply baseline `tc netem` shaping.

### 6.4. Verify Cluster & Application Health

```bash
make status
```

---

## 7. Local UI Access & Dashboards (`make ui`)

All platform UI services use Kubernetes `type: LoadBalancer` bound directly to `localhost` through `k3d` LoadBalancer port mappings (no `kubectl port-forward` required). Run `make ui` at any time to print the active URLs:

| Service | Local URL | Cluster / Port Binding | Purpose |
|---|---|---|---|
| **Grafana** | `http://localhost:3000` | `hub-k3d` (`3000:3000`) | Explore 8 provisioned OTel-native dashboards, logs, traces, and Pyrra SLOs |
| **MinIO Console** | `http://localhost:9001` | `hub-k3d` (`9001:9001`) | Manage S3 object storage buckets (S3 API exposed on `http://localhost:9000`) |
| **Thanos Query** | `http://localhost:9090` | `hub-k3d` (`9090:9090`) | Unified cross-cluster PromQL queries and alert evaluation |
| **Pyrra SLOs** | `http://localhost:9099` | `hub-k3d` (`9099:9099`) | Inspect multi-window error budgets and SLO burn rates |
| **TeaStore WebUI** | `http://localhost:8080/tools.descartes.teastore.webui/` | `aws-k3d` (`8080:8080`) | E-commerce storefront UI running on `aws-k3d` |

### Provisioned Grafana Dashboards

Grafana auto-loads **8 standardized dashboards** from [`deploy/platform/observability/grafana/dashboards/`](deploy/platform/observability/grafana/dashboards/) via `k8s-sidecar`:

1. [`01-overview.json`](deploy/platform/observability/grafana/dashboards/01-overview.json) — `01 - Platform Overview & Golden Signals`
2. [`02-topology.json`](deploy/platform/observability/grafana/dashboards/02-topology.json) — `02 - Cross-Cluster Topology & Service Graph`
3. [`03-slos.json`](deploy/platform/observability/grafana/dashboards/03-slos.json) — `03 - SLO Governance — Portfolio List`
4. [`04-slo-detail.json`](deploy/platform/observability/grafana/dashboards/04-slo-detail.json) — `04 - SLO Governance — Detail & Burn Rate`
5. [`05-metrics.json`](deploy/platform/observability/grafana/dashboards/05-metrics.json) — `05 - Infrastructure & Runtime Metrics`
6. [`06-events.json`](deploy/platform/observability/grafana/dashboards/06-events.json) — `06 - Logs, Traces & Incident Events`
7. [`07-network.json`](deploy/platform/observability/grafana/dashboards/07-network.json) — `07 - WAN & Cross-Cluster Network`
8. [`08-database.json`](deploy/platform/observability/grafana/dashboards/08-database.json) — `08 - Database & Persistence Layer`

---

## 8. Load Testing & Chaos Engineering

* **Locust Load Generation:** With `k3d` `LoadBalancer` port bindings active (run `make ui` to display URLs), generate realistic e-commerce workloads (`Browse` weight 6, `Cart` weight 3, `Checkout` weight 1) using [`locustfile.py`](deploy/workloads/teastore/loadgen/locustfile.py) or [`traffic_generator.py`](tests/locust/traffic_generator.py):

  ```bash
  locust -f deploy/workloads/teastore/loadgen/locustfile.py \
    --host http://localhost:8080/tools.descartes.teastore.webui/ \
    --headless -u 30 -r 5 -t 5m
  ```

* **WAN Fault Injection ([`run_live.py`](tests/chaos/run_live.py)):** Injects bounded `tc/netem` latency (`azure_wan_delay` 180ms, `aws_wan_delay` 200ms) using `nicolaka/netshoot:v0.13` with an automatic `EXIT` watchdog and baseline `tc netem` restoration.
* **Service & Database Fault Injection ([`run_service_faults.py`](tests/chaos/run_service_faults.py)):** Injects bounded JVM CPU saturation (`cpu`), heap allocation pressure (`memory_leak`) via [`FaultAgent.java`](tests/chaos/java/FaultAgent.java), HTTP 5xx bursts (`http_5xx`), `teastore-webui` outage scaling (`webui_outage`), and MySQL `SLEEP()` lock contention (`db_lock`) with `try...finally` cleanup of pods and `/tmp/ai-chaos`.
* **Chaos Unit Verification (`make test-chaos`):** Runs [`test_live_evaluation.py`](tests/chaos/test_live_evaluation.py) offline to validate phase scoring windows and baseline qdisc recovery. *(Note: automated AI-detector loops inside `run_live.py` and `run_service_faults.py` target the archived engine on branch `archive/ai-engine` per `ADR-0013`.)*

---

## 9. Validation, Security Gates & CI/CD

Run full local-to-CI parity validation before merging:

```bash
make validate           # Runs test-scripts, test-chaos, lint-yaml, validate-secrets, validate-kustomize, validate-helm, validate-rules & validate-security
make validate-security  # Standalone Trivy (vuln, secret, misconfig) and Zizmor GitHub Actions lint
```

### GitHub Actions Workflows

* **[`ci.yml`](.github/workflows/ci.yml):** Enforces four parallel jobs on `push` / `pull_request` using SHA-pinned actions on `ubuntu-24.04`:
  1. `lint-and-security`: `yamllint`, anti-plaintext-secret check ([`ci_helpers.py`](infra/scripts/ci_helpers.py)), Trivy FS scan (`vuln,secret,misconfig`), and Zizmor.
  2. `python-tests-and-otel`: `pytest tests/scripts/`, `unittest tests/chaos/test_live_evaluation.py`, [`validate_otel_rules.py`](tests/scripts/validate_otel_rules.py), and OTel Weaver schema validation (`otel/weaver:v0.28.0`).
  3. `kustomize-and-rules`: Kustomize render across 17 targets, strict Kubeconform (`v1.37.2`), offline Kyverno CEL policy checks, `promtool check rules`, and `amtool check-config --enable-feature="utf8-strict-mode"`.
  4. `helm-validation`: `helm lint`, `helm template`, Kubeconform, and offline Kyverno checks across all 11 pinned Helm charts.
* **[`deploy-local.yml`](.github/workflows/deploy-local.yml):** Triggers on `push` to `main` / `feat/architecture-v2-gitops` and `workflow_dispatch` using a `self-hosted` runner with a `concurrency` lock, caching `.venv` + `.cache/charts` before executing `make deploy`.
* **[`scorecard.yml`](.github/workflows/scorecard.yml):** Runs OpenSSF Scorecard supply-chain security checks via `workflow_dispatch`.
* **[`auto-remediate.yml`](.github/workflows/auto-remediate.yml):** Guardrailed `repository_dispatch` (`k8s-incident`) workflow triggered for `OOMKilled` incidents; validates DNS-1123 cluster/namespace inputs, raises `limits.memory` safely up to a hard `2048Mi` ceiling via `pyyaml`, verifies `make validate-kustomize`, and opens a PR for human review.

---

## 10. Architecture Decision Records (ADRs) & Runbooks

### Architecture Decision Records

| ADR | Decision Title | Status |
|---|---|---|
| [`ADR-0001`](docs/architecture/decisions/ADR-0001-why-multi-cluster-hub-spoke.md) | Why Multi-Cluster Hub-Spoke Topology and WAN Emulation | `Accepted` |
| [`ADR-0002`](docs/architecture/decisions/ADR-0002-why-kyverno.md) | Why Kyverno for Policy-as-Code | `Accepted` |
| [`ADR-0003`](docs/architecture/decisions/ADR-0003-why-mtls-zero-trust-pki.md) | Why Native mTLS 1.3 and Zero-Trust PKI | `Accepted` |
| [`ADR-0004`](docs/architecture/decisions/ADR-0004-why-argocd-and-applicationsets.md) | Direct Makefile & GitHub Actions Delivery (Superseding Argo CD) | `Superseded` |
| [`ADR-0005`](docs/architecture/decisions/ADR-0005-why-folder-over-branch-and-kustomize.md) | Why Folder-Over-Branch and Kustomize | `Accepted` |
| [`ADR-0006`](docs/architecture/decisions/ADR-0006-why-pyrra-and-robusta.md) | Why Pyrra and Robusta for SLOs and Smart Alerting | `Accepted` |
| [`ADR-0007`](docs/architecture/decisions/ADR-0007-why-opentelemetry-and-hub-spoke-pipeline.md) | Why OpenTelemetry and a Hub-Spoke Collector Pipeline | `Accepted` |
| [`ADR-0008`](docs/architecture/decisions/ADR-0008-why-thanos-loki-tempo.md) | Why Thanos, Loki, and Tempo for Observability Storage | `Accepted` |
| [`ADR-0009`](docs/architecture/decisions/ADR-0009-why-minio-object-storage.md) | Why MinIO for S3-Compatible Object Storage | `Accepted` |
| [`ADR-0010`](docs/architecture/decisions/ADR-0010-why-teastore-and-locust.md) | Why SPEC RG TeaStore and Locust for Benchmarking | `Accepted` |
| [`ADR-0011`](docs/architecture/decisions/ADR-0011-why-chaos-fault-injection.md) | Why Controlled Chaos Fault Injection | `Accepted` |
| [`ADR-0012`](docs/architecture/decisions/ADR-0012-why-telemetry-finops.md) | Why Multi-Cloud Telemetry FinOps Governance | `Accepted` |
| [`ADR-0013`](docs/architecture/decisions/ADR-0013-why-ai-anomaly-detection-and-rca.md) | Why Closed-Loop AI Anomaly Detection and Trace RCA | `Deferred / Archived (archive/ai-engine)` |

### Operational Runbooks

Index and severity routing matrix in [`docs/runbooks/README.md`](docs/runbooks/README.md):

| Runbook | Scope / Trigger | Link |
|---|---|---|
| `RB-01` | `CrossCloudWANLatencyDegraded` / `WANLatencyHigh` | [`runbook-01-spoke-wan-latency-high.md`](docs/runbooks/runbook-01-spoke-wan-latency-high.md) |
| `RB-02` | `CrossClusterTraceBroken` / `mTLSHandshakeFailed` | [`runbook-02-cross-cluster-trace-broken.md`](docs/runbooks/runbook-02-cross-cluster-trace-broken.md) |
| `RB-03` | `ThanosCompactHalted` / `ThanosStorageFailure` | [`runbook-03-thanos-compact-halted.md`](docs/runbooks/runbook-03-thanos-compact-halted.md) |
| `RB-04` | `PrometheusScrapeFailed` / `SpokeClusterHeartbeatAbsent` | [`runbook-04-prometheus-scrape-failed.md`](docs/runbooks/runbook-04-prometheus-scrape-failed.md) |
| `RB-05` | `OtelCollectorMemoryHigh` / `MemoryLimiterTriggered` | [`runbook-05-otel-collector-memory-pressure.md`](docs/runbooks/runbook-05-otel-collector-memory-pressure.md) |
| `RB-07` | `TeaStoreDatabaseLatencyHigh` / `MicroserviceHighErrorRate` | [`runbook-07-teastore-database-latency.md`](docs/runbooks/runbook-07-teastore-database-latency.md) |

---

## 11. Teardown & Cleanup

```bash
make teardown   # Destroy k3d clusters, mc-monitoring-net, volumes, and ephemeral certs
make clean      # Remove local Python caches and .out/ build artifacts
make purge-all  # Deep clean: teardown + remove all project container images from Docker host
```
