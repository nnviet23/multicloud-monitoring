"""Validation tests for Phase 1-3 Platform Core (SealedSecrets, Kyverno v1.20.0, Argo CD v3.6.2)."""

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
    assert {"kube-system", "argocd", "cert-manager"}.issubset(set(excluded_ns))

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


def test_argocd_values_bootstrap_sync_waves_and_spoke_rbac() -> None:
    argocd_values = yaml.safe_load(
        (REPO_ROOT / "deploy/platform/gitops/argo-cd/values.yaml").read_text(encoding="utf-8")
    )
    assert argocd_values["global"]["image"]["tag"] == "v3.6.2"
    assert argocd_values["redis"]["image"]["tag"] == "7.2.7-alpine"
    cm = argocd_values["configs"]["cm"]
    assert cm["application.resourceTrackingMethod"] == "annotation"
    assert argocd_values["configs"]["params"]["server.insecure"] is False
    assert "resource.customizations.health.argoproj.io_Application" in cm
    assert "reports.kyverno.io" in cm["resource.exclusions"]

    root_app = yaml.safe_load((REPO_ROOT / "deploy/bootstrap/root-app.yaml").read_text(encoding="utf-8"))
    assert root_app["spec"]["source"]["path"] == "deploy/bootstrap/apps"

    apps_dir = REPO_ROOT / "deploy/bootstrap/apps"
    hub_apps = [d for d in yaml.safe_load_all((apps_dir / "applications-hub-helm.yaml").read_text(encoding="utf-8")) if d]
    hub_names = {d["metadata"]["name"]: d for d in hub_apps}
    assert {
        "hub-sealed-secrets",
        "cert-manager",
        "hub-kyverno",
        "hub-pki",
        "hub-storage-namespace",
        "minio",
        "hub-policies",
        "argo-workflows",
    }.issubset(hub_names)
    assert hub_names["cert-manager"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-2"
    assert hub_names["hub-sealed-secrets"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-1"
    assert hub_names["hub-kyverno"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-1"
    assert hub_names["hub-pki"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-1"
    assert hub_names["hub-pki"]["spec"]["source"]["path"] == "deploy/platform/security/pki"
    assert hub_names["hub-storage-namespace"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-1"
    assert hub_names["hub-policies"]["spec"]["source"]["path"] == "deploy/policies/hub"
    assert hub_names["hub-k3d-secrets"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "0"
    assert hub_names["minio"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "0"
    assert hub_names["minio"]["spec"]["destination"]["namespace"] == "storage"
    assert hub_names["minio"]["spec"]["source"]["path"] == "deploy/platform/storage/minio"
    assert hub_names["thanos"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "1"

    # ApplicationSets must only be used for peer Wave 2 groups (no sync-wave on child template)
    for appset_name in ("applicationset-hub.yaml", "applicationset-spokes.yaml"):
        appset = yaml.safe_load((apps_dir / appset_name).read_text(encoding="utf-8"))
        assert appset["spec"].get("goTemplate") is True
        assert appset["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "2"
        template_ann = appset["spec"]["template"]["metadata"].get("annotations", {})
        assert "argocd.argoproj.io/sync-wave" not in template_ann
        assert appset["spec"]["template"]["spec"]["destination"].get("namespace")

    spokes_script = (REPO_ROOT / "infra/scripts/register_argocd_spokes.py").read_text(encoding="utf-8")
    assert "policies.kyverno.io" in spokes_script
    assert "bitnami.com" in spokes_script
    assert "cluster-role: spoke" in spokes_script


def test_spoke_server_url_consistency_across_registration_and_bootstrap() -> None:
    """Lock 100% serverlb:6443 URL parity between DEFAULT_SPOKES and deploy/bootstrap/apps/."""
    from infra.scripts.register_argocd_spokes import DEFAULT_SPOKES

    expected_urls = {s.name: s.server_url for s in DEFAULT_SPOKES}
    assert expected_urls == {
        "aws-k3d": "https://k3d-aws-k3d-serverlb:6443",
        "azure-k3d": "https://k3d-azure-k3d-serverlb:6443",
    }

    apps_dir = REPO_ROOT / "deploy/bootstrap/apps"
    seq_apps = [d for d in yaml.safe_load_all((apps_dir / "applications-spokes-sequential.yaml").read_text(encoding="utf-8")) if d]
    assert seq_apps
    seq_names = {d["metadata"]["name"]: d for d in seq_apps}
    assert seq_names["aws-k3d-teastore-namespace"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-1"
    assert seq_names["azure-k3d-teastore-namespace"]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "-1"
    for app in seq_apps:
        name = app["metadata"]["name"]
        server = app["spec"]["destination"]["server"]
        assert "server-0" not in server, f"{name} must use serverlb:6443, not server-0"
        if name.startswith("aws-k3d-"):
            assert server == expected_urls["aws-k3d"]
        elif name.startswith("azure-k3d-"):
            assert server == expected_urls["azure-k3d"]

    appset_spokes = yaml.safe_load((apps_dir / "applicationset-spokes.yaml").read_text(encoding="utf-8"))
    for elem in appset_spokes["spec"]["generators"][0]["list"]["elements"]:
        cluster = elem["cluster"]
        assert "server-0" not in elem["url"]
        assert elem["url"] == expected_urls[cluster]
