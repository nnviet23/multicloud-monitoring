"""Consolidated domain validation tests for MinIO Storage, Workloads, NetworkPolicies & Secret Hygiene."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_minio_manifests_kyverno_compliant_and_buckets_configured() -> None:
    """Verify deploy/platform/storage/minio/ complies with Kyverno PSS, probes, resources, and bucket init Job."""
    minio_dir = REPO_ROOT / "deploy" / "platform" / "storage" / "minio"
    assert minio_dir.is_dir(), "Missing deploy/platform/storage/minio/"

    sts = yaml.safe_load((minio_dir / "04-statefulset.yaml").read_text(encoding="utf-8"))
    pod_spec = sts["spec"]["template"]["spec"]
    pod_sc = pod_spec.get("securityContext", {})
    assert pod_sc.get("runAsNonRoot") is True
    assert pod_sc.get("runAsUser") == 65532

    minio_c = next(c for c in pod_spec["containers"] if c["name"] == "minio")
    assert "@sha256:" in minio_c["image"]
    c_sc = minio_c.get("securityContext", {})
    assert c_sc.get("allowPrivilegeEscalation") is False
    assert c_sc.get("readOnlyRootFilesystem") is True
    assert "ALL" in [cap.upper() for cap in c_sc.get("capabilities", {}).get("drop", [])]
    assert minio_c["resources"]["requests"]["cpu"] and minio_c["resources"]["requests"]["memory"]
    assert minio_c["resources"]["limits"]["memory"]
    assert minio_c["readinessProbe"]["httpGet"]["path"] == "/minio/health/ready"
    assert minio_c["livenessProbe"]["httpGet"]["path"] == "/minio/health/live"

    job = yaml.safe_load((minio_dir / "07-job-init-buckets.yaml").read_text(encoding="utf-8"))
    anns = job["metadata"].get("annotations", {})
    assert not any(k.startswith("argocd.argoproj.io/") for k in anns)
    job_spec = job["spec"]["template"]["spec"]
    assert job_spec["securityContext"]["runAsNonRoot"] is True
    all_job_containers = job_spec.get("initContainers", []) + job_spec["containers"]
    for jc in all_job_containers:
        assert "@sha256:" in jc["image"]
        assert jc["securityContext"]["allowPrivilegeEscalation"] is False
        assert jc["securityContext"]["readOnlyRootFilesystem"] is True
        assert "ALL" in [cap.upper() for cap in jc["securityContext"]["capabilities"]["drop"]]
        assert jc["resources"]["requests"]["cpu"] and jc["resources"]["limits"]["memory"]

        env_names = [e["name"] for e in jc["env"]]
        assert env_names.index("MINIO_ROOT_USER") < env_names.index("MC_HOST_local")
        assert env_names.index("MINIO_ROOT_PASSWORD") < env_names.index("MC_HOST_local")
        env_map = {e["name"]: e for e in jc["env"]}
        assert env_map["MC_CONFIG_DIR"]["value"] == "/tmp/.mc"
        assert any(m["mountPath"] == "/tmp" for m in jc["volumeMounts"])

    all_args_str = " ".join(" ".join(c.get("args", [])) for c in all_job_containers)
    for bucket in ("local/thanos", "local/loki", "local/tempo", "local/raw"):
        assert bucket in all_args_str, f"Missing bucket {bucket} in init Job"

    res = subprocess.run(["kubectl", "kustomize", str(minio_dir)], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def test_network_policies_zero_trust_and_srp() -> None:
    """Verify NetworkPolicies under deploy/policies/network/{common,hub} cover teastore, monitoring, and storage."""
    common_dir = REPO_ROOT / "deploy" / "policies" / "network" / "common"
    hub_dir = REPO_ROOT / "deploy" / "policies" / "network" / "hub"

    data_dir = REPO_ROOT / "deploy" / "policies" / "network" / "azure-data"

    deny_teastore = yaml.safe_load((common_dir / "10-default-deny-teastore-networkpolicy.yaml").read_text(encoding="utf-8"))
    assert deny_teastore["metadata"]["namespace"] == "teastore"
    assert set(deny_teastore["spec"]["policyTypes"]) == {"Ingress", "Egress"}

    allow_core = yaml.safe_load((common_dir / "11-allow-core-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    egress_ports = {(p.get("protocol"), p.get("port")) for r in allow_core["spec"]["egress"] for p in r.get("ports", [])}
    assert ("UDP", 53) in egress_ports or ("TCP", 53) in egress_ports
    for port in (8080, 3306, 4317, 30080, 31111):
        assert ("TCP", port) in egress_ports

    mysql_egress_rule = next(r for r in allow_core["spec"]["egress"] if any(p.get("port") == 3306 for p in r.get("ports", [])))
    assert {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "teastore-data"}},
        "podSelector": {"matchLabels": {"app": "teastore-db"}},
    } in mysql_egress_rule["to"]
    assert not any(any(p.get("port") == 3306 for p in r.get("ports", [])) for r in allow_core["spec"]["ingress"])

    deny_data = yaml.safe_load((data_dir / "10-default-deny-teastore-data-networkpolicy.yaml").read_text(encoding="utf-8"))
    assert deny_data["metadata"]["namespace"] == "teastore-data"
    assert set(deny_data["spec"]["policyTypes"]) == {"Ingress", "Egress"}

    allow_db = yaml.safe_load((data_dir / "11-allow-teastore-db-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    assert allow_db["metadata"]["namespace"] == "teastore-data"
    mysql_rule = next(r for r in allow_db["spec"]["ingress"] if any(p.get("port") == 3306 for p in r.get("ports", [])))
    assert {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "teastore"}},
        "podSelector": {
            "matchLabels": {"app": "teastore-persistence"},
            "matchExpressions": [{"key": "quarantine", "operator": "NotIn", "values": ["true"]}],
        },
    } in mysql_rule["from"]
    assert {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "monitoring"}},
        "podSelector": {"matchLabels": {"app": "otel-collector-spoke"}},
    } in mysql_rule["from"]

    allow_mon = yaml.safe_load((common_dir / "13-allow-monitoring-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    mon_in = {p["port"] for r in allow_mon["spec"]["ingress"] for p in r.get("ports", [])}
    mon_out = {p["port"] for r in allow_mon["spec"]["egress"] for p in r.get("ports", [])}
    assert 5000 in mon_in
    assert {5000, 443, 6443, 3306, 10250}.issubset(mon_out)

    allow_storage = yaml.safe_load((hub_dir / "15-allow-storage-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    st_in = {p["port"] for r in allow_storage["spec"]["ingress"] for p in r.get("ports", [])}
    assert {9000, 9001}.issubset(st_in)


def test_teastore_workloads_and_mysql_security() -> None:
    """Verify TeaStore initContainers have explicit resources and MySQL StatefulSet enforces UID 999 without SETUID/SETGID."""
    teastore_deployments = [
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/01-registry-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/02-auth-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/03-image-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/04-recommender-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/05-webui-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/azure-spoke/02-persistence-deployment.yaml",
    ]
    for path in teastore_deployments:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        spec = doc["spec"]["template"]["spec"]
        inits = spec.get("initContainers", [])
        otel_init = next(c for c in inits if c["name"] == "opentelemetry-auto-instrumentation")
        assert otel_init["resources"]["requests"] == {"cpu": "10m", "memory": "16Mi"}
        assert otel_init["resources"]["limits"] == {"cpu": "100m", "memory": "64Mi"}
        main_c = spec["containers"][0]
        assert main_c["resources"]["limits"]["cpu"]
        assert "httpGet" in main_c["readinessProbe"]

    mysql = yaml.safe_load((REPO_ROOT / "deploy/workloads/teastore/azure-spoke-data/01-mysql-statefulset.yaml").read_text(encoding="utf-8"))
    assert mysql["metadata"]["namespace"] == "teastore-data"
    spec = mysql["spec"]["template"]["spec"]
    pod_sc = spec.get("securityContext", {})
    c = next(x for x in spec["containers"] if x["name"] == "teastore-db")
    c_sc = c.get("securityContext", {})
    assert pod_sc.get("runAsUser") == 999 or c_sc.get("runAsUser") == 999
    assert pod_sc.get("fsGroup") == 999
    assert "allowPrivilegeEscalation" in c_sc
    added_caps = [cap.upper() for cap in c_sc.get("capabilities", {}).get("add", [])]
    assert "SETUID" not in added_caps and "SETGID" not in added_caps


def test_secret_hygiene_and_env_template() -> None:
    """Verify ai-engine is archived/removed, .env.example uses placeholders, and zero plaintext Secrets exist in deploy/."""
    assert not (REPO_ROOT / "ai-engine").exists()
    assert not (REPO_ROOT / "deploy/clusters/hub/.env.example").exists()

    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for placeholder in ("CHANGE_ME_MINIO_PASSWORD", "CHANGE_ME_GRAFANA_ADMIN_PASSWORD", "CHANGE_ME_TELEGRAM_BOT_TOKEN"):
        assert placeholder in env_example

    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "infra/scripts/ci_helpers.py"), "check-secrets"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_aws_spoke_teastore_uses_service_dns() -> None:
    """Verify all 5 aws-spoke TeaStore deployments disable USE_POD_IP and register Service FQDN."""
    aws_dir = REPO_ROOT / "deploy" / "workloads" / "teastore" / "aws-spoke"
    expected = {
        "01-registry-deployment.yaml": "teastore-registry.teastore.svc.cluster.local",
        "02-auth-deployment.yaml": "teastore-auth.teastore.svc.cluster.local",
        "03-image-deployment.yaml": "teastore-image.teastore.svc.cluster.local",
        "04-recommender-deployment.yaml": "teastore-recommender.teastore.svc.cluster.local",
        "05-webui-deployment.yaml": "teastore-webui.teastore.svc.cluster.local",
    }
    for fname, fqdn in expected.items():
        doc = yaml.safe_load((aws_dir / fname).read_text(encoding="utf-8"))
        envs = {e["name"]: str(e.get("value", "")) for e in doc["spec"]["template"]["spec"]["containers"][0]["env"]}
        assert envs.get("USE_POD_IP") == "false", f"{fname}: expected USE_POD_IP='false'"
        assert envs.get("HOST_NAME") == fqdn, f"{fname}: expected HOST_NAME={fqdn!r}, got {envs.get('HOST_NAME')!r}"
        assert envs["HOST_NAME"].endswith(".teastore.svc.cluster.local")
