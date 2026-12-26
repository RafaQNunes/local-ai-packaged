"""Unit tests for LiteLLM integration, env validation, and manage_litellm CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

import manage_litellm
import manage_services
import start_services


def _write_env_file(path: Path, overrides: dict[str, str] | None = None) -> Path:
    """Write a valid test ``.env`` file with optional key overrides."""
    values: dict[str, str] = {
        "ENCRYPTION_KEY": "a" * 64,
        "POSTGRES_PASSWORD": "safe_pg_password_123",
        "POSTGRES_USER": "postgres",
        "POSTGRES_DB": "postgres",
        "LITELLM_MASTER_KEY": "sk-test-master-key-1234567890abcdef",
        "LITELLM_SALT_KEY": "sk-test-salt-key-1234567890abcdef123456",
        "LITELLM_DB_PASSWORD": "safe_litellm_password_456",
        "LITELLM_UI_PASSWORD": "strong-ui-password-789",
    }
    if overrides:
        values.update(overrides)
    content = "\n".join(f"{key}={val}" for key, val in values.items()) + "\n"
    path.write_text(content, encoding="utf-8")
    return path


def test_litellm_containers_are_excluded_from_optional_control() -> None:
    """Core LiteLLM containers must never be controlled by manage_services.py."""
    for name in ("litellm", "litellm-db-init"):
        assert name in manage_services.EXCLUDED_SHARED_CONTAINERS
        assert name not in manage_services.ALLOWED_CONTAINERS
        with pytest.raises(manage_services.ControlError):
            manage_services._validate_container_allowed(name)


def test_validate_env_file_accepts_valid_litellm_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valid LiteLLM secrets pass private-mode preflight validation."""
    monkeypatch.chdir(tmp_path)
    _write_env_file(tmp_path / ".env")
    start_services.validate_env_file(environment="private")


@pytest.mark.parametrize(
    "overrides",
    [
        {"LITELLM_MASTER_KEY": ""},
        {"LITELLM_MASTER_KEY": "invalid-prefix-key"},
        {"LITELLM_MASTER_KEY": "sk-change-me-use-openssl-rand-hex-32"},
        {"LITELLM_SALT_KEY": ""},
        {"LITELLM_SALT_KEY": "short-key"},
        {"LITELLM_SALT_KEY": "sk-change-me-immutable-do-not-rotate"},
        {"LITELLM_DB_PASSWORD": ""},
        {"LITELLM_DB_PASSWORD": "change-me-no-uri-special-chars"},
        {"LITELLM_DB_PASSWORD": "bad@password"},
        {"LITELLM_DB_PASSWORD": "bad:password"},
        {"LITELLM_DB_PASSWORD": "bad%password"},
        {"LITELLM_DB_PASSWORD": "bad/password"},
    ],
)
def test_validate_env_file_rejects_invalid_litellm_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, overrides: dict[str, str]
) -> None:
    """Invalid or placeholder LiteLLM secrets fail fast with SystemExit(1)."""
    monkeypatch.chdir(tmp_path)
    _write_env_file(tmp_path / ".env", overrides=overrides)
    with pytest.raises(SystemExit) as exc_info:
        start_services.validate_env_file(environment="private")
    assert exc_info.value.code == 1


