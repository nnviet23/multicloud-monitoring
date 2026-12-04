# ADR-0002: Why Kyverno for Policy-as-Code

## Status
Accepted

## Context
In a multi-cluster Kubernetes platform (`hub-k3d`, `aws-k3d`, `azure-k3d`), workload hardening (version-pinned images, CPU/memory requests and limits, non-root execution, privilege escalation denial, and health probes) must be enforced structurally rather than relying on manual review.

Constraints:
- The platform team works natively with Kubernetes YAML and CEL expressions without maintaining external policy DSL toolchains.
- Policies must validate both shift-left in CI/CD (`make validate-kustomize` and `make validate-helm` via `kyverno-cli:v1.20.0`) and live at admission time on all three `k3d` clusters.

## Decision
We deploy **Kyverno `v1.20.0`** (Helm chart `3.10.0`) at Argo CD Sync Wave `-1` on `hub-k3d`, `aws-k3d`, and `azure-k3d` (excluding `kube-system`, `argocd`, and `cert-manager` from webhooks), enforcing five CEL-native `ValidatingPolicy` (`policies.kyverno.io/v1`) rules under `deploy/policies/kyverno/`:
1. `01-disallow-latest-tag.yaml`: Requires explicit non-`:latest` tags or `@sha256:` digests on all `containers` and `initContainers`.
2. `02-require-resource-limits.yaml`: Requires `requests.cpu`, `requests.memory`, and `limits.memory` on all `containers` and `initContainers` in `teastore`, `monitoring`, and `storage`.
3. `03-disallow-root-user.yaml`: Enforces `runAsNonRoot: true` / `runAsUser > 0` across pods, `containers`, and `initContainers`.
4. `04-disallow-privilege-escalation.yaml`: Enforces `allowPrivilegeEscalation: false` on all `containers` and `initContainers`.
5. `05-require-health-probes.yaml`: Requires `readinessProbe` and `livenessProbe` on all workloads in `teastore`.

Narrowly scoped `PolicyException` (`policies.kyverno.io/v1`) manifests (`06-policy-exception-mysql.yaml`, `07-policy-exception-teastore-tomcat.yaml`) are applied only to Spokes via `deploy/policies/spokes/`, while `deploy/policies/hub/` excludes `teastore`-scoped exceptions and NetworkPolicies.

## Alternatives Considered
- **OPA / Gatekeeper (Rego):** Expressive for complex logic, but introduces Rego boilerplate compared to Kubernetes-native CEL `ValidatingPolicy`.
- **Built-in Pod Security Admission (PSA):** Enforces baseline/restricted profiles per namespace, but lacks custom image-pinning, probe enforcement, and per-workload CEL exception matching.

## Consequences
- **Positive:** Identical CEL rules run both offline in `make validate` and live in-cluster; Hub/Spoke policy overlays prevent `teastore` namespace deadlocks on Hub.
- **Negative:** Running Kyverno controllers consumes ~640Mi RAM requests per cluster and requires explicit `PolicyException` entries for legacy upstream images (`teastore-*`, `teastore-db`).
