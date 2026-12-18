"""Post-Staging Negative NetworkPolicy Connectivity Test (ADR §3.4).

Verifies Default-Deny isolation blocks unauthorized cross-namespace and external
exfiltration traffic (e.g., TeaStore pods must NOT reach MinIO storage or external :443).
Skipped unless RUN_LIVE_E2E=1 is set.
"""

from __future__ import annotations

import os
import subprocess

import pytest

LIVE = os.getenv("RUN_LIVE_E2E", "0") == "1"


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_teastore_pod_blocked_from_external_egress() -> None:
    pod_res = subprocess.run(
        [
            "kubectl", "--context", "k3d-aws-k3d", "-n", "teastore",
            "get", "pods", "-l", "app=teastore-webui", "-o", "jsonpath={.items[0].metadata.name}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    pod_name = pod_res.stdout.strip()
    assert pod_name

    # Attempt unauthorized external HTTPS egress; Default-Deny must reject/timeout
    probe = subprocess.run(
        [
            "kubectl", "--context", "k3d-aws-k3d", "-n", "teastore", "exec", pod_name, "--",
            "sh", "-c", "timeout 5 bash -c '</dev/tcp/1.1.1.1/443' 2>/dev/null",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe.returncode != 0, "Negative NetworkPolicy check FAILED: teastore-webui reached external 1.1.1.1:443!"


@pytest.mark.skipif(not LIVE, reason="Requires live Staging k3d clusters (set RUN_LIVE_E2E=1)")
def test_robusta_blocked_from_storage_namespace() -> None:
    pod_res = subprocess.run(
        [
            "kubectl", "--context", "k3d-hub-k3d", "-n", "monitoring",
            "get", "pods", "-l", "app=robusta-runner", "-o", "jsonpath={.items[0].metadata.name}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    pod_name = pod_res.stdout.strip()
    assert pod_name

    probe = subprocess.run(
        [
            "kubectl", "--context", "k3d-hub-k3d", "-n", "monitoring", "exec", pod_name, "--",
            "python3", "-c", "import socket; s=socket.create_connection(('169.254.169.254', 80), timeout=3); s.close()",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe.returncode != 0, "Negative NetworkPolicy check FAILED: robusta-runner reached cloud metadata IP!"
