"""Consolidated domain validation tests for ADRs, Runbooks, Docs & Tooling Dependencies."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ADR_DIR = REPO_ROOT / "docs" / "architecture" / "decisions"

EXPECTED_ADRS = [
    "ADR-0001-why-multi-cluster-hub-spoke.md",
    "ADR-0002-why-kyverno.md",
    "ADR-0003-why-mtls-zero-trust-pki.md",
    "ADR-0004-why-argocd-and-applicationsets.md",
    "ADR-0005-why-folder-over-branch-and-kustomize.md",
    "ADR-0006-why-pyrra-and-robusta.md",
    "ADR-0007-why-opentelemetry-and-hub-spoke-pipeline.md",
    "ADR-0008-why-thanos-loki-tempo.md",
    "ADR-0009-why-minio-object-storage.md",
    "ADR-0010-why-teastore-and-locust.md",
    "ADR-0011-why-chaos-fault-injection.md",
    "ADR-0012-why-telemetry-finops.md",
    "ADR-0013-why-ai-anomaly-detection-and-rca.md",
]

MODULAR_RUNBOOKS = [
    "runbook-01-spoke-wan-latency-high.md",
    "runbook-02-cross-cluster-trace-broken.md",
    "runbook-03-thanos-compact-halted.md",
    "runbook-04-prometheus-scrape-failed.md",
    "runbook-05-otel-collector-memory-pressure.md",
    "runbook-07-teastore-database-latency.md",
]

RUNBOOK_REQUIRED_SECTIONS = [
    "## Summary",
    "## What this means",
    "## How to confirm",
    "## First mitigations",
    "### What NOT to do (known footguns)",
    "## Escalation",
    "## Related dashboards and queries",
    "## After the incident",
]


def test_thirteen_canonical_adrs_and_structure() -> None:
    adr_files = [f for f in os.listdir(ADR_DIR) if f.startswith("ADR-") and f.endswith(".md")]
    assert sorted(adr_files) == sorted(EXPECTED_ADRS)
    for adr in EXPECTED_ADRS:
        content = (ADR_DIR / adr).read_text(encoding="utf-8")
        for sec in ("## Status", "## Context", "## Decision", "## Consequences"):
            assert sec in content, f"{adr} missing section {sec}"
    assert not (REPO_ROOT / "docs/specs").exists()
    assert "Traceability Matrix" in (ADR_DIR / "README.md").read_text(encoding="utf-8")
    assert "ADR-0012" in (REPO_ROOT / ".github" / "renovate.json").read_text(encoding="utf-8")


def test_runbooks_index_structure_and_links() -> None:
    readme_content = (REPO_ROOT / "docs/runbooks/README.md").read_text(encoding="utf-8")
    link_pattern = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
    for rb in MODULAR_RUNBOOKS:
        assert rb in readme_content
        rb_path = REPO_ROOT / "docs/runbooks" / rb
        content = rb_path.read_text(encoding="utf-8")
        for sec in RUNBOOK_REQUIRED_SECTIONS:
            assert sec in content, f"{rb} missing {sec}"
        for text, target in link_pattern.findall(content):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = target.split("#")[0].strip()
            if target_path:
                assert (rb_path.parent / target_path).resolve().exists(), f"Broken link [{text}]({target}) in {rb}"


def test_requirements_pinned_and_conftest_fixtures() -> None:
    for req in (REPO_ROOT / "requirements.txt", REPO_ROOT / "requirements-dev.txt"):
        assert req.is_file()
        lines = [l.strip() for l in req.read_text(encoding="utf-8").splitlines() if l.strip() and not l.strip().startswith("#")]
        assert lines and all("==" in l for l in lines)
    conftest = (REPO_ROOT / "tests/conftest.py").read_text(encoding="utf-8")
    assert "repo_root" in conftest and "kubectl_available" in conftest


def test_validate_otel_rules_executes_cleanly() -> None:
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tests/scripts/validate_otel_rules.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
