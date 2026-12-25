"""Unit tests verifying single-source-of-truth infra/versions.yaml consistency."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
VERSIONS_PATH = REPO_ROOT / "infra" / "versions.yaml"
CHARTS_DIR = REPO_ROOT / ".cache" / "charts"


def _load_versions() -> dict:
    return yaml.safe_load(VERSIONS_PATH.read_text(encoding="utf-8"))


def test_versions_yaml_has_9_helm_charts_and_25_kustomize_targets() -> None:
    v = _load_versions()
    charts = v["helm_charts"]
    targets = v["kustomize_targets"]

    assert len(charts) == 9, f"Expected 9 runtime Helm charts, got {len(charts)}"
    assert "sealed-secrets" not in charts
    assert "kyverno" not in charts
    assert len(targets) == 25, f"Expected 25 Kustomize targets, got {len(targets)}"
    assert "loki-servicemonitor" in targets
    assert "tempo-servicemonitor" in targets
    assert "loki-bridge" in targets
    assert "otel-edge-cloud-aws" in targets
    assert "otel-edge-cloud-azure" in targets
    assert "policies-admission-cel" in targets
    assert "policies-network-azure-data" in targets
    assert "teastore-data-namespace" in targets
    assert "teastore-azure-data" in targets
    assert "cluster-hub" not in targets

    for name, cfg in charts.items():
        assert cfg["tgz"] == f"{cfg['chart']}-{cfg['version']}.tgz", f"Unexpected tgz filename for {name}"
        if CHARTS_DIR.is_dir():
            assert (CHARTS_DIR / cfg["tgz"]).is_file(), f"Missing cached chart .tgz for {name}: {cfg['tgz']}"
        assert (REPO_ROOT / cfg["values"]).is_file(), f"Missing Helm values for {name}: {cfg['values']}"

    for name, rel_path in targets.items():
        assert (REPO_ROOT / rel_path / "kustomization.yaml").is_file(), f"Missing kustomization.yaml for {name}"


def test_zero_floating_tags_and_required_sha256_digests() -> None:
    v = _load_versions()
    images = v["images"]
    for key, ref in images.items():
        assert not re.search(r":(latest|stable|main|master)$", ref), f"Floating tag forbidden for {key}: {ref}"

    required_digest_keys = [
        "python_alpine",
        "minio",
        "minio_client",
        "otel_java_agent",
        "teastore_webui",
        "teastore_registry",
        "teastore_auth",
        "teastore_image",
        "teastore_recommender",
        "teastore_persistence",
        "teastore_db",
    ]
    for key in required_digest_keys:
        assert "@sha256:" in images[key], f"Image '{key}' must be pinned with @sha256 digest"

    assert "python_alpine" in v["cluster_preload_images"]["hub-k3d"]


def test_helm_values_and_manifests_match_versions_yaml() -> None:
    v = _load_versions()
    imgs = v["images"]

    grafana = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/grafana/values.yaml").read_text(encoding="utf-8"))
    assert f"{grafana['image']['repository']}:{grafana['image']['tag']}" == imgs["grafana"]

    loki = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/loki/values.yaml").read_text(encoding="utf-8"))
    assert f"{loki['loki']['image']['repository']}:{loki['loki']['image']['tag']}" == imgs["loki"]

    tempo = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/tempo/values.yaml").read_text(encoding="utf-8"))
    assert f"{tempo['tempo']['repository']}:{tempo['tempo']['tag']}" == imgs["tempo"]

    thanos = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/thanos/values.yaml").read_text(encoding="utf-8"))
    assert f"{thanos['image']['registry']}/{thanos['image']['repository']}:{thanos['image']['tag']}" == imgs["thanos"]

    prom = yaml.safe_load((REPO_ROOT / "deploy/platform/observability/prometheus/values.yaml").read_text(encoding="utf-8"))
    assert prom["prometheus"]["prometheusSpec"]["thanos"]["image"] == imgs["thanos"]

    bridge = yaml.safe_load((REPO_ROOT / "deploy/platform/alerting/loki-bridge/02-deployment.yaml").read_text(encoding="utf-8"))
    assert bridge["spec"]["template"]["spec"]["containers"][0]["image"] == imgs["python_alpine"]

    rel_imgs = yaml.safe_load((REPO_ROOT / "deploy/workloads/teastore/release-images/kustomization.yaml").read_text(encoding="utf-8"))["images"]
    for entry in rel_imgs:
        assert entry.get("digest", "").startswith("sha256:"), f"Missing sha256 digest for {entry['name']}"
