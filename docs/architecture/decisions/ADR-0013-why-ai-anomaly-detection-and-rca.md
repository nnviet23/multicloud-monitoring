# ADR-0013: Why Closed-Loop AI Anomaly Detection and Trace RCA

## Status
Deferred / Archived (Branch: `archive/ai-engine`)

## Context
Performance degradation in multi-cloud microservices often manifests as subtle multivariate shifts across WAN latency, service logic, and database contention before static thresholds trigger. While an offline/local AI Anomaly Detection Engine (`ai-engine/` with GRU Autoencoder, TCN, Isolation Forest, `:9108` Prometheus exporter, Grafana Panel 7, `AIOpsAnomalyDetected`, and `runbook-06`) was prototyped, operating ML inference alongside 3 Kubernetes clusters, GitOps controllers, Kyverno, cert-manager, LGTM+Thanos, Pyrra, Robusta, and TeaStore puts excessive pressure on the **20 GB RAM** workstation budget and adds operational fragility.

## Decision
We have **deferred and archived `ai-engine/`** to Git branch `archive/ai-engine` (removing `ai-engine/`, `:9108` scrape config, `AIOpsAnomalyDetected`, Grafana Panel 7 AI gauges, and `runbook-06` from `main`) in order to prioritize 100% stability of the core Hub-Spoke observability, `cert-manager` PKI, GitOps, and Pyrra/Robusta SLO alerting stack within the 20 GB RAM budget. Future phases or higher-memory nodes can check out `archive/ai-engine` to re-enable closed-loop ML scoring and Tempo trace decomposition ($T_{\text{total}} = T_{\text{WAN}} + T_{\text{self}} + T_{\text{DB}}$).

## Alternatives Considered
- **Keep active `ai-engine` side-by-side on `main`:** Increases local memory pressure (~200–300 MB+ PyTorch runtime) and couples core CI/observability health checks to ML dependencies.
- **Large Transformer models (TimeGPT / PatchTST):** Require GPU compute and >5s inference latency, unsuitable for local workstation execution.
- **Delete permanently without archiving:** Loses research prototypes and trained evaluation code; archiving on a dedicated Git branch preserves full history cleanly.

## Consequences
- **Positive:** Frees local RAM and simplifies the active platform on `main`; eliminates false-alert dependencies on external `:9108` targets; keeps all `ai-engine/` research artifacts recoverable on `archive/ai-engine`.
- **Negative:** Automated ML anomaly scoring (`ai_anomaly_likelihood_percent`) and automated trace-component decomposition are inactive until `archive/ai-engine` is re-integrated in a future phase.
