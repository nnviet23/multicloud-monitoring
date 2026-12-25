"""Offline contract tests keeping .env.example synchronized without decrypting .env.enc."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO_ROOT / ".env.example"
ENV_ENC = REPO_ROOT / ".env.enc"

REQUIRED_RUNTIME_KEYS = {
    "MINIO_ROOT_USER",
    "MINIO_ROOT_PASSWORD",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "GRAFANA_ADMIN_USER",
    "GRAFANA_ADMIN_PASSWORD",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "TELEGRAM_ALLOWED_USER_IDS",
    "GITHUB_REPO",
    "GITHUB_PAT",
    "ROBUSTA_SIGNING_KEY",
    "MYSQL_ROOT_PASSWORD",
}

REQUIRED_LOCAL_KEYS = {
    "DOCKER_HOST_GATEWAY_IP",
    "THANOS_URL",
    "LOKI_URL",
    "TEMPO_URL",
    "MINIO_ENDPOINT",
    "BLOCK_IP_PROVIDER",
    "ALLOW_LOCAL_E2E_CIDR",
    "RUN_LIVE_E2E",
    "ONLY_ISSUES",
}

SOPS_META_KEYS = {
    "sops",
    "kms",
    "gcp_kms",
    "azure_kv",
    "hc_vault",
    "age",
    "recipient",
    "enc",
    "lastmodified",
    "mac",
    "pgp",
    "unencrypted_suffix",
    "version",
}

SENSITIVE_KEY_RE = re.compile(r"(PASSWORD|SECRET|TOKEN|PAT|KEY)$")
REAL_SECRET_PREFIXES = ("ghp_", "github_pat_", "AGE-SECRET-KEY-", "AKIA")


def _parse_dotenv(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        entries[key.strip()] = val.strip()
    return entries


def test_env_example_contains_required_keys() -> None:
    entries = _parse_dotenv(ENV_EXAMPLE)
    required = REQUIRED_RUNTIME_KEYS | REQUIRED_LOCAL_KEYS
    missing = sorted(required - set(entries.keys()))
    assert not missing, f".env.example is missing required keys: {missing}"


def test_env_example_uses_placeholders_only() -> None:
    entries = _parse_dotenv(ENV_EXAMPLE)
    for key, val in entries.items():
        for prefix in REAL_SECRET_PREFIXES:
            assert not val.startswith(prefix), f"{key} in .env.example looks like a real secret ({prefix}...)"
        if SENSITIVE_KEY_RE.search(key):
            assert val.startswith("CHANGE_ME_"), (
                f"Sensitive key {key} in .env.example must use a CHANGE_ME_ placeholder (got {val!r})"
            )


def test_env_enc_keys_match_example_when_present() -> None:
    if not ENV_ENC.is_file():
        return
    example_keys = set(_parse_dotenv(ENV_EXAMPLE).keys())
    enc_keys: set[str] = set()
    for raw_line in ENV_ENC.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*[:=]", line)
        if not m:
            continue
        key = m.group(1)
        if key.startswith("sops_") or key in SOPS_META_KEYS:
            continue
        enc_keys.add(key)
    missing = sorted(enc_keys - example_keys)
    assert not missing, f"Keys present in .env.enc but missing from .env.example: {missing}"
