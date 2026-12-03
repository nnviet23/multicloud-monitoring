"""Consolidated domain validation tests for MinIO Storage, Workloads, NetworkPolicies, AI Engine & Secret Hygiene."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_minio_manifests_kyverno_compliant_and_buckets_configured() -> None:
    """Verify deploy/platform/storage/minio/ complies with Kyverno PSS, probes, resources, and PostSync bucket Job."""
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
    assert anns.get("argocd.argoproj.io/hook") == "PostSync"
    assert anns.get("argocd.argoproj.io/hook-delete-policy") == "BeforeHookCreation"
    job_spec = job["spec"]["template"]["spec"]
    assert job_spec["securityContext"]["runAsNonRoot"] is True
    jc = job_spec["containers"][0]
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

    args_str = " ".join(jc["args"])
    for bucket in ("local/thanos", "local/loki", "local/loki-chunks", "local/loki-ruler", "local/loki-admin", "local/tempo", "local/raw"):
        assert bucket in args_str, f"Missing bucket {bucket} in init Job"

    res = subprocess.run(["kubectl", "kustomize", str(minio_dir)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_network_policies_zero_trust_and_srp() -> None:
    """Verify NetworkPolicies under deploy/policies/network/{common,hub} cover teastore, monitoring, and storage."""
    common_dir = REPO_ROOT / "deploy" / "policies" / "network" / "common"
    hub_dir = REPO_ROOT / "deploy" / "policies" / "network" / "hub"

    deny_teastore = yaml.safe_load((common_dir / "10-default-deny-teastore-networkpolicy.yaml").read_text(encoding="utf-8"))
    assert deny_teastore["metadata"]["namespace"] == "teastore"
    assert set(deny_teastore["spec"]["policyTypes"]) == {"Ingress", "Egress"}

    allow_core = yaml.safe_load((common_dir / "11-allow-core-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    egress_ports = {(p.get("protocol"), p.get("port")) for r in allow_core["spec"]["egress"] for p in r.get("ports", [])}
    assert ("UDP", 53) in egress_ports or ("TCP", 53) in egress_ports
    for port in (8080, 3306, 4317, 31111, 31112):
        assert ("TCP", port) in egress_ports

    mysql_rule = next(r for r in allow_core["spec"]["ingress"] if any(p.get("port") == 3306 for p in r.get("ports", [])))
    assert {"podSelector": {}} in mysql_rule["from"]
    assert {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "monitoring"}},
        "podSelector": {"matchLabels": {"app": "otel-collector-spoke"}},
    } in mysql_rule["from"]

    allow_mon = yaml.safe_load((common_dir / "13-allow-monitoring-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    mon_in = {p["port"] for r in allow_mon["spec"]["ingress"] for p in r.get("ports", [])}
    mon_out = {p["port"] for r in allow_mon["spec"]["egress"] for p in r.get("ports", [])}
    assert 5000 in mon_in
    assert {5000, 443, 6443, 3306, 10250, 9108}.issubset(mon_out)

    allow_storage = yaml.safe_load((hub_dir / "15-allow-storage-traffic-networkpolicy.yaml").read_text(encoding="utf-8"))
    st_in = {p["port"] for r in allow_storage["spec"]["ingress"] for p in r.get("ports", [])}
    assert {9000, 9001}.issubset(st_in)


def test_teastore_workloads_and_mysql_security() -> None:
    """Verify TeaStore initContainers have explicit resources and MySQL StatefulSet enforces UID 999 without SETUID/SETGID."""
    teastore_deployments = [
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/02-auth-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/03-image-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/04-recommender-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/aws-spoke/05-webui-deployment.yaml",
        REPO_ROOT / "deploy/workloads/teastore/azure-spoke/02-persistence-deployment.yaml",
    ]
    for path in teastore_deployments:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        inits = doc["spec"]["template"]["spec"].get("initContainers", [])
        otel_init = next(c for c in inits if c["name"] == "opentelemetry-auto-instrumentation")
        assert otel_init["resources"]["requests"] == {"cpu": "10m", "memory": "16Mi"}
        assert otel_init["resources"]["limits"] == {"cpu": "100m", "memory": "64Mi"}

    mysql = yaml.safe_load((REPO_ROOT / "deploy/workloads/teastore/azure-spoke/01-mysql-statefulset.yaml").read_text(encoding="utf-8"))
    spec = mysql["spec"]["template"]["spec"]
    pod_sc = spec.get("securityContext", {})
    c = next(x for x in spec["containers"] if x["name"] == "teastore-db")
    c_sc = c.get("securityContext", {})
    assert pod_sc.get("runAsUser") == 999 or c_sc.get("runAsUser") == 999
    assert pod_sc.get("fsGroup") == 999
    assert "allowPrivilegeEscalation" in c_sc
    added_caps = [cap.upper() for cap in c_sc.get("capabilities", {}).get("add", [])]
    assert "SETUID" not in added_caps and "SETGID" not in added_caps

    faults_py = (REPO_ROOT / "tests/chaos/run_service_faults.py").read_text(encoding="utf-8")
    assert "statefulset/teastore-db" in faults_py and "deploy/teastore-db" not in faults_py


def test_ai_engine_security_and_secret_hygiene() -> None:
    """Verify AI Engine safe torch load, model config, and zero plaintext Secrets in deploy/."""
    detector_path = REPO_ROOT / "ai-engine/inference/detector.py"
    source = detector_path.read_text(encoding="utf-8")
    assert "weights_only=False" not in source
    assert "joblib.load" not in source
    assert '"CHANGE_ME" not in self.token' in source
    assert "--telegram-token" not in source
    assert "127.0.0.1" in source

    tree = ast.parse(source)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_safe_torch_load")
    fn_src = ast.get_source_segment(source, fn) or ""
    assert "weights_only=True" in fn_src

    cfg = yaml.safe_load((REPO_ROOT / "ai-engine/configs/model_config.yaml").read_text(encoding="utf-8"))
    assert cfg["inference"]["required_entities"] == [
        "aws:teastore-webui",
        "aws:teastore-auth",
        "aws:teastore-image",
        "aws:teastore-recommender",
        "aws:teastore-registry",
        "azure:teastore-persistence",
    ]
    assert "Features=8" in (REPO_ROOT / "ai-engine/models/gru_autoencoder.py").read_text(encoding="utf-8")

    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for placeholder in ("CHANGE_ME_MINIO_PASSWORD", "CHANGE_ME_GRAFANA_ADMIN_PASSWORD", "CHANGE_ME_TELEGRAM_BOT_TOKEN"):
        assert placeholder in env_example

    res = subprocess.run(
        ["python", str(REPO_ROOT / "infra/scripts/ci_helpers.py"), "check-secrets"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr
