# ADR-0002: Why Kyverno for Policy-as-Code

## Status
Accepted

## Context
In a multi-cluster Kubernetes platform (`hub-k3d`, `aws-k3d`, `azure-k3d`), workload hardening (version-pinned images, CPU/memory requests and limits, non-root execution, privilege escalation denial, and health probes) must be enforced structurally rather than relying on manual review.

Constraints:
- The platform team works natively with Kubernetes YAML and CEL expressions without maintaining external policy DSL toolchains.
- Policies must validate both shift-left in CI/CD (`make validate-kustomize` and `make validate-helm` via `kyverno-cli:v1.20.0`) and live at admission time on all three `k3d` clusters.

## Decision
We standardize on **Kyverno `v1.20.0`** (Helm chart `3.10.0`) with webhook exclusions for `kube-system` and `cert-manager` (`deploy/platform/security/kyverno/values.yaml`), enforcing five CEL-native `ValidatingPolicy` (`policies.kyverno.io/v1`) rules under `deploy/policies/kyverno/`:
1. `01-disallow-latest-tag.yaml`: Requires explicit non-`:latest` tags or `@sha256:` digests on all `containers` and `initContainers`.
2. `02-require-resource-limits.yaml`: Requires `requests.cpu`, `requests.memory`, and `limits.memory` on all `containers` and `initContainers` in `teastore`, `monitoring`, and `storage`.
3. `03-disallow-root-user.yaml`: Enforces `runAsNonRoot: true` / `runAsUser > 0` across pods, `containers`, and `initContainers`.
4. `04-disallow-privilege-escalation.yaml`: Enforces `allowPrivilegeEscalation: false` on all `containers` and `initContainers`.
5. `05-require-health-probes.yaml`: Requires `readinessProbe` and `livenessProbe` on all workloads in `teastore`.

Narrowly scoped `PolicyException` (`policies.kyverno.io/v1`) manifests (`06-policy-exception-mysql.yaml`, `07-policy-exception-teastore-tomcat.yaml`) live alongside the policies, while `deploy/policies/hub/` excludes `teastore`-scoped exceptions and NetworkPolicies.

**Local Runtime Trade-off (Shift-Left Enforcement):** Under direct `Makefile` deployment (`infra/scripts/deploy.sh`), live in-cluster Kyverno admission controllers are intentionally omitted from `hub-k3d`, `aws-k3d`, and `azure-k3d` to preserve the **20 GB RAM** workstation budget. All five CEL `ValidatingPolicy` rules and both `PolicyException` manifests remain strictly enforced offline on every PR and `make validate` run via `kyverno-cli:v1.20.0` (`make validate-kustomize` and `make validate-helm`).

## Alternatives Considered
- **OPA / Gatekeeper (Rego):** Expressive for complex logic, but introduces Rego boilerplate compared to Kubernetes-native CEL `ValidatingPolicy`.
- **Built-in Pod Security Admission (PSA):** Enforces baseline/restricted profiles per namespace, but lacks custom image-pinning, probe enforcement, and per-workload CEL exception matching.

## Consequences
- **Positive:** Identical CEL rules validate every Kustomize overlay and rendered Helm chart shift-left in `make validate` and CI; omitting live controllers in `deploy.sh` saves ~1.9 GiB of cluster memory budget across 3 local `k3d` nodes while keeping admission manifests ready for real-cloud clusters.
- **Negative:** Live admission enforcement is not active inside local `k3d` clusters unless Kyverno is explicitly installed; any manual `kubectl apply` bypassing CI/Makefile skips policy checks until `make validate` runs.
