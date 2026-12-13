# ADR-0010: Why SPEC RG TeaStore and Locust for Benchmarking

## Status
Accepted

## Context
To quantitatively evaluate the multi-cloud observability platform and SLO burn-rate alerting, we need a realistic, peer-reviewed microservice benchmark application that supports natural compute/data partitioning across `aws-k3d` and `azure-k3d`, paired with a repeatable, code-defined workload generator that runs headless in CI/CD and local experiments.

## Decision
We adopt **SPEC RG TeaStore `1.4.1`** (`descartesresearch/teastore-*:1.4.1`, digest-pinned in `deploy/workloads/teastore/release-images/kustomization.yaml`) as the official benchmark application and **Locust `2.24.0`** (`deploy/workloads/teastore/loadgen/locustfile.py` and `tests/locust/traffic_generator.py`) as the official workload generator:
- **Multi-cluster partitioning:** Compute services (`teastore-webui`, `teastore-auth`, `teastore-recommender`, `teastore-image`, `teastore-registry`) run on `aws-k3d`; persistence (`teastore-persistence`, `teastore-db` MySQL) runs on `azure-k3d`, with `teastore` namespaces pre-created in Wave `-1`.
- **Workload modeling:** `locustfile.py` simulates e-commerce user flows (`Browse` weight 6, `Cart` weight 3, `Checkout` weight 1) targeting `http://localhost:8080/tools.descartes.teastore.webui/`, supplemented by `tests/chaos/` for controlled fault injection.
- **End-to-end tracing:** OTel Java Agent `2.34.0` injects bytecode across all six TeaStore Java services (`-Xms64m -Xmx192m`), propagating W3C `traceparent` headers across clusters from `teastore-webui` to `teastore-db`.

## Alternatives Considered
- **Google Online Boutique:** Lacks a rich relational database tier and SPEC RG academic benchmarking pedigree.
- **Spring PetClinic Microservices:** Limited e-commerce and recommendation workloads.
- **JMeter / k6:** JMeter is heavy on GUI/RAM; k6 uses JavaScript, whereas Python-based Locust integrates directly with the platform's Python CLI and chaos validation runners.

## Consequences
- **Positive:** Academically recognized benchmark; reproducible Python-defined workloads; clearly exposes cross-cluster WAN latency between compute and persistence tiers.
- **Trade-offs:** Java/Tomcat containers require ~250–350 MB RAM each (requiring careful `-Xmx`/`-Xms` tuning) and initial MySQL database seeding on cluster creation.
