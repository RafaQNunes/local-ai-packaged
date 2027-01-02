"""Configuration integrity and bootstrap validation tests for MyHub (localai)."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import start_services

REPO_ROOT = Path(__file__).resolve().parent.parent


def _valid_env_text(**overrides: str) -> str:
    """Build a minimal valid root ``.env`` text for isolated validation tests."""
    values = {
        "ENCRYPTION_KEY": "a" * 64,
        "POSTGRES_PASSWORD": "safe-password-1234567890",
        "N8N_ENCRYPTION_KEY": "n" * 64,
        "N8N_USER_MANAGEMENT_JWT_SECRET": "j" * 64,
        "JWT_SECRET": "s" * 64,
        "DASHBOARD_PASSWORD": "strong-dashboard-password",
        "POOLER_TENANT_ID": "2042",
        "PG_META_CRYPTO_KEY": "m" * 40,
        "REALTIME_DB_ENC_KEY": "r" * 16,
        "SECRET_KEY_BASE": "k" * 64,
        "VAULT_ENC_KEY": "v" * 32,
        "NEO4J_AUTH": "neo4j/strong-neo4j-pass",
        "CLICKHOUSE_PASSWORD": "c" * 32,
        "MINIO_ROOT_PASSWORD": "o" * 32,
        "LANGFUSE_SALT": "l" * 32,
        "NEXTAUTH_SECRET": "x" * 32,
    }
    values.update(overrides)
    return "\n".join(f"{key}={value}" for key, value in values.items()) + "\n"


def test_public_overrides_reset_api_gw_and_supavisor_only() -> None:
    """Public override must reset Envoy (api-gw) and Supavisor without stale services."""
    text = (REPO_ROOT / "docker-compose.override.public.yml").read_text(encoding="utf-8")
    assert "analytics:" not in text
    assert "kong:" not in text
    assert "api-gw:\n    ports: !reset null" in text.replace("\r\n", "\n")
    assert "supavisor:\n    ports: !reset null" in text.replace("\r\n", "\n")
    assert not (REPO_ROOT / "docker-compose.override.public.supabase.yml").exists()


def test_private_override_binds_all_ports_to_loopback() -> None:
    """Private override must bind Caddy, Envoy, Supavisor, and localai ports to 127.0.0.1."""
    text = (REPO_ROOT / "docker-compose.override.private.yml").read_text(encoding="utf-8")
    normalized = text.replace("\r\n", "\n")
    for service in ("caddy:", "api-gw:", "supavisor:"):
        assert f"  {service}\n    ports: !override" in normalized

    port_lines = re.findall(r"^\s*-\s+([^\s#=]+:\d+[^\s#]*)\s*$", normalized, re.MULTILINE)
    assert port_lines
    for binding in port_lines:
        if binding.startswith("/"):
            continue
        assert binding.startswith("127.0.0.1:"), f"Non-loopback binding in private mode: {binding}"


def test_docker_compose_invariants() -> None:
    """Verify key runtime invariants across base docker-compose.yml."""
    text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8").replace("\r\n", "\n")

    assert "- N8N_WEBHOOK_URL=" in text
    assert "- WEBHOOK_URL=" not in text
    assert (
        "n8n:\n    <<: *service-n8n\n    container_name: n8n\n    restart: unless-stopped\n    depends_on:\n      db:\n        condition: service_healthy"
        in text
    )
    assert "NODES_EXCLUDE=[]" not in text
    assert "LANGFLOW_AUTO_LOGIN=${LANGFLOW_AUTO_LOGIN:-false}" in text
    assert "open-webui:\n    image: ghcr.io/open-webui/open-webui:main" in text
    assert "depends_on:\n      bifrost:" not in text
    assert "./bifrost:/app/bifrost:ro" not in text
    assert "neo4j/your_password" not in text
    assert "restart: always" not in text
    assert "--maxmemory 192mb --maxmemory-policy noeviction" in text
    assert "N8N_VERSION:-" in text
    assert "NEO4J_VERSION:-" in text
    assert "QDRANT_VERSION:-" in text
    assert "BIFROST_VERSION:-" in text
    assert "LANGFLOW_VERSION:-" in text
    assert "neo4j_data:" in text
    assert "neo4j_logs:" in text
    assert "- neo4j_data:/data" in text
    assert "- neo4j_logs:/logs" in text
    assert "./neo4j/" not in text
    assert "./bifrost/" not in text
    assert "./searxng:" not in text
    assert "./Caddyfile:" not in text
    assert "./caddy-addon:" not in text
    assert "./langfuse/clickhouse/" not in text
    assert "./n8n/backup:" not in text
    assert "./shared:" not in text
    assert "${DATA_DIR:-./data}/runtime/bifrost/config.json:/app/data/config.json:ro" in text
    assert "${DATA_DIR:-./data}/services/n8n/backup:/backup" in text
    assert "${DATA_DIR:-./data}/shared:/data/shared" in text
    assert "${DATA_DIR:-./data}/runtime/dashboard:/srv/runtime/dashboard:ro" in text
    assert "${DATA_DIR:-./data}/runtime/searxng:/etc/searxng:rw" in text
    assert "./config/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" in text
    assert "./config/caddy/addons:/etc/caddy/addons:ro" in text
    assert "./config/langfuse/clickhouse/config.d/low-memory.xml:" in text
    assert "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}" not in text
    assert "    - CUDA_VISIBLE_DEVICES\n" in text
    assert "host.docker.internal,ollama,bifrost" in text
    assert "BIFROST_LANGFUSE_AUTH" not in text
    assert "BIFROST_LANGFUSE_PUBLIC_KEY=${BIFROST_LANGFUSE_PUBLIC_KEY:-}" in text
    assert (
        "BIFROST_LANGFUSE_BEARER=${BIFROST_LANGFUSE_SECRET_KEY:+Bearer }${BIFROST_LANGFUSE_SECRET_KEY:-}"
        in text
    )

    assert "GRANIAN_WORKERS=${SEARXNG_GRANIAN_WORKERS:-1}" in text
    assert "GRANIAN_BLOCKING_THREADS=${SEARXNG_GRANIAN_BLOCKING_THREADS:-4}" in text
    assert "UWSGI_WORKERS" not in text
    assert "UWSGI_THREADS" not in text
    assert "# cap_drop:" not in text
    assert "    cap_drop:\n      - ALL\n" in text


def test_bifrost_config_json_structure() -> None:
    """Tracked Bifrost config.base.json must disable OTel by default and keep SQLite/Ollama wiring."""
    data = json.loads(
        (REPO_ROOT / "config" / "bifrost" / "config.base.json").read_text(encoding="utf-8")
    )
    assert data["config_store"]["enabled"] is True
    assert data["config_store"]["type"] == "sqlite"
    assert data["logs_store"]["enabled"] is True
    assert data["logs_store"]["type"] == "sqlite"

    ollama = data["providers"]["ollama"]
    assert ollama["network_config"]["base_url"] == "http://ollama:11434"
    assert ollama["network_config"]["allow_private_network"] is True

    otel_plugins = [plugin for plugin in data["plugins"] if plugin.get("name") == "otel"]
    assert len(otel_plugins) == 1
    assert otel_plugins[0]["enabled"] is False
    otel_config = otel_plugins[0]["config"]
    assert otel_config["collector_url"] == "http://langfuse-web:3000/api/public/otel/v1/traces"
    assert otel_config["protocol"] == "http"
    assert otel_config["headers"]["Authorization"] == "env.BIFROST_LANGFUSE_BEARER"
    assert otel_config["headers"]["langfuse-project-id"] == "env.BIFROST_LANGFUSE_PUBLIC_KEY"
    assert otel_config["headers"]["x-langfuse-ingestion-version"] == "4"


def test_langfuse_clickhouse_xml_configs() -> None:
    """All ClickHouse XML overrides must parse and satisfy the 26.8 projection sanity check."""
    xml_files = sorted((REPO_ROOT / "config" / "langfuse" / "clickhouse").rglob("*.xml"))
    assert len(xml_files) == 3

    pool_size = 0
    concurrency_ratio = 0
    for xml_file in xml_files:
        root = ET.parse(xml_file).getroot()  # noqa: S314 - trusted repo-local XML config
        assert root.tag == "clickhouse"
        pool_node = root.find("background_pool_size")
        ratio_node = root.find("background_merges_mutations_concurrency_ratio")
        if pool_node is not None and pool_node.text:
            pool_size = int(pool_node.text.strip())
        if ratio_node is not None and ratio_node.text:
            concurrency_ratio = int(ratio_node.text.strip())

    assert pool_size * concurrency_ratio >= 25


def test_searxng_settings_base_uses_valkey() -> None:
    """SearXNG base settings should use the non-deprecated valkey.url section."""
    text = (REPO_ROOT / "config" / "searxng" / "settings-base.yml").read_text(encoding="utf-8")
    assert "valkey:\n" in text.replace("\r\n", "\n")
    assert "valkey://redis:6379/0" in text
    assert not re.search(r"^redis:\s*$", text, re.MULTILINE)


def test_env_example_consistency() -> None:
    """Check .env.example for typos, swapped key prefixes, stale vars, and bad defaults."""
    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert "Bifropst" not in text
    assert 'LANGFUSE_SECRET_KEY="pk-lf-' not in text
    assert 'LANGFUSE_PUBLIC_KEY="sk-lf-' not in text
    assert "BIFROST_LANGFUSE_AUTH" not in text
    assert "BIFROST_LANGFUSE_PUBLIC_KEY=\n" in text
    assert "BIFROST_LANGFUSE_SECRET_KEY=\n" in text
    assert "--apply-langfuse" in text
    assert "<some-key>" not in text
    assert "# CUDA_VISIBLE_DEVICES=0\n" in text
    assert "\nCUDA_VISIBLE_DEVICES=" not in text
    assert "API_EXTERNAL_URL=http://localhost:8000/auth/v1\n" in text
    assert "PGRST_DB_SCHEMAS=public,graphql_public\n" in text
    assert "ENABLE_GOOGLE_SIGNUP" not in text
    assert "IMGPROXY_ENABLE_WEBP_DETECTION" not in text
    assert "SEARXNG_UWSGI_" not in text
    assert "http://localhost:8090" in text
    assert "http://localhost (port 80)" not in text


@pytest.mark.parametrize(
    ("public_key", "secret_key", "expect_error"),
    [
        ("", "", False),
        ("cmy4e94o30009uh07bfrci7dd", "sk-lf-valid-secret-1234", False),
        ("pk-lf-legacy-project", "sk-lf-valid-secret-1234", False),
        ("cmy4e94o30009uh07bfrci7dd", "", True),
        ("", "sk-lf-valid-secret-1234", True),
        ("sk-lf-swapped-public", "sk-lf-valid-secret-1234", True),
        ("cmy4e94o30009uh07bfrci7dd", "wrong-secret-prefix", True),
        ("<your-project-id>", "sk-lf-valid-secret-1234", True),
        ("cmy4e94o30009uh07bfrci7dd", "sk-lf-xxxxx", True),
        ("cmy4:bad", "sk-lf-valid-secret-1234", True),
        ("cmy4e94o30009uh07bfrci7dd", "sk-lf-with space", True),
    ],
)
def test_validate_langfuse_key_pair_cases(
    public_key: str,
    secret_key: str,
    expect_error: bool,
) -> None:
    """Raw Langfuse v4 key-pair validation must accept non-pk-lf IDs and never leak secrets."""
    message = start_services.validate_langfuse_key_pair(public_key, secret_key)
    assert (message is not None) is expect_error
    if message is not None:
        if len(secret_key) >= 8:
            assert secret_key not in message
        if len(public_key) >= 8:
            assert public_key not in message


def test_validate_env_file_rejects_empty_cuda_visible_devices(tmp_path: Path) -> None:
    """Empty CUDA_VISIBLE_DEVICES hides all GPUs and must exit 1."""
    env_file = tmp_path / ".env"
    env_file.write_text(_valid_env_text(CUDA_VISIBLE_DEVICES=""), encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        start_services.validate_env_file(environment="private", env_path=env_file)
    assert exc_info.value.code == 1


def test_validate_env_file_warns_without_leaking_values(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Placeholder secrets, legacy auth, and bad raw keys should warn without echoing values."""
    secret_marker = "cmy4e94o30009uh07bfrci7dd:sk-lf-never-print-me"
    bad_auth = "Basic " + base64.b64encode(secret_marker.encode("utf-8")).decode("ascii")
    bad_raw_secret = "wrong-raw-secret-never-print"
    env_file = tmp_path / ".env"
    env_file.write_text(
        _valid_env_text(
            REALTIME_DB_ENC_KEY="supabaserealtime",
            BIFROST_LANGFUSE_AUTH=bad_auth,
            BIFROST_LANGFUSE_PUBLIC_KEY="cmy4e94o30009uh07bfrci7dd",
            BIFROST_LANGFUSE_SECRET_KEY=bad_raw_secret,
            LANGFLOW_LANGFUSE_PUBLIC_KEY="cmy4e94o30009uh07bfrci7dd",
            LANGFUSE_BASE_URL="http://localhost:3000",
        ),
        encoding="utf-8",
    )

    start_services.validate_env_file(environment="private", env_path=env_file)
    stdout = capsys.readouterr().out
    assert "REALTIME_DB_ENC_KEY" in stdout
    assert "BIFROST_LANGFUSE_AUTH" in stdout
    assert "BIFROST_LANGFUSE_SECRET_KEY" in stdout
    assert "LANGFLOW_LANGFUSE_PUBLIC_KEY" in stdout
    assert "LANGFUSE_BASE_URL" in stdout
    assert "sk-lf-never-print-me" not in stdout
    assert bad_auth not in stdout
    assert bad_raw_secret not in stdout


