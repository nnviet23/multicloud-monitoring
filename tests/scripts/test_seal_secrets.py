import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml
from typer.testing import CliRunner

from infra.cli import app

runner = CliRunner()

FULL_ENV_SAMPLE = "\n".join(
    [
        "MINIO_ROOT_USER=minioadmin",
        "MINIO_ROOT_PASSWORD=miniopass",
        "AWS_ACCESS_KEY_ID=minioadmin",
        "AWS_SECRET_ACCESS_KEY=miniopass",
        "GRAFANA_ADMIN_USER=admin",
        "GRAFANA_ADMIN_PASSWORD='pw!'",
        "TELEGRAM_BOT_TOKEN=secret-token-123",
        "TELEGRAM_CHAT_ID=123456",
        "ROBUSTA_SIGNING_KEY=signing-key-xyz",
        "GITHUB_REPO=nnviet23/multicloud-monitoring",
        "GITHUB_PAT=ghp_example",
        "MYSQL_ROOT_PASSWORD=mysql-pass",
    ]
)


def test_seal_secrets_in_memory_and_renders_per_cluster(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[tuple[list[str], str | None]] = []

    def fake_subprocess_run(cmd, **kwargs):
        calls.append((list(cmd), kwargs.get("input")))
        res = MagicMock(spec=subprocess.CompletedProcess)
        res.returncode = 0
        res.stderr = ""
        if cmd[:2] == ["sops", "-d"]:
            res.stdout = FULL_ENV_SAMPLE
        elif cmd[0] == "kubeseal" and "--fetch-cert" in cmd:
            res.stdout = "-----BEGIN CERTIFICATE-----\nMOCKCERT\n-----END CERTIFICATE-----\n"
        elif cmd[0] == "kubeseal" and "--format=yaml" in cmd:
            res.stdout = "apiVersion: bitnami.com/v1alpha1\nkind: SealedSecret\n"
        else:
            res.stdout = ""
        return res

    with patch("infra.cli.subprocess.run", side_effect=fake_subprocess_run):
        result = runner.invoke(app, ["seal-secrets"])

    assert result.exit_code == 0, result.output

    # Verify sops -d .env.enc was called and no plaintext .env was written to disk
    assert any(cmd[:3] == ["sops", "-d", ".env.enc"] for cmd, _ in calls)
    assert not (tmp_path / ".env").exists()

    # Verify hub and azure are sealed, while aws is skipped (least privilege)
    for cluster in ("hub", "azure"):
        ctx = f"k3d-{cluster}-k3d"
        assert any(
            cmd[0] == "kubeseal" and "--fetch-cert" in cmd and f"--context={ctx}" in cmd
            for cmd, _ in calls
        )
        out_file = tmp_path / "deploy" / "clusters" / cluster / "sealed-secrets.yaml"
        assert out_file.exists()
        assert "SealedSecret" in out_file.read_text(encoding="utf-8")

    assert not (tmp_path / "deploy" / "clusters" / "aws" / "sealed-secrets.yaml").exists()
    assert not any(
        cmd[0] == "kubeseal" and "--fetch-cert" in cmd and "--context=k3d-aws-k3d" in cmd
        for cmd, _ in calls
    )

    # Verify multidoc YAML inputs passed via stdin: 6 Secrets for hub (with objstore.yml), 2 for azure
    seal_inputs = [stdin for cmd, stdin in calls if cmd[0] == "kubeseal" and "--format=yaml" in cmd]
    assert len(seal_inputs) == 2

    hub_docs = list(yaml.safe_load_all(seal_inputs[0]))
    assert [(d["metadata"]["name"], d["metadata"]["namespace"]) for d in hub_docs] == [
        ("minio-creds", "storage"),
        ("grafana-admin-creds", "monitoring"),
        ("loki-s3-creds", "monitoring"),
        ("tempo-s3-creds", "monitoring"),
        ("thanos-s3-creds", "monitoring"),
        ("robusta-secrets", "monitoring"),
    ]
    thanos_doc = next(d for d in hub_docs if d["metadata"]["name"] == "thanos-s3-creds")
    assert "objstore.yml" in thanos_doc["stringData"]
    objstore_parsed = yaml.safe_load(thanos_doc["stringData"]["objstore.yml"])
    assert objstore_parsed["config"]["endpoint"] == "minio.storage.svc.cluster.local:9000"
    assert objstore_parsed["config"]["bucket"] == "thanos"

    azure_docs = list(yaml.safe_load_all(seal_inputs[1]))
    assert [(d["metadata"]["name"], d["metadata"]["namespace"]) for d in azure_docs] == [
        ("teastore-mysql-secret", "monitoring"),
        ("teastore-mysql-secret", "teastore"),
    ]
    assert all(d["stringData"]["root-password"] == "mysql-pass" for d in azure_docs)


def test_seal_secrets_supports_offline_cert_dir_and_rejects_missing_keys(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "sealed-secrets-hub.crt").write_text("OFFLINE-HUB-CERT", encoding="utf-8")
    (cert_dir / "sealed-secrets-azure.crt").write_text("OFFLINE-AZURE-CERT", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_subprocess_run(cmd, **kwargs):
        calls.append(list(cmd))
        res = MagicMock(spec=subprocess.CompletedProcess)
        res.returncode = 0
        res.stderr = ""
        if cmd[:2] == ["sops", "-d"]:
            res.stdout = FULL_ENV_SAMPLE
        else:
            res.stdout = "apiVersion: bitnami.com/v1alpha1\nkind: SealedSecret\n"
        return res

    with patch("infra.cli.subprocess.run", side_effect=fake_subprocess_run):
        result = runner.invoke(app, ["seal-secrets", "--cert-dir", str(cert_dir)])

    assert result.exit_code == 0, result.output
    assert not any("--fetch-cert" in cmd for cmd in calls)
    assert any(f"--cert={cert_dir / 'sealed-secrets-hub.crt'}" in cmd for cmd in calls)
    assert any(f"--cert={cert_dir / 'sealed-secrets-azure.crt'}" in cmd for cmd in calls)

    # Verify missing required keys exits cleanly with code 1
    def fake_missing(cmd, **kwargs):
        res = MagicMock(spec=subprocess.CompletedProcess)
        res.returncode = 0
        res.stderr = ""
        res.stdout = "MINIO_ROOT_USER=onlyone\n"
        return res

    with patch("infra.cli.subprocess.run", side_effect=fake_missing):
        bad_res = runner.invoke(app, ["seal-secrets"])
    assert bad_res.exit_code == 1
    assert "Missing required key(s)" in bad_res.output
