"""Unit tests for SOAR Playbook 1 & 2 scripts, workflows, access log, and Loki/Robusta manifests."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from infra.scripts import remediate_block_ip, remediate_quarantine

REPO_ROOT = Path(__file__).resolve().parents[2]


def _ok(stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def test_approver_allowlist_rejects_empty_zero_and_unknown() -> None:
    for mod in (remediate_quarantine, remediate_block_ip):
        with pytest.raises(PermissionError):
            mod.verify_approver("", "123")
        with pytest.raises(PermissionError):
            mod.verify_approver("0, ", "0")
        with pytest.raises(PermissionError):
            mod.verify_approver("111,222", "999")
        mod.verify_approver("111, 222", "222")


def test_quarantine_input_validation_redaction_and_cap() -> None:
    with pytest.raises(ValueError):
        remediate_quarantine.validate_inputs("hub-k3d", "webui-1", "inc-01", "quarantine")
    with pytest.raises(ValueError):
        remediate_quarantine.validate_inputs("aws-k3d", "webui;rm -rf /", "inc-01", "quarantine")
    with pytest.raises(ValueError):
        remediate_quarantine.validate_inputs("aws-k3d", "webui-1", "../bad", "quarantine")

    redacted = remediate_quarantine.redact_pod_manifest(
        {
            "metadata": {"name": "p1", "managedFields": [{"manager": "x"}]},
            "spec": {
                "containers": [
                    {
                        "name": "c",
                        "env": [
                            {"name": "DB_PASSWORD", "value": "supersecret"},
                            {"name": "API_TOKEN", "value": "tok"},
                            {"name": "SERVICE_PORT", "value": "8080"},
                        ],
                    }
                ]
            },
        }
    )
    assert "managedFields" not in redacted["metadata"]
    env_map = {e["name"]: e["value"] for e in redacted["spec"]["containers"][0]["env"]}
    assert env_map["DB_PASSWORD"] == "<REDACTED>"
    assert env_map["API_TOKEN"] == "<REDACTED>"
    assert env_map["SERVICE_PORT"] == "8080"

    bundle, sha = remediate_quarantine.build_forensics_bundle(
        describe_text="desc", events_text="ev", logs_text="log", pod_manifest=redacted
    )
    assert len(bundle) > 0 and len(sha) == 64

    # Cap at 1 quarantined Pod
    with pytest.raises(RuntimeError, match="Quarantine cap reached"):
        remediate_quarantine.execute_quarantine(
            cluster="aws-k3d",
            pod_name="teastore-webui-abc",
            incident_id="inc-001",
            action="quarantine",
            approver_id="222",
            run_cmd=lambda cmd: _ok(json.dumps({"items": [{"metadata": {"name": "already-q"}}]}))
            if "get" in cmd and "pods" in cmd
            else _ok(),
        )


def test_quarantine_patches_labels_and_respawns() -> None:
    calls: list[list[str]] = []
    pod_doc = {
        "metadata": {
            "name": "teastore-webui-abc",
            "labels": {"app": "teastore-webui"},
            "ownerReferences": [{"kind": "ReplicaSet", "name": "teastore-webui-rs"}],
        },
        "spec": {"containers": [{"name": "webui", "env": []}]},
    }

    def fake_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if "get" in cmd and "pods" in cmd:
            return _ok(json.dumps({"items": []}))
        if "get" in cmd and "pod" in cmd:
            return _ok(json.dumps(pod_doc))
        return _ok("ok")

    res = remediate_quarantine.execute_quarantine(
        cluster="aws-k3d",
        pod_name="teastore-webui-abc",
        incident_id="inc-002",
        action="quarantine",
        approver_id="222",
        run_cmd=fake_run,
    )
    assert res["action"] == "quarantine"
    assert res["orig_app"] == "teastore-webui"
    patch_cmd = next(c for c in calls if "patch" in c)
    patch_json = json.loads(patch_cmd[patch_cmd.index("-p") + 1])
    assert patch_json["metadata"]["labels"]["app"] is None
    assert patch_json["metadata"]["labels"]["quarantined-app"] == "teastore-webui"
    assert patch_json["metadata"]["labels"]["quarantine"] == "true"


def test_quarantine_blocks_statefulset_and_teastore_db() -> None:
    for bad_pod in (
        {"metadata": {"name": "teastore-db-0", "labels": {"app": "teastore-db"}, "ownerReferences": [{"kind": "StatefulSet"}]}},
        {"metadata": {"name": "bare-pod", "labels": {"app": "teastore-webui"}}},
        {"metadata": {"name": "ds-pod", "labels": {"app": "agent"}, "ownerReferences": [{"kind": "DaemonSet"}]}},
    ):
        with pytest.raises(PermissionError):
            remediate_quarantine.validate_quarantine_target(bad_pod)

    with pytest.raises(PermissionError, match="database pod"):
        remediate_quarantine.execute_quarantine(
            cluster="azure-k3d",
            pod_name="teastore-db-0",
            incident_id="inc-db",
            action="cleanup",
            approver_id="222",
            run_cmd=lambda _cmd: _ok(json.dumps({"metadata": {"name": "teastore-db-0", "labels": {"app": "teastore-db", "quarantine": "true"}}})),
        )

    with pytest.raises(PermissionError, match="without label quarantine=true"):
        remediate_quarantine.execute_quarantine(
            cluster="aws-k3d",
            pod_name="teastore-webui-abc",
            incident_id="inc-clean",
            action="cleanup",
            approver_id="222",
            run_cmd=lambda _cmd: _ok(json.dumps({"metadata": {"name": "teastore-webui-abc", "labels": {"app": "teastore-webui"}}})),
        )


def test_block_ip_anti_lockout_and_idempotent_patch() -> None:
    for blocked_bad in (
        "172.28.0.5/32",
        "172.28.200.10",
        "172.28.0.0/16",
        "172.28.0.0/15",
        "127.0.0.1",
        "10.42.1.5",
        "10.43.0.1",
        "0.0.0.0/0",
        "not-an-ip",
    ):
        with pytest.raises(ValueError):
            remediate_block_ip.validate_and_normalize_ip(blocked_bad)

    assert remediate_block_ip.validate_and_normalize_ip("203.0.113.10/32") == "203.0.113.10/32"
    assert remediate_block_ip.validate_and_normalize_ip("198.51.100.20") == "198.51.100.20/32"
    assert remediate_block_ip.validate_and_normalize_ip("172.28.200.10", allow_local_e2e=True) == "172.28.200.10/32"
    with pytest.raises(ValueError):
        remediate_block_ip.validate_and_normalize_ip("172.28.0.5/32", allow_local_e2e=True)
    with pytest.raises(ValueError):
        remediate_block_ip.validate_and_normalize_ip("172.28.0.0/15", allow_local_e2e=True)

    np_state = {
        "spec": {
            "ingress": [
                {
                    "from": [{"ipBlock": {"cidr": "0.0.0.0/0", "except": ["203.0.113.10/32"]}}],
                    "ports": [{"protocol": "TCP", "port": 8080}],
                }
            ]
        }
    }
    calls: list[list[str]] = []

    def fake_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if "get" in cmd:
            return _ok(json.dumps(np_state))
        if "patch" in cmd:
            patched = json.loads(cmd[cmd.index("-p") + 1])
            np_state["spec"]["ingress"] = patched["spec"]["ingress"]
        return _ok()

    # Block same IP is idempotent
    res1 = remediate_block_ip.execute_block_ip(
        cluster="aws-k3d", source_ip="203.0.113.10/32", action="block", approver_id="222", run_cmd=fake_run
    )
    assert res1["except_count"] == 1
    assert all("list" not in c for c in calls)

    # Unblock removes it cleanly
    res2 = remediate_block_ip.execute_block_ip(
        cluster="aws-k3d", source_ip="203.0.113.10/32", action="unblock", approver_id="222", run_cmd=fake_run
    )
    assert res2["except_count"] == 0


def test_pr3_manifests_accesslog_nodeport_loki_and_robusta() -> None:
    cm = yaml.safe_load(
        (REPO_ROOT / "deploy/workloads/teastore/aws-spoke/05-webui-accesslog-configmap.yaml").read_text(encoding="utf-8")
    )
    server_xml = cm["data"]["server.xml"]
    assert "AccessLogValve" in server_xml and "client_ip" in server_xml and '/dev' in server_xml

    svc = yaml.safe_load(
        (REPO_ROOT / "deploy/workloads/teastore/aws-spoke/05-webui-service.yaml").read_text(encoding="utf-8")
    )
    assert svc["spec"]["type"] == "NodePort"
    assert svc["spec"]["externalTrafficPolicy"] == "Local"

    loki = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/loki/values.yaml").read_text(encoding="utf-8"))
    rules_raw = loki["extraObjects"][0]["data"]["soar-rules.yaml"]
    assert "TeaStoreOffHoursSensitiveAccess" in rules_raw
    assert "TeaStoreAuthErrorSpike" in rules_raw
    assert "TeaStoreSuspiciousClientIPBurst" in rules_raw

    robusta = yaml.safe_load((REPO_ROOT / "deploy/platform/alerting/robusta/values.yaml").read_text(encoding="utf-8"))
    assert robusta["kubewatch"]["enabled"] is False
    assert robusta["clusterName"] == "hub-k3d"
    pb_names = [p["name"] for p in robusta["customPlaybooks"]]
    assert "SoarQuarantineEnrichment" in pb_names
    assert "SoarBlockIpEnrichment" in pb_names


def test_minio_upload_uses_aws_sigv4_not_basic_auth() -> None:
    sig = remediate_quarantine._sign_s3v4_put_headers(
        host="minio.storage.svc.cluster.local:9000",
        canonical_uri="/raw/forensics/inc-001/forensics.tar.gz",
        payload_sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        access_key="minio-svc",
        secret_key="minio-secret",
    )
    assert sig["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=minio-svc/")
    assert "Basic " not in sig["Authorization"]
    assert "x-amz-date" in sig and "x-amz-content-sha256" in sig
