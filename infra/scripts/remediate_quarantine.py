"""SOAR Playbook 1: Pod forensics capture, label quarantine, auto-respawn & cleanup."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request
from typing import Any

ALLOWED_CLUSTERS = {"aws-k3d", "azure-k3d"}
TARGET_NAMESPACE = "teastore"
MAX_QUARANTINED_PODS = 1
POD_NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
INCIDENT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{3,64}$")
SENSITIVE_ENV_RE = re.compile(r"(PASSWORD|SECRET|TOKEN|KEY|CREDENTIAL)", re.IGNORECASE)


def _run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def verify_approver(allowed_ids_raw: str, requested_id: str) -> None:
    allowed = {x.strip() for x in allowed_ids_raw.split(",") if x.strip() and x.strip() != "0"}
    req = requested_id.strip()
    if not allowed or req not in allowed:
        raise PermissionError(f"Approver telegram_user_id '{req}' is not in TELEGRAM_ALLOWED_USER_IDS allowlist.")


def validate_inputs(cluster: str, pod_name: str, incident_id: str, action: str) -> None:
    if cluster not in ALLOWED_CLUSTERS:
        raise ValueError(f"Cluster '{cluster}' not in allowlist {sorted(ALLOWED_CLUSTERS)}")
    if action not in {"quarantine", "cleanup"}:
        raise ValueError(f"Unsupported action '{action}'")
    if not POD_NAME_RE.match(pod_name):
        raise ValueError(f"Invalid pod_name '{pod_name}'")
    if not INCIDENT_ID_RE.match(incident_id):
        raise ValueError(f"Invalid incident_id '{incident_id}'")


def redact_pod_manifest(pod_doc: dict[str, Any]) -> dict[str, Any]:
    """Strip potentially sensitive env values and managedFields from Pod manifest."""
    doc = json.loads(json.dumps(pod_doc))
    meta = doc.get("metadata") or {}
    meta.pop("managedFields", None)
    spec = doc.get("spec") or {}
    for container in spec.get("containers") or []:
        for env_entry in container.get("env") or []:
            name = str(env_entry.get("name") or "")
            if SENSITIVE_ENV_RE.search(name) and "value" in env_entry:
                env_entry["value"] = "<REDACTED>"
    return doc


def build_forensics_bundle(
    *,
    describe_text: str,
    events_text: str,
    logs_text: str,
    pod_manifest: dict[str, Any],
) -> tuple[bytes, str]:
    """Build in-memory .tar.gz forensics archive and its SHA-256 hex digest."""
    redacted = redact_pod_manifest(pod_manifest)
    files = {
        "describe.txt": describe_text.encode("utf-8"),
        "events.txt": events_text.encode("utf-8"),
        "logs-200.txt": logs_text.encode("utf-8"),
        "pod-manifest-redacted.json": json.dumps(redacted, indent=2).encode("utf-8"),
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for fname, content in files.items():
            info = tarfile.TarInfo(name=fname)
            info.size = len(content)
            info.mtime = int(time.time())
            tf.addfile(info, io.BytesIO(content))
    archive_bytes = buf.getvalue()
    sha256_hex = hashlib.sha256(archive_bytes).hexdigest()
    return archive_bytes, sha256_hex


def _http_post_json(url: str, payload: dict[str, Any], timeout: int = 10) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout):  # nosec B310
        return


def _push_loki_audit(loki_url: str, record: dict[str, Any]) -> None:
    if not loki_url:
        return
    push_url = loki_url.rstrip("/") + "/loki/api/v1/push"
    payload = {
        "streams": [
            {
                "stream": {
                    "job": "soar-audit",
                    "playbook": "quarantine",
                    "cluster": str(record.get("cluster", "unknown")),
                },
                "values": [[str(time.time_ns()), json.dumps(record)]],
            }
        ]
    }
    _http_post_json(push_url, payload)


def _upload_forensics_minio(minio_endpoint: str, incident_id: str, archive_bytes: bytes, sha256_hex: str) -> str:
    target = f"raw/forensics/{incident_id}/forensics.tar.gz"
    if not minio_endpoint:
        return f"local-skipped://{target}"
    parsed = urllib.parse.urlparse(minio_endpoint)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported MINIO_ENDPOINT scheme: {parsed.scheme}")
    put_url = minio_endpoint.rstrip("/") + "/" + target
    req = urllib.request.Request(
        put_url,
        data=archive_bytes,
        headers={"Content-Type": "application/gzip", "X-Amz-Meta-Sha256": sha256_hex},
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=15):  # nosec B310
        return put_url


def execute_quarantine(
    *,
    cluster: str,
    pod_name: str,
    incident_id: str,
    action: str,
    approver_id: str,
    run_cmd=_run_cmd,
    loki_url: str = "",
    minio_endpoint: str = "",
) -> dict[str, Any]:
    validate_inputs(cluster, pod_name, incident_id, action)
    ctx = f"k3d-{cluster}"

    if action == "cleanup":
        check = run_cmd(["kubectl", "--context", ctx, "-n", TARGET_NAMESPACE, "get", "pod", pod_name, "-o", "json"])
        if check.returncode != 0:
            raise RuntimeError(f"Pod {pod_name} not found: {check.stderr.strip()}")
        pod_doc = json.loads(check.stdout)
        if (pod_doc.get("metadata", {}).get("labels") or {}).get("quarantine") != "true":
            raise PermissionError(f"Refusing to delete pod '{pod_name}' without label quarantine=true")
        del_res = run_cmd(["kubectl", "--context", ctx, "-n", TARGET_NAMESPACE, "delete", "pod", pod_name])
        if del_res.returncode != 0:
            raise RuntimeError(f"Failed to delete quarantined pod {pod_name}: {del_res.stderr.strip()}")
        record = {"action": "cleanup", "cluster": cluster, "pod_name": pod_name, "incident_id": incident_id, "approver": approver_id}
        _push_loki_audit(loki_url, record)
        return record

    existing_q = run_cmd([
        "kubectl", "--context", ctx, "-n", TARGET_NAMESPACE,
        "get", "pods", "-l", "quarantine=true", "-o", "json",
    ])
    if existing_q.returncode != 0:
        raise RuntimeError(f"Failed to check existing quarantined pods: {existing_q.stderr.strip()}")
    q_items = (json.loads(existing_q.stdout) or {}).get("items") or []
    if len(q_items) >= MAX_QUARANTINED_PODS:
        raise RuntimeError(
            f"Quarantine cap reached ({len(q_items)}/{MAX_QUARANTINED_PODS} active). Run action=cleanup first."
        )

    pod_res = run_cmd(["kubectl", "--context", ctx, "-n", TARGET_NAMESPACE, "get", "pod", pod_name, "-o", "json"])
    if pod_res.returncode != 0:
        raise RuntimeError(f"Pod {pod_name} not found: {pod_res.stderr.strip()}")
    pod_doc = json.loads(pod_res.stdout)
    orig_app = str((pod_doc.get("metadata", {}).get("labels") or {}).get("app") or "unknown")

    desc_res = run_cmd(["kubectl", "--context", ctx, "-n", TARGET_NAMESPACE, "describe", "pod", pod_name])
    ev_res = run_cmd(["kubectl", "--context", ctx, "-n", TARGET_NAMESPACE, "get", "events", f"--field-selector=involvedObject.name={pod_name}"])
    logs_res = run_cmd(["kubectl", "--context", ctx, "-n", TARGET_NAMESPACE, "logs", pod_name, "--tail=200"])

    archive_bytes, sha256_hex = build_forensics_bundle(
        describe_text=desc_res.stdout,
        events_text=ev_res.stdout,
        logs_text=logs_res.stdout,
        pod_manifest=pod_doc,
    )
    artifact_ref = _upload_forensics_minio(minio_endpoint, incident_id, archive_bytes, sha256_hex)

    patch_body = json.dumps({"metadata": {"labels": {"app": None, "quarantined-app": orig_app, "quarantine": "true"}}})
    patch_res = run_cmd([
        "kubectl", "--context", ctx, "-n", TARGET_NAMESPACE,
        "patch", "pod", pod_name, "--type=merge", "-p", patch_body,
    ])
    if patch_res.returncode != 0:
        raise RuntimeError(f"Failed to quarantine pod {pod_name}: {patch_res.stderr.strip()}")

    record = {
        "action": "quarantine",
        "cluster": cluster,
        "pod_name": pod_name,
        "incident_id": incident_id,
        "approver": approver_id,
        "orig_app": orig_app,
        "forensics_uri": artifact_ref,
        "sha256": sha256_hex,
    }
    _push_loki_audit(loki_url, record)
    return record


def main() -> int:
    try:
        verify_approver(os.environ.get("ALLOWED_IDS", ""), os.environ.get("REQUESTED_ID", ""))
        result = execute_quarantine(
            cluster=os.environ.get("TARGET_CLUSTER", "").strip(),
            pod_name=os.environ.get("POD_NAME", "").strip(),
            incident_id=os.environ.get("INCIDENT_ID", "").strip(),
            action=os.environ.get("ACTION", "").strip(),
            approver_id=os.environ.get("REQUESTED_ID", "").strip(),
            loki_url=os.environ.get("LOKI_URL", "").strip(),
            minio_endpoint=os.environ.get("MINIO_ENDPOINT", "").strip(),
        )
        print(json.dumps(result))
        return 0
    except (PermissionError, ValueError, RuntimeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