def _write_sample_bifrost_config(
    repo_root: Path,
    *,
    otel_enabled: bool = False,
    collector_url: str = "http://langfuse-web:3000/api/public/otel/v1/traces",
) -> Path:
    """Create a minimal Bifrost config.json under ``repo_root`` for isolated tests."""
    config_path = repo_root / "bifrost" / "config.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "plugins": [
            {
                "name": "otel",
                "enabled": otel_enabled,
                "config": {
                    "collector_url": collector_url,
                    "headers": {
                        "Authorization": "env.BIFROST_LANGFUSE_BEARER",
                        "langfuse-project-id": "env.BIFROST_LANGFUSE_PUBLIC_KEY",
                        "x-langfuse-ingestion-version": "4",
                    },
                },
            }
        ]
    }
    config_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return config_path


def test_resolve_repo_file_rejects_escape(tmp_path: Path) -> None:
    """_resolve_repo_file must reject paths escaping repo_root."""
    outside = tmp_path.parent / "outside.json"
    with pytest.raises(ValueError, match="outside repository root"):
        start_services._resolve_repo_file(outside, repo_root=tmp_path)


def test_set_bifrost_otel_enabled_toggles_and_respects_dry_run(tmp_path: Path) -> None:
    """set_bifrost_otel_enabled should skip writes in dry_run mode and persist toggles otherwise."""
    config_path = _write_sample_bifrost_config(tmp_path, otel_enabled=False)

    assert (
        start_services.set_bifrost_otel_enabled(
            config_path, enabled=True, dry_run=True, repo_root=tmp_path
        )
        is True
    )
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is False

    assert (
        start_services.set_bifrost_otel_enabled(
            config_path, enabled=True, dry_run=False, repo_root=tmp_path
        )
        is True
    )
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is True
    assert (
        start_services.set_bifrost_otel_enabled(
            config_path, enabled=True, dry_run=False, repo_root=tmp_path
        )
        is False
    )


def test_apply_bifrost_langfuse_config_enables_and_recreates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Valid raw v4 keys must enable otel and recreate only the bifrost container."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        _valid_env_text(
            BIFROST_LANGFUSE_PUBLIC_KEY="cmy4e94o30009uh07bfrci7dd",
            BIFROST_LANGFUSE_SECRET_KEY="sk-lf-valid-secret-key-9999",
        ),
        encoding="utf-8",
    )
    config_path = _write_sample_bifrost_config(tmp_path, otel_enabled=False)
    captured_cmds: list[list[str]] = []

    monkeypatch.setattr(start_services, "_is_docker_daemon_running", lambda: True)
    monkeypatch.setattr(start_services, "_container_exists", lambda name: name == "bifrost")
    monkeypatch.setattr(start_services, "_is_container_running", lambda name: False)
    monkeypatch.setattr(
        start_services,
        "run_command",
        lambda cmd, cwd=None, check=True: captured_cmds.append(cmd),
    )

    rc = start_services.apply_bifrost_langfuse_config(
        environment="private",
        env_path=env_file,
        config_path=config_path,
        recreate_container=True,
        repo_root=tmp_path,
    )
    assert rc == 0
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is True
    assert len(captured_cmds) == 1
    assert captured_cmds[0][-5:] == ["up", "-d", "--no-deps", "--force-recreate", "bifrost"]
    stdout = capsys.readouterr().out
    assert "langfuse-web is not currently running" in stdout
    assert "sk-lf-valid-secret-key-9999" not in stdout


