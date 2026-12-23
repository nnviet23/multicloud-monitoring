"""SOAR Playbook 2: Anti-lockout dynamic IP blocking via NetworkPolicy/dynamic-ip-blocklist."""

from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

ALLOWED_CLUSTERS = {"aws-k3d", "azure-k3d"}
TARGET_NAMESPACE = "teastore"
BLOCKLIST_NP_NAME = "dynamic-ip-blocklist"
PROTECTED_CIDRS = [
    ipaddress.ip_network("172.28.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.42.0.0/16"),
    ipaddress.ip_network("10.43.0.0/16"),
]
LOCAL_E2E_TEST_CIDR = ipaddress.ip_network("172.28.200.0/24")


def _run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def verify_approver(allowed_ids_raw: str, requested_id: str) -> None:
    allowed = {x.strip() for x in allowed_ids_raw.split(",") if x.strip() and x.strip() != "0"}
    req = requested_id.strip()
    if not allowed or req not in allowed:
        raise PermissionError(f"Approver telegram_user_id '{req}' is not in TELEGRAM_ALLOWED_USER_IDS allowlist.")


def validate_and_normalize_ip(source_ip: str, *, allow_local_e2e: bool = False) -> str:
    """Validate IPv4/CIDR and enforce Anti-Lockout against protected platform CIDRs."""
    try:
        net = ipaddress.ip_network(source_ip.strip(), strict=False)
    except ValueError as exc:
        raise ValueError(f"Invalid IPv4/CIDR '{source_ip}': {exc}") from exc
    if net.version != 4:
        raise ValueError(f"Only IPv4 addresses/CIDRs are supported (got '{source_ip}')")
    if net.prefixlen < 8:
        raise ValueError(f"Refusing overly broad CIDR '{net}' (prefixlen < 8)")
    if allow_local_e2e and net.subnet_of(LOCAL_E2E_TEST_CIDR):
        return str(net)
    for protected in PROTECTED_CIDRS:
        if net.overlaps(protected):
            raise ValueError(f"Anti-Lockout: '{net}' overlaps protected CIDR '{protected}'")
    return str(net)


def _push_loki_audit(loki_url: str, record: dict[str, Any]) -> None:
    if not loki_url:
        return
    parsed = urllib.parse.urlparse(loki_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported LOKI_URL scheme: {parsed.scheme}")
    push_url = loki_url.rstrip("/") + "/loki/api/v1/push"
    payload = {
        "streams": [
            {
                "stream": {
                    "job": "soar-audit",
                    "playbook": "block-ip",
                    "cluster": str(record.get("cluster", "unknown")),
                },
                "values": [[str(time.time_ns()), json.dumps(record)]],
            }
        ]
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(push_url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10):  # nosec B310
        return


def execute_block_ip(
    *,
    cluster: str,
    source_ip: str,
    action: str,
    approver_id: str,
    allow_local_e2e: bool = False,
    run_cmd=_run_cmd,
    loki_url: str = "",
) -> dict[str, Any]:
    if cluster not in ALLOWED_CLUSTERS:
        raise ValueError(f"Cluster '{cluster}' not in allowlist {sorted(ALLOWED_CLUSTERS)}")
    if action not in {"block", "unblock"}:
        raise ValueError(f"Unsupported action '{action}'")
    cidr = validate_and_normalize_ip(source_ip, allow_local_e2e=allow_local_e2e)

    ctx = f"k3d-{cluster}"
    get_res = run_cmd([
        "kubectl", "--context", ctx, "-n", TARGET_NAMESPACE,
        "get", "networkpolicy", BLOCKLIST_NP_NAME, "-o", "json",
    ])
    if get_res.returncode != 0:
        raise RuntimeError(f"Failed to read NetworkPolicy/{BLOCKLIST_NP_NAME}: {get_res.stderr.strip()}")

    np_doc = json.loads(get_res.stdout)
    ingress = np_doc.get("spec", {}).get("ingress") or [{"from": [{"ipBlock": {"cidr": "0.0.0.0/0"}}], "ports": [{"protocol": "TCP", "port": 8080}]}]
    ip_block = ingress[0]["from"][0]["ipBlock"]
    current_except = list(ip_block.get("except") or [])

    if action == "block":
        if cidr not in current_except:
            current_except.append(cidr)
            current_except.sort()
    else:
        current_except = [c for c in current_except if c != cidr]

    ip_block["except"] = current_except
    patch_body = json.dumps({"spec": {"ingress": ingress}})
    patch_res = run_cmd([
        "kubectl", "--context", ctx, "-n", TARGET_NAMESPACE,
        "patch", "networkpolicy", BLOCKLIST_NP_NAME, "--type=merge", "-p", patch_body,
    ])
    if patch_res.returncode != 0:
        raise RuntimeError(f"Failed to patch NetworkPolicy/{BLOCKLIST_NP_NAME}: {patch_res.stderr.strip()}")

    record = {
        "action": action,
        "cluster": cluster,
        "cidr": cidr,
        "approver": approver_id,
        "except_count": len(current_except),
    }
    _push_loki_audit(loki_url, record)
    return record


def main() -> int:
    try:
        verify_approver(os.environ.get("ALLOWED_IDS", ""), os.environ.get("REQUESTED_ID", ""))
        result = execute_block_ip(
            cluster=os.environ.get("TARGET_CLUSTER", "").strip(),
            source_ip=os.environ.get("SOURCE_IP", "").strip(),
            action=os.environ.get("ACTION", "").strip(),
            approver_id=os.environ.get("REQUESTED_ID", "").strip(),
            allow_local_e2e=os.environ.get("ALLOW_LOCAL_E2E_CIDR") == "1",
            loki_url=os.environ.get("LOKI_URL", "").strip(),
        )
        print(json.dumps(result))
        return 0
    except (PermissionError, ValueError, RuntimeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