def test_validate_env_file_warns_on_public_litellm_weak_ui_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Public mode warns when LITELLM_HOSTNAME is set with a weak or placeholder UI password."""
    monkeypatch.chdir(tmp_path)
    _write_env_file(
        tmp_path / ".env",
        overrides={
            "LITELLM_HOSTNAME": "litellm.example.com",
            "LITELLM_UI_PASSWORD": "change-me-strong-ui-password",
            "LETSENCRYPT_EMAIL": "admin@example.com",
        },
    )
    start_services.validate_env_file(environment="public")
    captured = capsys.readouterr().out
    assert "LITELLM_UI_PASSWORD" in captured


def test_fix_windows_line_endings_normalizes_litellm_init_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRLF line endings in litellm/init-db.sh are converted to LF on Windows."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(start_services.platform, "system", lambda: "Windows")
    init_script = tmp_path / "litellm" / "init-db.sh"
    init_script.parent.mkdir(parents=True)
    init_script.write_bytes(b"#!/bin/sh\r\nset -eu\r\necho ok\r\n")

    start_services.fix_windows_line_endings()
    assert init_script.read_bytes() == b"#!/bin/sh\nset -eu\necho ok\n"


def test_manage_litellm_backup_dry_run_hides_password(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Backup --dry-run resolves output path and never leaks POSTGRES_PASSWORD in argv."""
    env_file = _write_env_file(tmp_path / ".env")
    out_file = tmp_path / "dumps" / "backup.sql"
    code = manage_litellm.main(
        [
            "--env-file",
            str(env_file),
            "backup",
            "--output",
            str(out_file),
            "--dry-run",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["output_path"] == str(out_file.resolve())
    assert "safe_pg_password_123" not in " ".join(payload["command"])
    assert not out_file.exists()


def test_manage_litellm_restore_requires_confirm_and_supports_dry_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Restore refuses live execution without --confirm and supports --dry-run."""
    env_file = _write_env_file(tmp_path / ".env")
    dump_file = tmp_path / "litellm.sql"
    dump_file.write_text("SELECT 1;\n", encoding="utf-8")

    exit_no_confirm = manage_litellm.main(
        ["--env-file", str(env_file), "restore", "--input", str(dump_file)]
    )
    assert exit_no_confirm == 1
    assert "--confirm" in capsys.readouterr().err

    exit_dry = manage_litellm.main(
        ["--env-file", str(env_file), "restore", "--input", str(dump_file), "--dry-run"]
    )
    assert exit_dry == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["input_path"] == str(dump_file.resolve())


def test_manage_litellm_export_keys_masks_by_default_and_serializes_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """export-keys masks secrets by default and decrypts via container only when requested."""
    env_file = _write_env_file(tmp_path / ".env")
    raw_tables: dict[str, Any] = {
        "models": [
            {
                "model_id": "m-1",
                "model_name": "groq-chat",
                "litellm_params": {
                    "model": "groq/llama-3.3-70b-versatile",
                    "api_key": "enc:SECRET_BLOB",
                },
                "model_info": None,
                "blocked": False,
                "created_at": "2026-12-25T00:00:00Z",
                "updated_at": "2026-12-25T00:00:00Z",
            }
        ],
        "credentials": [
            {
                "credential_id": "c-1",
                "credential_name": "openrouter-main",
                "credential_values": {"api_key": "enc:OR_BLOB"},
                "credential_info": {"note": "primary"},
                "created_at": "2026-12-25T00:00:00Z",
                "updated_at": "2026-12-25T00:00:00Z",
            }
        ],
        "virtual_keys": [
            {
                "key_id": "k-1",
                "token_hash": "sha256-abc",
                "key_name": "sk-...1234",
                "key_alias": "open-webui",
                "models": ["ollama_chat/*"],
                "max_budget": 10.0,
                "spend": 0.25,
                "expires": None,
                "user_id": None,
                "team_id": None,
                "metadata": {},
            }
        ],
    }

    def fake_run_docker(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if "psql" in args:
            return subprocess.CompletedProcess(
                args=["docker", *args],
                returncode=0,
                stdout=json.dumps(raw_tables).encode("utf-8"),
                stderr=b"",
            )
        decrypted = {
            "models": [{"model": "groq/llama-3.3-70b-versatile", "api_key": "gsk_plain_key"}],
            "credentials": [{"api_key": "sk-or-plain-key"}],
        }
        return subprocess.CompletedProcess(
            args=["docker", *args],
            returncode=0,
            stdout=json.dumps(decrypted).encode("utf-8"),
            stderr=b"",
        )

    monkeypatch.setattr(manage_litellm, "_run_docker", fake_run_docker)

    masked_path = tmp_path / "masked.json"
    masked_result = manage_litellm.run_export_keys(
        env_path=env_file,
        db_container="supabase-db",
        litellm_container="litellm",
        output_path=masked_path,
        output_format="json",
        include_secrets=False,
        dry_run=False,
    )
    assert masked_result["model_count"] == 1
    masked_doc = json.loads(masked_path.read_text(encoding="utf-8"))
    assert masked_doc["secrets_included"] is False
    assert masked_doc["models"][0]["litellm_params"]["api_key"] == manage_litellm.REDACTED_VALUE
    assert (
        masked_doc["credentials"][0]["credential_values"]["api_key"]
        == manage_litellm.REDACTED_VALUE
    )

    secret_path = tmp_path / "secrets.yaml"
    manage_litellm.run_export_keys(
        env_path=env_file,
        db_container="supabase-db",
        litellm_container="litellm",
        output_path=secret_path,
        output_format="yaml",
        include_secrets=True,
        dry_run=False,
    )
    yaml_text = secret_path.read_text(encoding="utf-8")
    assert "secrets_included: true" in yaml_text
    assert "gsk_plain_key" in yaml_text
    assert "sk-or-plain-key" in yaml_text
    assert "sha256-abc" in yaml_text


def test_manage_litellm_export_keys_dry_run_skips_docker(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """export-keys --dry-run does not invoke Docker or create an export file."""
    env_file = _write_env_file(tmp_path / ".env")
    out_file = tmp_path / "out.yaml"
    code = manage_litellm.main(
        [
            "--env-file",
            str(env_file),
            "export-keys",
            "--format",
            "yaml",
            "--output",
            str(out_file),
            "--dry-run",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["format"] == "yaml"
    assert payload["output_path"] == str(out_file.resolve())
    assert not out_file.exists()