def test_apply_bifrost_langfuse_config_disables_when_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clearing both raw keys must flip otel.enabled back to false."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        _valid_env_text(
            BIFROST_LANGFUSE_PUBLIC_KEY="",
            BIFROST_LANGFUSE_SECRET_KEY="",
        ),
        encoding="utf-8",
    )
    config_path = _write_sample_bifrost_config(tmp_path, otel_enabled=True)
    monkeypatch.setattr(start_services, "_is_docker_daemon_running", lambda: False)

    rc = start_services.apply_bifrost_langfuse_config(
        environment="private",
        env_path=env_file,
        config_path=config_path,
        recreate_container=True,
        repo_root=tmp_path,
    )
    assert rc == 0
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is False


def test_apply_bifrost_langfuse_config_rejects_partial_or_invalid_keys(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Partial or invalid keys must fail fast with exit code 1 and leave config untouched."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        _valid_env_text(BIFROST_LANGFUSE_PUBLIC_KEY="cmy4e94o30009uh07bfrci7dd"),
        encoding="utf-8",
    )
    config_path = _write_sample_bifrost_config(tmp_path, otel_enabled=False)

    rc = start_services.apply_bifrost_langfuse_config(
        environment="private",
        env_path=env_file,
        config_path=config_path,
        recreate_container=True,
        repo_root=tmp_path,
    )
    assert rc == 1
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is False
    assert "must be set together" in capsys.readouterr().err


def test_apply_bifrost_langfuse_config_handles_dry_run_and_offline_docker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """dry_run must avoid file writes and container calls while printing planned actions."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        _valid_env_text(
            BIFROST_LANGFUSE_PUBLIC_KEY="cmy4e94o30009uh07bfrci7dd",
            BIFROST_LANGFUSE_SECRET_KEY="sk-lf-valid-secret-key-9999",
        ),
        encoding="utf-8",
    )
    config_path = _write_sample_bifrost_config(tmp_path, otel_enabled=False)

    rc_dry = start_services.apply_bifrost_langfuse_config(
        environment="private",
        env_path=env_file,
        config_path=config_path,
        recreate_container=True,
        dry_run=True,
        repo_root=tmp_path,
    )
    assert rc_dry == 0
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is False
    assert "[dry-run] Would run:" in capsys.readouterr().out

    monkeypatch.setattr(start_services, "_is_docker_daemon_running", lambda: False)
    rc_offline = start_services.apply_bifrost_langfuse_config(
        environment="private",
        env_path=env_file,
        config_path=config_path,
        recreate_container=True,
        dry_run=False,
        repo_root=tmp_path,
    )
    assert rc_offline == 0
    assert start_services.get_bifrost_otel_enabled(config_path, repo_root=tmp_path) is True
    assert "Docker daemon is not running" in capsys.readouterr().out


def test_set_bifrost_otel_enabled_upgrades_legacy_collector_url(tmp_path: Path) -> None:
    """Legacy /api/public/otel collector_url must be upgraded to /api/public/otel/v1/traces."""
    config_path = _write_sample_bifrost_config(
        tmp_path,
        otel_enabled=True,
        collector_url="http://langfuse-web:3000/api/public/otel",
    )

    assert (
        start_services.set_bifrost_otel_enabled(
            config_path, enabled=True, dry_run=True, repo_root=tmp_path
        )
        is True
    )
    assert (
        start_services.get_bifrost_otel_collector_url(config_path, repo_root=tmp_path)
        == "http://langfuse-web:3000/api/public/otel"
    )

    assert (
        start_services.set_bifrost_otel_enabled(
            config_path, enabled=True, dry_run=False, repo_root=tmp_path
        )
        is True
    )
    assert (
        start_services.get_bifrost_otel_collector_url(config_path, repo_root=tmp_path)
        == "http://langfuse-web:3000/api/public/otel/v1/traces"
    )
    assert (
        start_services.set_bifrost_otel_enabled(
            config_path, enabled=True, dry_run=False, repo_root=tmp_path
        )
        is False
    )


def test_main_rejects_dry_run_without_apply_langfuse(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--dry-run without --apply-langfuse must fail fast with exit code 1."""
    rc = start_services.main(["--dry-run"])
    assert rc == 1
    assert "--dry-run is only supported together with --apply-langfuse" in capsys.readouterr().err


def test_check_supabase_env_sync_ignores_optional_override_keys(tmp_path: Path) -> None:
    """Optional Supabase override-only keys must not produce false-positive sync warnings."""
    root_env = tmp_path / ".env"
    supa_example = tmp_path / ".env.example"
    root_env.write_text("POSTGRES_PASSWORD=abc\n", encoding="utf-8")
    supa_example.write_text(
        "POSTGRES_PASSWORD=x\nCERTBOT_EMAIL=a@b\nCOMPOSE_FILE=x\nMINIO_ROOT_USER=m\nPROXY_DOMAIN=d\nNEW_REQUIRED=1\n",
        encoding="utf-8",
    )

    missing = start_services.check_supabase_env_sync(
        env_path=root_env,
        supabase_example_path=supa_example,
    )
    assert missing == ["NEW_REQUIRED"]


def test_prepare_supabase_env_scopes_keys_and_strips_comments(tmp_path: Path) -> None:
    """prepare_supabase_env must copy only Supabase-referenced keys and never comments or app secrets."""
    supa_dir = tmp_path / "supabase" / "docker"
    supa_dir.mkdir(parents=True)
    (supa_dir / "docker-compose.yml").write_text(
        "services:\n  db:\n    environment:\n      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}\n      API_EXTERNAL_URL: ${API_EXTERNAL_URL}\n",
        encoding="utf-8",
    )
    root_env = tmp_path / ".env"
    root_env.write_text(
        "# personal comment password=should-not-copy\n"
        "POSTGRES_PASSWORD=pg-secret\n"
        "API_EXTERNAL_URL=http://localhost:8000/auth/v1\n"
        "N8N_ENCRYPTION_KEY=n8n-secret\n"
        "BIFROST_ENCRYPTION_KEY=bifrost-secret\n"
        "LANGFUSE_SALT=langfuse-secret\n",
        encoding="utf-8",
    )

    written = start_services.prepare_supabase_env(
        env_path=root_env,
        supabase_docker_dir=supa_dir,
    )
    assert written == ["POSTGRES_PASSWORD", "API_EXTERNAL_URL"]
    content = (supa_dir / ".env").read_text(encoding="utf-8")
    assert "POSTGRES_PASSWORD=pg-secret" in content
    assert "API_EXTERNAL_URL=http://localhost:8000/auth/v1" in content
    assert "should-not-copy" not in content
    assert "N8N_ENCRYPTION_KEY" not in content
    assert "BIFROST_ENCRYPTION_KEY" not in content
    assert "LANGFUSE_SALT" not in content


