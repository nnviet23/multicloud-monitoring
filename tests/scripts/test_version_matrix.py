"""Tests ensuring strict version pinning and alignment with infra/README.md."""

from __future__ import annotations

import re
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
INFRA_README = ROOT / "infra" / "README.md"
INFRA_CLI = ROOT / "infra" / "cli.py"
CLEAN_IMAGES = ROOT / "infra" / "scripts" / "clean_images.sh"
DEPLOY_DIR = ROOT / "deploy"


def _extract_readme_images(readme_text: str) -> set[str]:
    """Extract pinned image references from infra/README.md."""
    # Match backticked image references like `prom/prometheus:v3.16.0`, `redis:7.2.7-alpine`, or `cgr.dev/.../minio@sha256:...`
    raw_matches = re.findall(r"`([a-z0-9.\-]+(?:/[a-z0-9.\-{},]+)*(?::[a-zA-Z0-9.\-]+|@sha256:[a-f0-9]+))`", readme_text)
    expanded: set[str] = set()
    for item in raw_matches:
        brace_match = re.search(r"\{([^}]+)\}", item)
        if brace_match:
            options = [opt.strip() for opt in brace_match.group(1).split(",")]
            for opt in options:
                expanded.add(item[: brace_match.start()] + opt + item[brace_match.end() :])
        else:
            expanded.add(item)
    return expanded


def test_no_latest_tags_in_infra_and_deploy() -> None:
    """Assert infra/cli.py, clean_images.sh, and deploy/ manifests have zero :latest tags."""
    targets: list[Path] = [INFRA_CLI, CLEAN_IMAGES]
    targets.extend(DEPLOY_DIR.rglob("*.yaml"))
    targets.extend(DEPLOY_DIR.rglob("*.yml"))

    violations: list[str] = []
    for path in targets:
        if not path.exists() or path.name == "01-disallow-latest-tag.yaml":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for idx, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if re.search(r":latest\b", line):
                violations.append(f"{path.relative_to(ROOT)}:{idx}: {stripped}")

    assert not violations, "Found prohibited :latest tags:\n" + "\n".join(violations)


def test_clean_images_matches_readme() -> None:
    """Assert all images in infra/scripts/clean_images.sh are pinned in infra/README.md."""
    readme_images = _extract_readme_images(INFRA_README.read_text(encoding="utf-8"))
    clean_text = CLEAN_IMAGES.read_text(encoding="utf-8")
    script_images = re.findall(r'"([^"\s]+(?::[^"\s]+|@sha256:[a-f0-9]+))"', clean_text)
    assert script_images, "No images found in clean_images.sh"

    missing = [img for img in script_images if img not in readme_images]
    assert not missing, f"Images in clean_images.sh not found in infra/README.md: {missing}"


def test_cli_pinned_images_match_readme() -> None:
    """Assert PINNED_IMAGES in infra/cli.py match infra/README.md."""
    readme_images = _extract_readme_images(INFRA_README.read_text(encoding="utf-8"))
    cli_text = INFRA_CLI.read_text(encoding="utf-8")

    block_match = re.search(r"PINNED_IMAGES\s*=\s*\{(.*?)\n\}", cli_text, re.DOTALL)
    assert block_match, "Could not locate PINNED_IMAGES in infra/cli.py"

    cli_images = re.findall(r'"([^"\s]+(?::[^"\s]+|@sha256:[a-f0-9]+))"', block_match.group(1))
    assert cli_images, "No images found in PINNED_IMAGES"

    missing = [img for img in cli_images if img not in readme_images]
    assert not missing, f"Images in infra/cli.py PINNED_IMAGES not found in infra/README.md: {missing}"


