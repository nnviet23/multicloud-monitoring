import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from infra.cli import app

runner = CliRunner()


def test_seal_secrets_in_memory_and_renders_per_cluster(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[tuple[list[str], str | None]] = []

    def fake_subprocess_run(cmd, **kwargs):
        calls.append((list(cmd), kwargs.get("input")))
        res = MagicMock(spec=subprocess.CompletedProcess)
        res.returncode = 0
        res.stderr = ""
        if cmd[:2] == ["sops", "-d"]:
            res.stdout = "TELEGRAM_BOT_TOKEN=secret-token-123\nGRAFANA_ADMIN_PASSWORD='pw!'\n"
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

    # Verify kubeseal --fetch-cert and kubeseal --format=yaml were called for hub, aws, azure
    for cluster in ("hub", "aws", "azure"):
        ctx = f"k3d-{cluster}-k3d"
        assert any(
            cmd[0] == "kubeseal" and "--fetch-cert" in cmd and f"--context={ctx}" in cmd
            for cmd, _ in calls
        )
        out_file = tmp_path / "deploy" / "clusters" / cluster / "sealed-secrets.yaml"
        assert out_file.exists()
        assert "SealedSecret" in out_file.read_text(encoding="utf-8")

    # Verify plaintext secret was passed via stdin to kubeseal, not written to disk
    seal_inputs = [stdin for cmd, stdin in calls if cmd[0] == "kubeseal" and "--format=yaml" in cmd]
    assert len(seal_inputs) == 3
    assert all(stdin is not None and "secret-token-123" in stdin for stdin in seal_inputs)


def test_certs_cmd_does_not_apply_cert_manager(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[list[str]] = []

    def fake_subprocess_run(cmd, **kwargs):
        calls.append(list(cmd))
        res = MagicMock(spec=subprocess.CompletedProcess)
        res.returncode = 0
        res.stderr = ""
        res.stdout = '{"data": {"ca.crt": "Y2E=", "tls.crt": "Y3J0", "tls.key": "a2V5"}}'
        return res

    with patch("infra.cli.subprocess.run", side_effect=fake_subprocess_run):
        result = runner.invoke(app, ["certs"])

    assert result.exit_code == 0, result.output
    for cmd in calls:
        assert not (
            len(cmd) >= 4
            and "apply" in cmd
            and "-k" in cmd
            and any("cert-manager" in arg for arg in cmd)
        ), f"certs_cmd should not apply cert-manager manifests directly: {cmd}"
