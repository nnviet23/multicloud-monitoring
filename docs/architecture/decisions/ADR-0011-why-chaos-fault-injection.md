# ADR-0011: Why Controlled Chaos Fault Injection

## Status
Accepted

## Context
Testing the observability platform only under steady-state conditions cannot validate SLO burn-rate alerting, MTTD/MTTR, or Alertmanager/Robusta remediation workflows. We need controlled, repeatable fault injection across network, application, data, and infrastructure layers without exceeding the 20 GB RAM budget or leaving clusters in a broken state.

## Decision
We implement a **Multi-Tier Chaos Fault Injection Matrix** in `tests/chaos/` and `infra.cli wan` backed by unit tests (`tests/chaos/test_live_evaluation.py` via `make test-chaos`):
- **CHAOS-01 (Network):** Linux `tc netem` on `eth0` via `nicolaka/netshoot:v0.13` (`infra.cli wan` baseline `10ms`/`2ms`/`0.1%`, `tests/chaos/run_live.py` bounded `azure_wan_delay` / `aws_wan_delay`, automatically restoring prior `tc netem` baseline shaping on exit and via `make reset-wan`).
- **CHAOS-02 (Application):** HTTP 5xx error bursts (`http_5xx`) and `teastore-webui` outage scaling (`webui_outage`) in `aws-k3d`.
- **CHAOS-03 (Data):** MySQL `SLEEP()` lock contention (`db_lock`) against `statefulset/teastore-db` in `azure-k3d`.
- **CHAOS-04 (Infrastructure):** JVM fault agent (`tests/chaos/java/FaultAgent.java`) injecting bounded CPU saturation (`cpu` on `teastore-recommender`) and heap pressure (`memory_leak` on `teastore-persistence`), with guaranteed `/tmp/ai-chaos` cleanup in `try...finally`.
- **Scope note:** Automated closed-loop AI evaluation in `run_live.py`/`run_service_faults.py` targets the archived `ai-engine` (`ADR-0013`, branch `archive/ai-engine`); active core validation relies on Prometheus (`service/kube-prometheus-stack-prometheus`), Pyrra SLO burn rates, Grafana dashboards, and Robusta/Alertmanager routing.

## Alternatives Considered
- **Chaos Mesh / LitmusChaos:** Provides Kubernetes CRDs but consumes 400–600 MB RAM per cluster for controllers/daemonsets, exceeding local workstation budgets.
- **Ad-hoc manual fault injection:** Non-reproducible and unsuitable for quantitative MTTD/MTTR evaluation.
- **Simulated software mocks:** Fails to capture real Linux kernel network latency and container protocol behavior.

## Consequences
- **Positive:** Validates the full observability pipeline (OTel -> Thanos -> Pyrra -> Alertmanager -> Robusta -> Telegram); includes safe baseline `tc netem` restoration and `make reset-wan`.
- **Trade-offs:** `tc netem` requires Docker container network attachment (`NET_ADMIN`); running full closed-loop live chaos suites requires restoring `ai-engine` from `archive/ai-engine` or targeting Prometheus/Pyrra assertions directly.
