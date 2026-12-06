# ADR-0003: Why Native mTLS 1.3 and Zero-Trust PKI

## Status
Accepted

## Context
Telemetry (metrics, logs, traces) traverses the emulated WAN between `aws-k3d`, `azure-k3d`, and `hub-k3d` (`hub-gateway.hub.multicloud.local:4317`). Because this traffic crosses cluster boundaries, transit must be encrypted and mutually authenticated without heavy reverse proxies (e.g., Nginx or Envoy) that consume scarce local RAM. Furthermore, GitOps repositories must never store plaintext secrets or static cluster private keys.

## Decision
We implement a three-pillar Zero-Trust security model:
1. **Centralized Internal PKI via `cert-manager` (`v1.21.3`) on `hub-k3d`:**
   - Helm chart `cert-manager` (`v1.21.3`) is deployed first in Step 1 of `infra/scripts/deploy.sh` (`make deploy`) on `hub-k3d`.
   - Declarative PKI manifests under `deploy/platform/security/pki/` are applied immediately after `cert-manager` and `sealed-secrets` stabilize:
     - `01-root-ca.yaml`: `ClusterIssuer/selfsigned-bootstrap`, `Certificate/otel-root-ca` (`cert-manager` namespace, ECDSA P-256, 10-year lifetime), and `ClusterIssuer/otel-ca-issuer`.
     - `02-otel-certificates.yaml`: Issues three leaf ECDSA P-256 certificates (`duration: 2160h` / 90 days, `renewBefore: 360h` / 15 days) in `monitoring`:
       - `hub-otel-gateway-tls` (`server auth`, `commonName` & `dnsNames` including `hub-gateway.hub.multicloud.local`, `otel-collector-hub`, `otel-collector-hub.monitoring.svc.cluster.local`, `k3d-hub-k3d-serverlb`).
       - `aws-spoke-collector-tls` and `azure-spoke-collector-tls` (`client auth`).
   - `infra.cli sync-certs` / `make sync-certs` (invoked automatically by `infra/scripts/deploy.sh`) waits for all three `Certificate` objects to reach `Ready=True`, strips cluster-specific metadata (`uid`, `resourceVersion`, `annotations`, `ownerReferences`), and distributes `aws-spoke-collector-tls` and `azure-spoke-collector-tls` (`ca.crt`, `tls.crt`, `tls.key`) into the `monitoring` namespace of `aws-k3d` and `azure-k3d`.
2. **Native mTLS 1.3 on OTLP:** Configured directly in OpenTelemetry Collector receivers/exporters (`min_version: "1.3"`, `insecure_skip_verify: false`) with mutual CA verification against `otel-root-ca`, eliminating external TLS-terminating proxies.
3. **GitOps Secret Encryption via `SOPS + age` and Bitnami `SealedSecrets` (`v0.41.2`):** Secrets are encrypted at rest in `.env.enc` (`SOPS + age`), decrypted solely in RAM by `make seal-secrets`, and sealed against ephemeral per-cluster `sealed-secrets-controller` certificates into `deploy/clusters/{hub,azure}/sealed-secrets.yaml`.

## Alternatives Considered
- **Manual OpenSSL CLI Scripts (`infra.cli certs`):** Imperative, lacks automatic renewal (`renewBefore`), and leaves static CA keys on disk.
- **HashiCorp Vault:** Comprehensive secret management, but adds ~500 MB–1 GB RAM overhead on `hub-k3d`.
- **Server-only TLS on OTLP:** Encrypts transit but cannot authenticate Spoke collector identity against the Hub gateway.

## Consequences
- **Positive:** Automated Root CA and leaf certificate lifecycle on Hub via `cert-manager`; zero plaintext secrets or static private keys in Git; minimal CPU/RAM overhead by terminating mTLS 1.3 natively in Go.
- **Negative:** Requires `make sync-certs` (automated inside `make deploy`) to propagate Hub-issued Spoke client TLS Secrets across `k3d` cluster boundaries, and requires `ServiceMonitor` CRD readiness when `cert-manager` metrics scraping is enabled.
