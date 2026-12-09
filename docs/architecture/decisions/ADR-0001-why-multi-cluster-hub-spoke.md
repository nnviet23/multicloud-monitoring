# ADR-0001: Why Multi-Cluster Hub-Spoke Topology and WAN Emulation

## Status
Accepted

## Context
Evaluating a multi-cloud observability and GitOps platform locally requires a topology that mirrors distributed cloud boundaries—separate compute, persistence, and centralized observability planes—while fitting within a developer workstation's memory budget (**20 GB RAM**).

The system spans three independent Kubernetes (`k3d` `v5.6.0` / `rancher/k3s:v1.37.2-k3s1`) clusters:
- `hub-k3d` (`local-datacenter`): Central control plane for PKI (`cert-manager`), SealedSecrets, and observability backends (Prometheus, Thanos, Loki, Tempo, MinIO, Grafana, Pyrra, Alertmanager, Robusta). *(Note: Argo CD was superseded by direct push-based delivery per `ADR-0004`, and the AI engine evaluated in `ADR-0013` is archived/deferred on `archive/ai-engine`.)*
- `aws-k3d` (`us-east-1`): Simulated AWS spoke running TeaStore compute microservices (`webui`, `auth`, `recommender`, `image`, `registry`) and Locust load generation.
- `azure-k3d` (`southeastasia`): Simulated Azure spoke running TeaStore persistence (`persistence`, `teastore-db` MySQL).

Key constraints:
- Cross-cluster L3 routing and DNS resolution must work reliably without heavy Service Mesh sidecars.
- Inter-cluster telemetry must experience realistic WAN degradation (latency, jitter, packet loss) to validate collector retries and distributed latency breakdown.

## Decision
We adopt a **3-cluster Hub-Spoke topology** on a dedicated Docker bridge network (`mc-monitoring-net`, `172.28.0.0/16`) with deterministic container IP inspection, **CoreDNS `NodeHosts`** synchronization (`infra.cli sync-hosts`) for cross-cluster DNS (`hub-gateway.hub.multicloud.local`, `thanos-query.hub.multicloud.local`, `k3d-*-serverlb`), and **Linux `tc netem`** via `nicolaka/netshoot:v0.13` (`delay 10ms 2ms loss 0.1%` on `eth0` of Spoke nodes) to emulate WAN links.

## Alternatives Considered
- **Default Docker Bridge:** Does not guarantee deterministic network isolation across clusters, breaking cross-cluster OTLP and Argo CD endpoints.
- **Multi-Cluster Service Mesh (Istio / Linkerd):** Automates cross-cluster service discovery but adds 3–4 GB RAM overhead for sidecar proxies, crowding the local workstation budget.
- **Real Cloud Clusters (EKS & AKS):** Incurs \$150–\$300/month in cloud spend and slows down rapid local iteration.

## Consequences
- **Positive:** 100% reproducible 3-cluster lab within 20 GB RAM (~6.19 GiB total Pod requests / ~12.81 GiB limits across all 3 clusters); realistic WAN impairment enables end-to-end validation of OTel retries and cross-cluster latency alerting.
- **Negative:** Requires `NET_ADMIN` container capability to apply `tc netem` rules and `infra.cli sync-hosts` to keep CoreDNS `NodeHosts` synchronized with container IPs.