def test_helm_chart_versions_aligned_across_bootstrap_makefile_and_ci() -> None:
    """Assert all 13 Helm chart versions & repo URLs match 100% across bootstrap, Makefile, and ci.yml."""
    hub_apps = [
        d
        for d in yaml.safe_load_all((ROOT / "deploy/bootstrap/apps/applications-hub-helm.yaml").read_text(encoding="utf-8"))
        if d
    ]
    expected_charts: dict[str, tuple[str, str]] = {}
    for app in hub_apps:
        for src in app.get("spec", {}).get("sources", []):
            if "chart" in src:
                expected_charts[src["chart"]] = (src["repoURL"], str(src["targetRevision"]))

    bootstrap_sh = (ROOT / "infra/scripts/bootstrap-argocd.sh").read_text(encoding="utf-8")
    argocd_ver_m = re.search(r'ARGOCD_CHART_VERSION="([^"]+)"', bootstrap_sh)
    assert argocd_ver_m, "ARGOCD_CHART_VERSION missing in bootstrap-argocd.sh"
    expected_charts["argo-cd"] = ("https://argoproj.github.io/argo-helm", argocd_ver_m.group(1))
    assert len(expected_charts) == 13, f"Expected 13 Helm charts, found {len(expected_charts)}: {sorted(expected_charts)}"

    # Also check Spoke applications match Hub chart versions
    spoke_apps = [
        d
        for d in yaml.safe_load_all((ROOT / "deploy/bootstrap/apps/applications-spokes-sequential.yaml").read_text(encoding="utf-8"))
        if d
    ]
    for app in spoke_apps:
        for src in app.get("spec", {}).get("sources", []):
            if "chart" in src:
                chart = src["chart"]
                assert (src["repoURL"], str(src["targetRevision"])) == expected_charts[chart], (
                    f"Spoke app {app['metadata']['name']} chart {chart} drifted"
                )

    pull_re = re.compile(r"(?:helm|\$\(HELM_RUN\)) pull ([a-z0-9-]+) --repo (https://\S+) --version (\S+) -d \.cache/charts")
    for source_path in (ROOT / "Makefile", ROOT / ".github/workflows/ci.yml"):
        text = source_path.read_text(encoding="utf-8")
        found = {chart: (repo, ver) for chart, repo, ver in pull_re.findall(text)}
        assert found == expected_charts, f"Helm pull matrix drift in {source_path.relative_to(ROOT)}: {found} != {expected_charts}"

    # Verify Makefile validate-helm tgz filenames also match expected_charts
    makefile_text = (ROOT / "Makefile").read_text(encoding="utf-8")
    for chart, (_, ver) in expected_charts.items():
        assert f"{chart}-{ver}.tgz" in makefile_text, f"Makefile validate-helm missing {chart}-{ver}.tgz"


def test_deploy_images_and_chaos_tc_image_pinned_in_readme() -> None:
    """Assert container image strings in deploy/{workloads,platform} and run_live.py match infra/README.md."""
    readme_images = _extract_readme_images(INFRA_README.read_text(encoding="utf-8"))
    unlisted: list[str] = []

    def walk_images(node: object, rel_path: Path) -> None:
        if isinstance(node, dict):
            img = node.get("image")
            if isinstance(img, str) and img not in readme_images:
                unlisted.append(f"{rel_path}: {img}")
            for val in node.values():
                walk_images(val, rel_path)
        elif isinstance(node, list):
            for item in node:
                walk_images(item, rel_path)

    for base in (DEPLOY_DIR / "workloads", DEPLOY_DIR / "platform"):
        for path in sorted(base.rglob("*.yaml")):
            for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
                if isinstance(doc, dict):
                    walk_images(doc, path.relative_to(ROOT))

    assert not unlisted, "Found deploy images not pinned in infra/README.md:\n" + "\n".join(unlisted)

    run_live_text = (ROOT / "tests/chaos/run_live.py").read_text(encoding="utf-8")
    tc_match = re.search(r'--tc-image",\s*default="([^"]+)"', run_live_text)
    assert tc_match, "Could not locate --tc-image default in tests/chaos/run_live.py"
    assert tc_match.group(1) in readme_images, f"Chaos --tc-image {tc_match.group(1)} not in infra/README.md"

