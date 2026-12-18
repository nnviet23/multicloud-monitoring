#!/usr/bin/env python3
"""Shared CI & Makefile helpers for YAML extraction and secret hygiene checks."""

from __future__ import annotations

import argparse
import pathlib
import sys

import yaml


def extract_prom_rules(rules_dir: pathlib.Path, out_dir: pathlib.Path) -> None:
    """Extract .spec from active PrometheusRule CRDs listed in kustomization.yaml for promtool."""
    out_dir.mkdir(parents=True, exist_ok=True)
    kust = rules_dir / "kustomization.yaml"
    if kust.is_file():
        res = yaml.safe_load(kust.read_text(encoding="utf-8")).get("resources") or []
        files = [rules_dir / name for name in res]
    else:
        files = sorted(p for p in rules_dir.glob("*.yaml") if p.name != "kustomization.yaml")

    if not files:
        raise FileNotFoundError(f"No rule files found in {rules_dir}")
    for rule_file in files:
        doc = yaml.safe_load(rule_file.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("kind") != "PrometheusRule":
            raise ValueError(f"{rule_file} is not a valid PrometheusRule")
        spec = doc.get("spec")
        if not spec or "groups" not in spec:
            raise ValueError(f"{rule_file} missing spec.groups")
        (out_dir / rule_file.name).write_text(
            yaml.safe_dump(spec, sort_keys=False), encoding="utf-8"
        )
    print(f"[OK] Extracted {len(files)} PrometheusRule specs -> {out_dir}")


def extract_alertmanager(values_file: pathlib.Path, out_file: pathlib.Path) -> None:
    """Extract .config from Alertmanager Helm values for amtool check-config."""
    doc = yaml.safe_load(values_file.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or "config" not in doc:
        raise ValueError(f"{values_file} missing top-level 'config' key")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(yaml.safe_dump(doc["config"], sort_keys=False), encoding="utf-8")
    print(f"[OK] Extracted Alertmanager config -> {out_file}")


def check_secrets(deploy_dir: pathlib.Path) -> None:
    """Forbid plaintext Kubernetes Secrets and legacy SealedSecrets inside deploy/ (ADR §3.1 SOPS-only)."""
    plaintext_secrets: list[str] = []
    legacy_sealed: list[str] = []
    for yf in sorted(list(deploy_dir.rglob("*.yaml")) + list(deploy_dir.rglob("*.yml"))):
        for doc in yaml.safe_load_all(yf.read_text(encoding="utf-8")):
            if not isinstance(doc, dict):
                continue
            if doc.get("kind") == "Secret" and (doc.get("data") or doc.get("stringData")):
                plaintext_secrets.append(str(yf))
            if doc.get("kind") == "SealedSecret":
                legacy_sealed.append(str(yf))

    if plaintext_secrets:
        raise ValueError("Plaintext Kubernetes Secret manifests forbidden in deploy/: " + ", ".join(plaintext_secrets))
    if legacy_sealed:
        raise ValueError("Legacy SealedSecret manifests forbidden in deploy/ (use SOPS RAM): " + ", ".join(legacy_sealed))

    print(f"[OK] Verified 0 plaintext Secrets and 0 legacy SealedSecrets in {deploy_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Shared CI & Makefile YAML validation helpers")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prom = sub.add_parser("extract-prom-rules")
    p_prom.add_argument("--rules-dir", type=pathlib.Path, default=pathlib.Path("deploy/platform/observability/prometheus/rules"))
    p_prom.add_argument("--out-dir", type=pathlib.Path, default=pathlib.Path(".out/prom-rules"))

    p_am = sub.add_parser("extract-alertmanager")
    p_am.add_argument("--values", type=pathlib.Path, default=pathlib.Path("deploy/platform/alerting/alertmanager/values.yaml"))
    p_am.add_argument("--out", type=pathlib.Path, default=pathlib.Path(".out/alertmanager.yml"))

    p_sec = sub.add_parser("check-secrets")
    p_sec.add_argument("--deploy-dir", type=pathlib.Path, default=pathlib.Path("deploy"))

    args = parser.parse_args()
    if args.command == "extract-prom-rules":
        extract_prom_rules(args.rules_dir, args.out_dir)
    elif args.command == "extract-alertmanager":
        extract_alertmanager(args.values, args.out)
    elif args.command == "check-secrets":
        check_secrets(args.deploy_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