def test_docker_compose_config_private_and_public_resolve() -> None:
    """Resolved Compose configs must isolate ports strictly in both private and public modes."""
    if (
        not (REPO_ROOT / ".env").exists()
        or not (REPO_ROOT / "supabase" / "docker" / "docker-compose.yml").exists()
    ):
        pytest.skip("Requires local .env and cloned supabase/docker checkout.")

    compose_cmd = start_services.get_compose_cmd()
    probe = subprocess.run(
        [*compose_cmd, "version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=15,
    )
    if probe.returncode != 0:
        pytest.skip("Docker Compose CLI unavailable.")

    compose_env = {**os.environ, "STACK_CONTROL_TOKEN": "test-stack-control-token"}
    private_res = subprocess.run(
        [
            *compose_cmd,
            "-p",
            "localai",
            "-f",
            "docker-compose.yml",
            "-f",
            "docker-compose.override.private.yml",
            "--profile",
            "gpu-nvidia",
            "config",
            "--format",
            "json",
        ],
        cwd=REPO_ROOT,
        env=compose_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert private_res.returncode == 0, private_res.stderr
    private_data = json.loads(private_res.stdout)
    for service_name, service_cfg in private_data["services"].items():
        for port in service_cfg.get("ports") or []:
            assert port.get("host_ip") == "127.0.0.1", (
                f"Service '{service_name}' exposes non-loopback port in private mode: {port}"
            )

    public_res = subprocess.run(
        [
            *compose_cmd,
            "-p",
            "localai",
            "-f",
            "docker-compose.yml",
            "-f",
            "docker-compose.override.public.yml",
            "--profile",
            "gpu-nvidia",
            "config",
            "--format",
            "json",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert public_res.returncode == 0, public_res.stderr
    public_data = json.loads(public_res.stdout)
    exposed_public = {
        name: cfg["ports"] for name, cfg in public_data["services"].items() if cfg.get("ports")
    }
    assert set(exposed_public.keys()) == {"caddy"}


def test_init_env_file_generates_valid_env_without_leaking_secrets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """init_env_file must generate valid secrets, paired HS256 JWTs, and zero warnings."""
    import hashlib
    import hmac

    template = REPO_ROOT / ".env.example"
    output = tmp_path / ".env"

    populated = start_services.init_env_file(template_path=template, output_path=output)
    stdout = capsys.readouterr().out

    assert len(populated) == 25
    assert output.exists()
    parsed = start_services.parse_env_file(output)
    assert len(parsed["STACK_CONTROL_TOKEN"]) == 64

    # Confirm no generated secret value is printed to stdout.
    for key in populated:
        assert key in stdout
        value = parsed[key]
        if len(value) >= 8:
            assert value not in stdout

    # Exact format and length checks.
    assert len(parsed["ENCRYPTION_KEY"]) == 64
    assert parsed["ENCRYPTION_KEY"] != "0" * 64
    assert len(parsed["N8N_ENCRYPTION_KEY"]) == 64
    assert len(parsed["N8N_USER_MANAGEMENT_JWT_SECRET"]) == 64
    assert len(parsed["BIFROST_ENCRYPTION_KEY"]) == 64
    assert len(parsed["BIFROST_SETUP_TOKEN"]) == 64
    assert len(parsed["REALTIME_DB_ENC_KEY"]) == 16
    assert len(parsed["VAULT_ENC_KEY"]) == 32
    assert len(parsed["PG_META_CRYPTO_KEY"]) >= 32
    assert len(parsed["SECRET_KEY_BASE"]) >= 64
    assert len(parsed["S3_PROTOCOL_ACCESS_KEY_ID"]) == 32
    assert parsed["S3_PROTOCOL_ACCESS_KEY_ID"] != "625729a08b95bf1b7ff351a663f3a23c"
    assert len(parsed["S3_PROTOCOL_ACCESS_KEY_SECRET"]) == 64
    assert (
        parsed["S3_PROTOCOL_ACCESS_KEY_SECRET"]
        != "850181e4652dd023b7a98c58ae0d2d34bd487ee0cc3254aed6eda37307425907"
    )
    assert parsed["NEO4J_AUTH"].startswith("neo4j/")
    assert not any(char in parsed["POSTGRES_PASSWORD"] for char in "@%:/")

    # Verify ANON_KEY and SERVICE_ROLE_KEY HS256 signatures match JWT_SECRET.
    jwt_secret = parsed["JWT_SECRET"].encode("utf-8")
    for key, expected_role in (("ANON_KEY", "anon"), ("SERVICE_ROLE_KEY", "service_role")):
        header_b64, payload_b64, signature_b64 = parsed[key].split(".")
        expected_sig = start_services._base64url_encode(
            hmac.new(
                jwt_secret,
                f"{header_b64}.{payload_b64}".encode("ascii"),
                hashlib.sha256,
            ).digest()
        )
        assert signature_b64 == expected_sig
        pad = "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + pad))
        assert payload["role"] == expected_role
        assert payload["iss"] == "supabase"
        assert payload["exp"] > payload["iat"]

    # Generated .env must pass validate_env_file with zero warnings.
    start_services.validate_env_file(environment="private", env_path=output)
    validation_stdout = capsys.readouterr().out
    assert "Warning:" not in validation_stdout


def test_init_env_file_refuses_to_overwrite_existing_env(tmp_path: Path) -> None:
    """init_env_file must exit 1 and preserve an existing .env file."""
    template = REPO_ROOT / ".env.example"
    output = tmp_path / ".env"
    output.write_text("KEEP_ME=true\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        start_services.init_env_file(template_path=template, output_path=output)

    assert exc_info.value.code == 1
    assert output.read_text(encoding="utf-8") == "KEEP_ME=true\n"


def test_init_env_file_refuses_when_db_data_exists(tmp_path: Path) -> None:
    """init_env_file must exit 1 when persistent database directories are non-empty."""
    template = REPO_ROOT / ".env.example"
    output = tmp_path / ".env"
    db_data = tmp_path / "supabase" / "docker" / "volumes" / "db" / "data"
    db_data.mkdir(parents=True)
    (db_data / "PG_VERSION").write_text("17\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        start_services.init_env_file(template_path=template, output_path=output)

    assert exc_info.value.code == 1
    assert not output.exists()


def test_validate_env_file_warns_on_all_zero_encryption_key(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Default ENCRYPTION_KEY and S3 protocol demo keys must emit default-secret warnings."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        _valid_env_text(
            ENCRYPTION_KEY="0" * 64,
            S3_PROTOCOL_ACCESS_KEY_ID="625729a08b95bf1b7ff351a663f3a23c",
            S3_PROTOCOL_ACCESS_KEY_SECRET="850181e4652dd023b7a98c58ae0d2d34bd487ee0cc3254aed6eda37307425907",
        ),
        encoding="utf-8",
    )

    start_services.validate_env_file(environment="private", env_path=env_file)
    stdout = capsys.readouterr().out
    assert "ENCRYPTION_KEY" in stdout
    assert "S3_PROTOCOL_ACCESS_KEY_ID" in stdout
    assert "S3_PROTOCOL_ACCESS_KEY_SECRET" in stdout
    assert "0" * 64 not in stdout
    assert "625729a08b95bf1b7ff351a663f3a23c" not in stdout
    assert "850181e4652dd023b7a98c58ae0d2d34bd487ee0cc3254aed6eda37307425907" not in stdout


def test_profile_and_metrics_config_invariants() -> None:
    """Verify STACK_PROFILE empty default, Caddy exposure, and OLLAMA_URL wiring."""
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert "\nSTACK_PROFILE=\n" in env_example

    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert "STACK_PROFILE=${STACK_PROFILE:-}" in compose

    private_override = (
        (REPO_ROOT / "docker-compose.override.private.yml")
        .read_text(encoding="utf-8")
        .replace("\r\n", "\n")
    )
    assert "OLLAMA_URL=http://ollama:11434" in private_override
    assert "STACK_CONTROL_TOKEN=${STACK_CONTROL_TOKEN:?" in private_override
    assert "NODES_EXCLUDE=[]" in private_override
    assert "LANGFLOW_AUTO_LOGIN=${LANGFLOW_AUTO_LOGIN:-true}" in private_override
    assert "DOCKER_SOCKET_PROXY_VERSION:-lts" in private_override

    control_addon = (REPO_ROOT / "config" / "caddy" / "addons" / "private-control.caddy").read_text(
        encoding="utf-8"
    )
    assert "header_up X-Control-Token {$STACK_CONTROL_TOKEN}" in control_addon

    assert (
        "./config/caddy/addons/private-control.caddy:/etc/caddy/addons/dashboard-api/control.conf:ro"
        in private_override
    )
    assert "${DATA_DIR:-./data}/state:/state:rw" in private_override
    assert "./dashboard/state:" not in private_override

    caddyfile = (REPO_ROOT / "config" / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    assert "handle /state/*" not in caddyfile
    assert "root * /srv/runtime/dashboard" in caddyfile
    assert "(security_headers)" in caddyfile
    assert "file_server" in caddyfile
    assert "Granian" in caddyfile
    assert "uWSGI" not in caddyfile
    assert "\nDATA_DIR=./data\n" in env_example


def test_set_env_value_replaces_appends_and_preserves_comments(tmp_path: Path) -> None:
    """set_env_value must update existing keys, append missing ones, and preserve comments."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Keep this comment\nSTACK_PROFILE=\nOTHER_KEY=keep\n",
        encoding="utf-8",
    )

    start_services.set_env_value(env_file, "STACK_PROFILE", "gpu-nvidia", repo_root=tmp_path)
    content = env_file.read_text(encoding="utf-8")
    assert "# Keep this comment\n" in content
    assert "STACK_PROFILE=gpu-nvidia\n" in content
    assert "OTHER_KEY=keep\n" in content

    start_services.set_env_value(env_file, "STACK_PROFILE", "cpu", repo_root=tmp_path)
    assert "STACK_PROFILE=cpu\n" in env_file.read_text(encoding="utf-8")

    start_services.set_env_value(env_file, "NEW_KEY", "abc", repo_root=tmp_path)
    assert "NEW_KEY=abc\n" in env_file.read_text(encoding="utf-8")


def test_resolve_stack_profile_empty_env_behaviors(tmp_path: Path) -> None:
    """Empty STACK_PROFILE auto-writes explicit --profile, prompts when omitted, or exits non-TTY."""
    env_file = tmp_path / ".env"
    env_file.write_text("STACK_PROFILE=\n", encoding="utf-8")

    # --check never writes.
    profile, source = start_services.resolve_and_sync_stack_profile(
        "gpu-nvidia", env_file, read_only=True, repo_root=tmp_path
    )
    assert (profile, source) == ("gpu-nvidia", "cli (check)")
    assert start_services.parse_env_file(env_file).get("STACK_PROFILE") == ""

    # Explicit --profile writes automatically without prompting.
    profile, source = start_services.resolve_and_sync_stack_profile(
        "gpu-nvidia",
        env_file,
        read_only=False,
        interactive=False,
        prompt_fn=lambda _: pytest.fail("Should not prompt when --profile is given on empty .env"),
        repo_root=tmp_path,
    )
    assert (profile, source) == ("gpu-nvidia", "cli->.env")
    assert start_services.parse_env_file(env_file)["STACK_PROFILE"] == "gpu-nvidia"

    # Reset to empty: omitted --profile in non-interactive mode must fail.
    env_file.write_text("STACK_PROFILE=\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_info:
        start_services.resolve_and_sync_stack_profile(
            None, env_file, read_only=False, interactive=False, repo_root=tmp_path
        )
    assert exc_info.value.code == 1

    # Omitted --profile in interactive mode demands choice and writes it.
    answers = iter(["invalid", "2"])
    profile, source = start_services.resolve_and_sync_stack_profile(
        None,
        env_file,
        read_only=False,
        interactive=True,
        prompt_fn=lambda _: next(answers),
        repo_root=tmp_path,
    )
    assert (profile, source) == ("gpu-nvidia", "prompt->.env")
    assert start_services.parse_env_file(env_file)["STACK_PROFILE"] == "gpu-nvidia"


def test_resolve_stack_profile_mismatch_confirmation_and_cancel(tmp_path: Path) -> None:
    """Mismatch must cancel on decline/non-TTY and update .env only on explicit confirmation."""
    env_file = tmp_path / ".env"
    env_file.write_text("STACK_PROFILE=gpu-nvidia\n", encoding="utf-8")

    # Matching or omitted returns .env silently.
    assert start_services.resolve_and_sync_stack_profile(
        None, env_file, interactive=False, repo_root=tmp_path
    ) == ("gpu-nvidia", ".env")
    assert start_services.resolve_and_sync_stack_profile(
        "gpu-nvidia", env_file, interactive=False, repo_root=tmp_path
    ) == ("gpu-nvidia", ".env")

    # Non-TTY mismatch cancels without modifying .env.
    with pytest.raises(SystemExit) as exc_nontty:
        start_services.resolve_and_sync_stack_profile(
            "cpu", env_file, interactive=False, repo_root=tmp_path
        )
    assert exc_nontty.value.code == 1
    assert start_services.parse_env_file(env_file)["STACK_PROFILE"] == "gpu-nvidia"

    # Interactive decline cancels entire process without modifying .env.
    with pytest.raises(SystemExit) as exc_no:
        start_services.resolve_and_sync_stack_profile(
            "cpu", env_file, interactive=True, prompt_fn=lambda _: "n", repo_root=tmp_path
        )
    assert exc_no.value.code == 1
    assert start_services.parse_env_file(env_file)["STACK_PROFILE"] == "gpu-nvidia"

    # Interactive confirm updates .env and proceeds.
    profile, source = start_services.resolve_and_sync_stack_profile(
        "cpu", env_file, interactive=True, prompt_fn=lambda _: "s", repo_root=tmp_path
    )
    assert (profile, source) == ("cpu", "cli->.env")
    assert start_services.parse_env_file(env_file)["STACK_PROFILE"] == "cpu"


def test_parse_env_file_handles_utf8_bom_and_inline_comments(tmp_path: Path) -> None:
    """parse_env_file must strip UTF-8 BOM and unquoted inline comments."""
    env_file = tmp_path / ".env"
    env_file.write_bytes(b'\xef\xbb\xbfSTACK_PROFILE=cpu # inline note\nQUOTED="value # keep"\n')
    parsed = start_services.parse_env_file(env_file)
    assert parsed["STACK_PROFILE"] == "cpu"
    assert parsed["QUOTED"] == "value # keep"


def test_compose_var_pattern_captures_nested_defaults() -> None:
    """COMPOSE_VAR_PATTERN must extract both outer and inner vars from nested defaults."""
    sample = "port: ${API_GW_HTTP_PORT:-${KONG_HTTP_PORT:-8000}}\njwk: ${JWT_JWKS:-${JWT_SECRET}}"
    found = set(start_services.COMPOSE_VAR_PATTERN.findall(sample))
    assert {"API_GW_HTTP_PORT", "KONG_HTTP_PORT", "JWT_JWKS", "JWT_SECRET"} <= found


def test_ensure_bifrost_config_and_dashboard_config_generation(tmp_path: Path) -> None:
    """ensure_bifrost_config copies template; generate_dashboard_config escapes JSON and redacts public."""
    base_cfg = tmp_path / "config" / "bifrost" / "config.base.json"
    base_cfg.parent.mkdir(parents=True)
    base_cfg.write_text('{"plugins": [{"name": "otel", "enabled": false}]}\n', encoding="utf-8")
    runtime_cfg = tmp_path / "data" / "runtime" / "bifrost" / "config.json"

    assert (
        start_services.ensure_bifrost_config(
            runtime_cfg, base_cfg, repo_root=tmp_path, check_only=True
        )
        is False
    )
    assert not runtime_cfg.exists()
    assert (
        start_services.ensure_bifrost_config(
            runtime_cfg, base_cfg, repo_root=tmp_path, check_only=False
        )
        is True
    )
    assert runtime_cfg.exists()

    env_file = tmp_path / ".env"
    env_file.write_text(
        "STACK_PROFILE=gpu-nvidia\nDASHBOARD_HOSTNAME=hub.example.com\n"
        "N8N_HOSTNAME=n8n.example.com\nOLLAMA_HOSTNAME=ollama.example.com\n"
        'NEO4J_HOSTNAME=":8008"\nCUSTOM_QUOTE=ignored\n',
        encoding="utf-8",
    )
    priv_out = start_services.generate_dashboard_config(
        environment="private",
        env_path=env_file,
        output_path=tmp_path / "data" / "runtime" / "dashboard" / "config.json",
        repo_root=tmp_path,
    )
    priv_data = json.loads(priv_out.read_text(encoding="utf-8"))
    assert priv_data["stack_profile"] == "gpu-nvidia"
    assert priv_data["ollama"] == "ollama.example.com"

    pub_out = start_services.generate_dashboard_config(
        environment="public",
        env_path=env_file,
        output_path=tmp_path / "data" / "runtime" / "dashboard" / "config.json",
        repo_root=tmp_path,
    )
    pub_data = json.loads(pub_out.read_text(encoding="utf-8"))
    assert "stack_profile" not in pub_data
    assert "ollama" not in pub_data
    assert "neo4j" not in pub_data
    assert pub_data["dashboard"] == "hub.example.com"
    assert pub_data["n8n"] == "n8n.example.com"


def test_ensure_stack_control_token_appends_without_echoing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """ensure_stack_control_token must auto-generate missing tokens without printing them."""
    env_file = tmp_path / ".env"
    env_file.write_text("STACK_PROFILE=cpu\n", encoding="utf-8")

    assert (
        start_services.ensure_stack_control_token(env_file, repo_root=tmp_path, read_only=True)
        is False
    )
    assert "STACK_CONTROL_TOKEN" not in start_services.parse_env_file(env_file)

    assert start_services.ensure_stack_control_token(env_file, repo_root=tmp_path) is True
    token = start_services.parse_env_file(env_file)["STACK_CONTROL_TOKEN"]
    assert len(token) == 64
    assert token not in capsys.readouterr().out


def test_clone_supabase_repo_refuses_to_delete_initialized_db(tmp_path: Path) -> None:
    """clone_supabase_repo must abort instead of wiping supabase/ when PG data exists."""
    db_data = tmp_path / "supabase" / "docker" / "volumes" / "db" / "data"
    db_data.mkdir(parents=True)
    (db_data / "PG_VERSION").write_text("17\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        start_services.clone_supabase_repo(repo_root=tmp_path)
    assert exc_info.value.code == 1
    assert (db_data / "PG_VERSION").exists()


def test_prepare_supabase_env_writes_lf_line_endings(tmp_path: Path) -> None:
    """prepare_supabase_env must write LF line endings even on Windows."""
    supa_dir = tmp_path / "supabase" / "docker"
    supa_dir.mkdir(parents=True)
    (supa_dir / "docker-compose.yml").write_text(
        "x: ${API_GW_HTTP_PORT:-${KONG_HTTP_PORT:-8000}}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "API_GW_HTTP_PORT=8000\r\nKONG_HTTP_PORT=8000\r\nUNRELATED=secret\r\n", encoding="utf-8"
    )

    written = start_services.prepare_supabase_env(env_path=env_file, supabase_docker_dir=supa_dir)
    assert "API_GW_HTTP_PORT" in written
    assert "KONG_HTTP_PORT" in written
    assert "UNRELATED" not in written
    raw_bytes = (supa_dir / ".env").read_bytes()
    assert b"\r\n" not in raw_bytes


def test_resolve_data_dir_and_ensure_data_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """resolve_data_dir must handle defaults, relative paths, and external paths cleanly."""
    monkeypatch.delenv("DATA_DIR", raising=False)
    repo = tmp_path / "repo"
    repo.mkdir()
    env_file = repo / ".env"

    assert start_services.resolve_data_dir(env_file, repo_root=repo) == (repo / "data").resolve()

    env_file.write_text("DATA_DIR=./custom-data\n", encoding="utf-8")
    assert (
        start_services.resolve_data_dir(env_file, repo_root=repo)
        == (repo / "custom-data").resolve()
    )

    external = (tmp_path / "external-data").resolve()
    env_file.write_text(f"DATA_DIR={external}\n", encoding="utf-8")
    resolved_external = start_services.resolve_data_dir(env_file, repo_root=repo)
    assert resolved_external == external

    # check_only reports missing dirs without creating them.
    missing = start_services.ensure_data_directories(
        resolved_external, check_only=True, repo_root=repo
    )
    assert len(missing) == len(start_services.DATA_SUBDIRS)
    assert not resolved_external.exists()

    # Normal mode creates all expected subdirs idempotently.
    created = start_services.ensure_data_directories(
        resolved_external, check_only=False, repo_root=repo
    )
    assert len(created) == len(start_services.DATA_SUBDIRS)
    for rel_dir in start_services.DATA_SUBDIRS:
        assert (resolved_external / rel_dir).is_dir()
    assert (
        start_services.ensure_data_directories(resolved_external, check_only=False, repo_root=repo)
        == []
    )

    # External data_dir allows generating runtime dashboard config cleanly outside repo_root.
    dash_out = start_services.generate_dashboard_config(
        environment="private",
        env_path=env_file,
        output_path=start_services.dashboard_runtime_config_path(resolved_external),
        repo_root=repo,
        data_dir=resolved_external,
    )
    assert dash_out.exists()
    assert dash_out.parent == resolved_external / "runtime" / "dashboard"

    # Relative escape via DATA_DIR must still be rejected.
    env_file.write_text("DATA_DIR=../escape\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outside repository root"):
        start_services.resolve_data_dir(env_file, repo_root=repo)

    # Process environment overrides .env (matches Docker Compose precedence).
    env_file.write_text("DATA_DIR=./custom-data\n", encoding="utf-8")
    env_override = (tmp_path / "env-override").resolve()
    monkeypatch.setenv("DATA_DIR", str(env_override))
    assert start_services.resolve_data_dir(env_file, repo_root=repo) == env_override
    monkeypatch.delenv("DATA_DIR", raising=False)

    # Tilde paths must be rejected because Docker Compose does not expand '~'.
    for tilde_value in ("~", "~/myhub", "~\\myhub"):
        env_file.write_text(f"DATA_DIR={tilde_value}\n", encoding="utf-8")
        with pytest.raises(ValueError, match="tilde"):
            start_services.resolve_data_dir(env_file, repo_root=repo)


def test_generate_searxng_secret_key_uses_config_template_and_data_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """generate_searxng_secret_key must read config/searxng/, write data/runtime/searxng/, and reject symlinks."""
    base = tmp_path / "config" / "searxng" / "settings-base.yml"
    base.parent.mkdir(parents=True)
    base.write_text(
        'server:\n  secret_key: "ultrasecretkey"\nvalkey:\n  url: valkey://redis:6379/0\n',
        encoding="utf-8",
    )
    data_dir = tmp_path / "data"

    start_services.generate_searxng_secret_key(
        check_only=True, data_dir=data_dir, repo_root=tmp_path
    )
    target = data_dir / "runtime" / "searxng" / "settings.yml"
    assert not target.exists()

    start_services.generate_searxng_secret_key(
        check_only=False, data_dir=data_dir, repo_root=tmp_path
    )
    assert target.exists()
    rendered = target.read_text(encoding="utf-8")
    assert "ultrasecretkey" not in rendered
    assert "valkey://redis:6379/0" in rendered

    original_is_symlink = Path.is_symlink

    def fake_is_symlink(self: Path) -> bool:
        if self == target:
            return True
        return original_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    with pytest.raises(ValueError, match="symlink or junction"):
        start_services.generate_searxng_secret_key(
            check_only=True, data_dir=data_dir, repo_root=tmp_path
        )


def test_gitignore_consolidates_data_root() -> None:
    """Root .gitignore must ignore data/ without stale top-level runtime entries."""
    lines = {
        line.strip()
        for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert "data/" in lines
    assert "shared/" not in lines
    assert "neo4j/" not in lines
    assert "bifrost/config.json" not in lines
    assert "dashboard/config.json" not in lines
    assert "searxng/settings.yml" not in lines


def test_resolve_project_name_precedence_and_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Verify ``COMPOSE_PROJECT_NAME`` precedence and strict Compose name validation.

    Args:
        tmp_path: Temporary directory for isolated ``.env`` files.
        monkeypatch: Pytest environment variable fixture.

    """

    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    env_file = tmp_path / ".env"

    assert start_services.resolve_project_name(env_file, repo_root=tmp_path) == "localai"

    env_file.write_text("COMPOSE_PROJECT_NAME=\n", encoding="utf-8")
    assert start_services.resolve_project_name(env_file, repo_root=tmp_path) == "localai"

    env_file.write_text("COMPOSE_PROJECT_NAME=myhub\n", encoding="utf-8")
    assert start_services.resolve_project_name(env_file, repo_root=tmp_path) == "myhub"

    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "custom-stack_2")
    assert start_services.resolve_project_name(env_file, repo_root=tmp_path) == "custom-stack_2"

    for invalid_name in ("UpperCase", "-leading-dash", "_leading", "has space", "bad!name"):
        monkeypatch.setenv("COMPOSE_PROJECT_NAME", invalid_name)
        with pytest.raises(ValueError, match="COMPOSE_PROJECT_NAME"):
            start_services.resolve_project_name(env_file, repo_root=tmp_path)


def test_project_name_propagates_to_compose_volumes_dashboard_and_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Ensure custom ``COMPOSE_PROJECT_NAME`` flows through Compose CLI, volume hints, dashboard config, and private override.

    Args:
        tmp_path: Temporary directory for isolated config generation.
        monkeypatch: Pytest monkeypatch fixture.

    """

    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    cmd = start_services._build_compose_base_cmd(
        profile="cpu",
        environment="private",
        project_name="myhub",
    )
    assert cmd[cmd.index("-p") + 1] == "myhub"

    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        """Return fake Docker volume names under the custom project prefix."""

        return subprocess.CompletedProcess(
            args=["docker", "volume", "ls"],
            returncode=0,
            stdout="myhub_n8n_storage\nlocalai_n8n_storage\nmyhub_neo4j_data\n",
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert start_services._find_existing_docker_volumes("myhub") == [
        "myhub_n8n_storage",
        "myhub_neo4j_data",
    ]

    env_file = tmp_path / ".env"
    env_file.write_text(
        "COMPOSE_PROJECT_NAME=myhub\nSTACK_PROFILE=cpu\n",
        encoding="utf-8",
    )
    priv_out = start_services.generate_dashboard_config(
        environment="private",
        env_path=env_file,
        output_path=tmp_path / "data" / "runtime" / "dashboard" / "config.json",
        repo_root=tmp_path,
    )
    priv_data = json.loads(priv_out.read_text(encoding="utf-8"))
    assert priv_data["project_name"] == "myhub"

    pub_out = start_services.generate_dashboard_config(
        environment="public",
        env_path=env_file,
        output_path=tmp_path / "data" / "runtime" / "dashboard" / "config.json",
        repo_root=tmp_path,
    )
    pub_data = json.loads(pub_out.read_text(encoding="utf-8"))
    assert "project_name" not in pub_data

    override_text = (REPO_ROOT / "docker-compose.override.private.yml").read_text(encoding="utf-8")
    assert "COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-localai}" in override_text


def test_no_hardcoded_localai_string_literals_in_python_scripts() -> None:
    """
    Guard against hardcoded ``localai`` string literals leaking outside ``DEFAULT_PROJECT_NAME`` and docstrings.

    """

    import ast

    for script_name in ("start_services.py", "manage_services.py"):
        script_path = REPO_ROOT / script_name
        tree = ast.parse(script_path.read_text(encoding="utf-8"), filename=script_name)

        allowed_constant_ids: set[int] = set()
        docstring_ids: set[int] = set()

        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                docstring_ids.add(id(node.body[0].value))
            if (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "DEFAULT_PROJECT_NAME"
                    for target in node.targets
                )
                and isinstance(node.value, ast.Constant)
            ):
                allowed_constant_ids.add(id(node.value))
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "DEFAULT_PROJECT_NAME"
                and isinstance(node.value, ast.Constant)
            ):
                allowed_constant_ids.add(id(node.value))

        leaks: list[tuple[int, str]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            if id(node) in allowed_constant_ids or id(node) in docstring_ids:
                continue
            if "localai" in node.value.lower():
                leaks.append((node.lineno, node.value))

        assert not leaks, (
            f"Hardcoded 'localai' literal(s) found in {script_name} outside DEFAULT_PROJECT_NAME: "
            f"{leaks}"
        )


def test_comfyui_compose_assets_and_config_invariants(tmp_path: Path) -> None:
    """Verify ComfyUI Compose definitions, scripts, extra model paths, Caddy, and redaction."""
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
    for token in (
        "  comfyui_storage:\n",
        "  comfyui_models:\n",
        "  comfyui_custom_nodes:\n",
        "container_name: comfyui",
        "shm_size: ${COMFYUI_SHM_SIZE:-4g}",
        "aliases:\n        - comfyui",
        'entrypoint: ["bash", "/etc/myhub-comfyui/entrypoint-wrapper.sh"]',
        "- comfyui_storage:/root",
        "- comfyui_models:/root/ComfyUI/models",
        "- comfyui_custom_nodes:/root/ComfyUI/custom_nodes",
        "- ${DATA_DIR:-./data}/shared/media/input:/root/ComfyUI/input",
        "- ${DATA_DIR:-./data}/shared/media/output:/root/ComfyUI/output",
        "- ${DATA_DIR:-./data}/shared/media/workflows:/root/ComfyUI/user/default/workflows",
        "- ${DATA_DIR:-./data}/shared/media/models:/shared_models:ro",
        "- ./config/comfyui/entrypoint-wrapper.sh:/etc/myhub-comfyui/entrypoint-wrapper.sh:ro",
        "- ./config/comfyui/pre-start.sh:/root/user-scripts/pre-start.sh:ro",
        "- ./config/comfyui/extra_model_paths.yaml:/etc/myhub-comfyui/extra_model_paths.yaml:ro",
        "if command -v curl >/dev/null 2>&1; then curl -sf -m 3 http://127.0.0.1:8188/system_stats >/dev/null; else python3 -c",
        "  comfyui-cpu:\n",
        "  comfyui-gpu:\n",
        "  comfyui-gpu-amd:\n",
        "yanwk/comfyui-boot:${COMFYUI_CPU_TAG:-cpu}",
        "yanwk/comfyui-boot:${COMFYUI_NVIDIA_TAG:-cu130-megapak-pt211}",
        "yanwk/comfyui-boot:${COMFYUI_AMD_TAG:-rocm}",
        "COMFYUI_CUDA_VISIBLE_DEVICES=${COMFYUI_CUDA_VISIBLE_DEVICES:-}",
        "count: ${COMFYUI_GPU_COUNT:-all}",
        "OLLAMA_KEEP_ALIVE=${OLLAMA_KEEP_ALIVE:-10m}",
        "ENABLE_IMAGE_GENERATION=${OPEN_WEBUI_ENABLE_IMAGE_GENERATION:-true}",
        "IMAGE_GENERATION_ENGINE=${OPEN_WEBUI_IMAGE_GENERATION_ENGINE:-comfyui}",
        "COMFYUI_BASE_URL=${OPEN_WEBUI_COMFYUI_BASE_URL:-http://comfyui:8188}",
        "COMFYUI_HOSTNAME=${COMFYUI_HOSTNAME:-:8010}",
    ):
        assert token in compose, f"Missing expected ComfyUI Compose token: {token}"

    open_webui_section = compose.split("  open-webui:\n", 1)[1].split("  bifrost:\n", 1)[0]
    assert "depends_on:" not in open_webui_section
    assert "comfyui-gpu" not in open_webui_section

    private_override = (
        (REPO_ROOT / "docker-compose.override.private.yml")
        .read_text(encoding="utf-8")
        .replace("\r\n", "\n")
    )
    for svc in ("comfyui-cpu:", "comfyui-gpu:", "comfyui-gpu-amd:"):
        assert f"  {svc}\n    ports:\n      - 127.0.0.1:8188:8188" in private_override
    assert "COMFYUI_URL=http://comfyui:8188" in private_override

    gitattributes = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.sh text eol=lf" in gitattributes

    for sh_name in ("entrypoint-wrapper.sh", "pre-start.sh"):
        sh_path = REPO_ROOT / "config" / "comfyui" / sh_name
        assert sh_path.is_file()
        assert b"\r\n" not in sh_path.read_bytes(), f"{sh_name} must use LF line endings"

    wrapper = (REPO_ROOT / "config" / "comfyui" / "entrypoint-wrapper.sh").read_text(
        encoding="utf-8"
    )
    assert "COMFYUI_CUDA_VISIBLE_DEVICES" in wrapper
    assert 'export CUDA_VISIBLE_DEVICES="${trimmed_cuda}"' in wrapper
    assert "unset CUDA_VISIBLE_DEVICES" in wrapper
    assert "--extra-model-paths-config" in wrapper
    assert "/runner-scripts/entrypoint.sh" in wrapper

    pre_start = (REPO_ROOT / "config" / "comfyui" / "pre-start.sh").read_text(encoding="utf-8")
    assert "COMFYUI_INSTALL_MULTIGPU" in pre_start
    assert "GIT_TERMINAL_PROMPT=0" in pre_start
    assert "${TARGET_DIR}/.git" in pre_start
    assert "${TARGET_DIR}/__init__.py" in pre_start
    assert "https://github.com/pollockjj/ComfyUI-MultiGPU.git" in pre_start
    assert "/root/ComfyUI/custom_nodes/ComfyUI-MultiGPU" in pre_start

    extra_paths = (REPO_ROOT / "config" / "comfyui" / "extra_model_paths.yaml").read_text(
        encoding="utf-8"
    )
    for token in (
        "myhub_shared_models:",
        "base_path: /shared_models/",
        "is_default: false",
        "checkpoints:",
        "diffusion_models:",
        "unet/",
        "text_encoders:",
        "clip/",
        "clip_vision:",
        "configs:",
        "controlnet:",
        "embeddings:",
        "loras:",
        "upscale_models:",
        "vae:",
        "audio_encoders:",
        "model_patches:",
    ):
        assert token in extra_paths

    caddyfile = (REPO_ROOT / "config" / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    assert "# {$COMFYUI_HOSTNAME} {" in caddyfile
    assert "\n{$COMFYUI_HOSTNAME} {" not in caddyfile

    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for token in (
        ":8001-:8010",
        "# COMFYUI_HOSTNAME=comfyui.yourdomain.com",
        "# COMFYUI_GPU_COUNT=all",
        "# COMFYUI_CUDA_VISIBLE_DEVICES=",
        "# COMFYUI_SHM_SIZE=4g",
        "# COMFYUI_INSTALL_MULTIGPU=true",
        "# COMFYUI_NVIDIA_TAG=cu130-megapak-pt211",
        "# COMFYUI_AMD_TAG=rocm",
        "# COMFYUI_CPU_TAG=cpu",
        "# OPEN_WEBUI_ENABLE_IMAGE_GENERATION=true",
        "# OPEN_WEBUI_IMAGE_GENERATION_ENGINE=comfyui",
        "# OPEN_WEBUI_COMFYUI_BASE_URL=http://comfyui:8188",
    ):
        assert token in env_example

    for rel_dir in (
        "shared/media/input",
        "shared/media/output",
        "shared/media/workflows",
        "shared/media/models/checkpoints",
        "shared/media/models/diffusion_models",
        "shared/media/models/loras",
        "shared/media/models/vae",
        "shared/media/models/text_encoders",
        "shared/media/models/controlnet",
        "shared/media/models/upscale_models",
        "shared/media/models/embeddings",
    ):
        assert rel_dir in start_services.DATA_SUBDIRS
    assert "COMFYUI_HOSTNAME" in start_services.PUBLIC_HOSTNAME_KEYS
    assert ("comfyui", "COMFYUI_HOSTNAME") in start_services.DASHBOARD_CONFIG_MAP
    assert "comfyui" in start_services.COMMENTED_CADDY_DASHBOARD_KEYS
    assert "comfyui_models" in start_services.EXISTING_DATA_VOLUME_SUFFIXES

    env_file = tmp_path / ".env"
    env_file.write_text(
        "DASHBOARD_HOSTNAME=hub.example.com\nCOMFYUI_HOSTNAME=comfyui.example.com\n",
        encoding="utf-8",
    )
    priv_out = start_services.generate_dashboard_config(
        environment="private",
        env_path=env_file,
        output_path=tmp_path / "data" / "runtime" / "dashboard" / "config.json",
        repo_root=tmp_path,
    )
    assert json.loads(priv_out.read_text(encoding="utf-8"))["comfyui"] == "comfyui.example.com"
    pub_out = start_services.generate_dashboard_config(
        environment="public",
        env_path=env_file,
        output_path=tmp_path / "data" / "runtime" / "dashboard" / "config.json",
        repo_root=tmp_path,
    )
    assert "comfyui" not in json.loads(pub_out.read_text(encoding="utf-8"))

    index_html = (REPO_ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
    styles_css = (REPO_ROOT / "dashboard" / "styles.css").read_text(encoding="utf-8")
    app_js = (REPO_ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")
    assert "metric-comfyui-vram" in index_html
    assert "metric-comfyui-vram-sub" in index_html
    assert "repeat(auto-fit, minmax(185px, 1fr))" in styles_css
    assert ".ctrl-btn:disabled.is-unavailable" in styles_css
    assert "8 controllable" in app_js
    assert "existsCount" in app_js
    assert "Not active" in app_js
    assert "http://comfyui:8188" in app_js
    assert '"comfyui"' in app_js

    setup_doc = (REPO_ROOT / "docs" / "setup-tutorial.md").read_text(encoding="utf-8")
    assert "all 8 optional groups" in setup_doc
    assert "all 7 optional groups" not in setup_doc


def test_docker_compose_all_profiles_resolve() -> None:
    """All Compose profiles (gpu-nvidia, gpu-amd, cpu, none) must render cleanly."""
    if (
        not (REPO_ROOT / ".env").exists()
        or not (REPO_ROOT / "supabase" / "docker" / "docker-compose.yml").exists()
    ):
        pytest.skip("Requires local .env and cloned supabase/docker checkout.")

    compose_cmd = start_services.get_compose_cmd()
    probe = subprocess.run(
        [*compose_cmd, "version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=15,
    )
    if probe.returncode != 0:
        pytest.skip("Docker Compose CLI unavailable.")

    compose_env = {**os.environ, "STACK_CONTROL_TOKEN": "test-stack-control-token"}
    expected_comfyui_image = {
        "gpu-nvidia": "comfyui-gpu",
        "gpu-amd": "comfyui-gpu-amd",
        "cpu": "comfyui-cpu",
        "none": None,
    }
    for profile, expected_svc in expected_comfyui_image.items():
        cmd = [
            *compose_cmd,
            "-p",
            "localai",
            "-f",
            "docker-compose.yml",
            "-f",
            "docker-compose.override.private.yml",
        ]
        if profile != "none":
            cmd.extend(["--profile", profile])
        cmd.extend(["config", "--format", "json"])
        res = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            env=compose_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=30,
        )
        assert res.returncode == 0, f"Profile '{profile}' failed: {res.stderr}"
        services = json.loads(res.stdout)["services"]
        present_comfy = [name for name in services if name.startswith("comfyui-")]
        if expected_svc is None:
            assert present_comfy == []
        else:
            assert present_comfy == [expected_svc]


@pytest.mark.parametrize(
    ("environment", "expect_apply", "expected_timeout", "expected_label"),
    [
        ("private", False, 30, "Refreshed"),
        ("public", True, 300, "Applied"),
    ],
)
def test_refresh_optional_services_state_command_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    environment: str,
    expect_apply: bool,
    expected_timeout: int,
    expected_label: str,
) -> None:
    """
    Verify ``refresh_optional_services_state`` command args and timeout per environment.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        capsys: Pytest stdout/stderr capture fixture.
        environment: Target environment (``private`` or ``public``).
        expect_apply: Whether ``--apply-desired`` must be passed.
        expected_timeout: Expected subprocess timeout in seconds.
        expected_label: Expected stdout action verb on success.

    """

    captured: dict[str, object] = {}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        """Record subprocess arguments and simulate a successful sync run."""

        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    start_services.refresh_optional_services_state(environment=environment)

    expected_cmd = [
        sys.executable,
        str(REPO_ROOT / "manage_services.py"),
        "sync",
    ]
    if expect_apply:
        expected_cmd.append("--apply-desired")
    expected_cmd.extend(["--updated-by", "start_services"])

    assert captured["cmd"] == expected_cmd
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["timeout"] == expected_timeout
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["check"] is False
    assert (
        f"{expected_label} optional services state snapshot for dashboard."
        in capsys.readouterr().out
    )


def test_refresh_optional_services_state_warns_on_timeout_and_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify timeout and non-zero sync exits emit warnings without raising."""

    def raise_timeout(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        """Simulate ``manage_services.py sync`` exceeding the configured timeout."""

        timeout = kwargs["timeout"]
        assert timeout == 300
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=300)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    start_services.refresh_optional_services_state(environment="public")
    timeout_out = capsys.readouterr().out
    assert "Warning: Could not refresh optional services state snapshot:" in timeout_out
    assert "timed out after 300 seconds" in timeout_out

    def fail_sync(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        """Simulate a non-zero exit from ``manage_services.py sync``."""

        return subprocess.CompletedProcess(
            args=cmd, returncode=1, stdout="", stderr="corrupt state file"
        )

    monkeypatch.setattr(subprocess, "run", fail_sync)
    start_services.refresh_optional_services_state(environment="public")
    out = capsys.readouterr().out
    assert "Warning: Could not refresh optional services state snapshot: corrupt state file" in out
