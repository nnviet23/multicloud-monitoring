"""Validation tests for Phase 1-3 Platform Core (SealedSecrets, Kyverno v1.20.0, Direct Deployment)."""

from __future__ import annotations

from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_sealed_secrets_values_and_mysql_secret_wiring() -> None:
    ss_values = yaml.safe_load(
        (REPO_ROOT / "deploy/platform/security/sealed-secrets/values.yaml").read_text(encoding="utf-8")
    )
    assert ss_values["fullnameOverride"] == "sealed-secrets-controller"
    assert ss_values["image"]["tag"] == "v0.24.5"
    assert ss_values["podSecurityContext"]["enabled"] is True
    assert ss_values["containerSecurityContext"]["runAsNonRoot"] is True
    assert ss_values["containerSecurityContext"]["allowPrivilegeEscalation"] is False

    mysql_ss = yaml.safe_load(
        (REPO_ROOT / "deploy/workloads/teastore/azure-spoke/01-mysql-statefulset.yaml").read_text(encoding="utf-8")
    )
    env = mysql_ss["spec"]["template"]["spec"]["containers"][0]["env"]
    pw_env = next(e for e in env if e["name"] == "MYSQL_ROOT_PASSWORD")
    assert pw_env["valueFrom"]["secretKeyRef"] == {"name": "teastore-mysql-secret", "key": "root-password"}


def test_kyverno_values_and_cel_policies_v1() -> None:
    kyv_values = yaml.safe_load(
        (REPO_ROOT / "deploy/platform/security/kyverno/values.yaml").read_text(encoding="utf-8")
    )
    assert kyv_values["features"]["policyExceptions"]["enabled"] is True
    assert kyv_values["features"]["policyExceptions"]["namespace"] == "*"
    excluded_ns = kyv_values["config"]["webhooks"]["namespaceSelector"]["matchExpressions"][0]["values"]
    assert {"kube-system", "cert-manager"}.issubset(set(excluded_ns))
    assert "argocd" not in excluded_ns

    kyv_dir = REPO_ROOT / "deploy/policies/kyverno"
    for p in kyv_dir.glob("0*.yaml"):
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        assert doc["apiVersion"] == "policies.kyverno.io/v1", f"{p.name} must use policies.kyverno.io/v1"

    root_pol = yaml.safe_load((kyv_dir / "03-disallow-root-user.yaml").read_text(encoding="utf-8"))
    ns_expr = root_pol["spec"]["matchConditions"][0]["expression"]
    for ns in ("teastore", "monitoring", "storage"):
        assert ns in ns_expr
    assert "initContainers" in root_pol["spec"]["validations"][0]["expression"]

    # Ensure NetworkPolicies follow SRP (1 resource per file) and spokes exclude storage namespace
    for np_file in (REPO_ROOT / "deploy/policies/network").rglob("1*.yaml"):
        docs = [d for d in yaml.safe_load_all(np_file.read_text(encoding="utf-8")) if d]
        assert len(docs) == 1, f"{np_file.name} must declare exactly 1 resource (SRP)"

    spokes_kust = yaml.safe_load((REPO_ROOT / "deploy/policies/spokes/kustomization.yaml").read_text(encoding="utf-8"))
    assert "../network/hub" not in spokes_kust["resources"]

    hub_kust = yaml.safe_load((REPO_ROOT / "deploy/policies/hub/kustomization.yaml").read_text(encoding="utf-8"))
    assert "../network/hub" in hub_kust["resources"]
    import subprocess
    rendered_hub = subprocess.run(
        ["kubectl", "kustomize", str(REPO_ROOT / "deploy/policies/hub")],
        capture_output=True,
        text=True,
        check=True,
    )
    hub_docs = [d for d in yaml.safe_load_all(rendered_hub.stdout) if d]
    assert hub_docs
    assert all(d.get("metadata", {}).get("namespace") != "teastore" for d in hub_docs)
    assert any(d.get("metadata", {}).get("namespace") == "storage" for d in hub_docs)
    assert any(d.get("metadata", {}).get("namespace") == "monitoring" for d in hub_docs)


def test_direct_deploy_script_and_argocd_cleanup() -> None:
    """Verify Argo CD artifacts are removed and infra/scripts/deploy.sh covers Hub + Spoke deployment."""
    obsolete_paths = [
        REPO_ROOT / "deploy/bootstrap",
        REPO_ROOT / "deploy/platform/gitops",
        REPO_ROOT / "infra/scripts/bootstrap-argocd.sh",
        REPO_ROOT / "infra/scripts/register_argocd_spokes.py",
    ]
    for path in obsolete_paths:
        assert not path.exists(), f"Obsolete Argo CD artifact still present: {path.relative_to(REPO_ROOT)}"

    for mf in (REPO_ROOT / "deploy").rglob("*.yaml"):
        text = mf.read_text(encoding="utf-8")
        assert "argocd.argoproj.io/" not in text, f"Leftover Argo CD annotation in {mf.relative_to(REPO_ROOT)}"

    deploy_sh = (REPO_ROOT / "infra/scripts/deploy.sh").read_text(encoding="utf-8")
    assert "set -euo pipefail" in deploy_sh
    assert "kyverno" not in deploy_sh.lower().split("note:")[0]
    for expected_chart in (
        "cert-manager-v1.21.3.tgz",
        "sealed-secrets-2.14.1.tgz",
        "kube-prometheus-stack-94.4.1.tgz",
        "thanos-17.3.1.tgz",
        "loki-7.7.0.tgz",
        "tempo-1.24.4.tgz",
        "grafana-10.5.15.tgz",
        "pyrra-1.16.1.tgz",
        "alertmanager-2.5.3.tgz",
        "robusta-0.53.0.tgz",
    ):
        assert expected_chart in deploy_sh, f"deploy.sh missing {expected_chart}"

    for expected_kustomize in (
        "deploy/platform/storage/namespace",
        "deploy/platform/security/pki",
        "deploy/clusters/hub",
        "deploy/platform/storage/minio",
        "deploy/platform/telemetry/otel-collector/gateway",
        "deploy/platform/observability/grafana/datasources",
        "deploy/platform/observability/grafana/dashboards",
        "deploy/platform/observability/prometheus/rules",
        "deploy/platform/slo/pyrra/slos",
        "deploy/policies/network/hub",
        "deploy/workloads/teastore/namespace",
        "deploy/clusters/aws",
        "deploy/clusters/azure",
        "deploy/policies/network/common",
        "deploy/workloads/teastore/azure-spoke",
        "deploy/workloads/teastore/aws-spoke",
    ):
        assert expected_kustomize in deploy_sh, f"deploy.sh missing kustomize target {expected_kustomize}"
