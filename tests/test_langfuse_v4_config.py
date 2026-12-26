"""Configuration and consistency tests for the Langfuse v4 low-RAM upgrade."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import yaml

import manage_services
import start_services

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_compose() -> dict[str, Any]:
    """Load and parse the root docker-compose.yml file."""
    compose_path = REPO_ROOT / "docker-compose.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _env_to_dict(env_block: Any) -> dict[str, str]:
    """Normalize a Compose environment list or mapping into a string dictionary."""
    if isinstance(env_block, dict):
        return {str(key): "" if value is None else str(value) for key, value in env_block.items()}
    if isinstance(env_block, list):
        result: dict[str, str] = {}
        for item in env_block:
            entry = str(item)
            if "=" in entry:
                key, value = entry.split("=", 1)
                result[key] = value
            else:
                result[entry] = ""
        return result
    return {}


def test_clickhouse_xml_configs_are_valid_and_properly_scoped() -> None:
    """Validate ClickHouse XML syntax and ensure profiles stay exclusively under users.d."""
    config_files = [
        REPO_ROOT / "langfuse" / "clickhouse" / "config.d" / "low-memory.xml",
        REPO_ROOT / "langfuse" / "clickhouse" / "config.d" / "disable-logs.xml",
    ]
    user_profile_file = REPO_ROOT / "langfuse" / "clickhouse" / "users.d" / "low-memory-profile.xml"

    for path in [*config_files, user_profile_file]:
        assert path.is_file(), f"Missing ClickHouse XML file: {path}"
        root = ET.fromstring(path.read_text(encoding="utf-8"))  # noqa: S314 - trusted repo XML
        assert root.tag == "clickhouse"

    for path in config_files:
        root = ET.fromstring(path.read_text(encoding="utf-8"))  # noqa: S314 - trusted repo XML
        assert root.find("profiles") is None, f"<profiles> must live in users.d/, not {path.name}"
        assert root.find("max_insert_threads") is None, (
            f"<max_insert_threads> is a profile setting and must live in users.d/, not {path.name}"
        )

    user_root = ET.fromstring(user_profile_file.read_text(encoding="utf-8"))  # noqa: S314 - trusted repo XML
    assert user_root.find("./profiles/default/max_threads") is not None
    assert user_root.find("./profiles/default/max_insert_threads") is not None

    low_mem_root = ET.fromstring(config_files[0].read_text(encoding="utf-8"))  # noqa: S314 - trusted repo XML
    pool_size_el = low_mem_root.find("./background_pool_size")
    ratio_el = low_mem_root.find("./background_merges_mutations_concurrency_ratio")
    assert pool_size_el is not None
    assert pool_size_el.text is not None
    assert ratio_el is not None
    assert ratio_el.text is not None
    assert int(pool_size_el.text) * int(ratio_el.text) >= 25


def test_langfuse_v4_images_limits_and_overflow_config() -> None:
    """Verify Langfuse v4 images, ClickHouse 26.8-alpine tuning, and 4.25G RAM limits."""
    compose = _load_compose()
    services = compose["services"]

    web = services["langfuse-web"]
    worker = services["langfuse-worker"]
    clickhouse = services["clickhouse"]
    minio = services["minio"]
    postgres = services["postgres"]

    assert web["image"] == "langfuse/langfuse:4"
    assert worker["image"] == "langfuse/langfuse-worker:4"
    assert clickhouse["image"] == "clickhouse/clickhouse-server:26.8-alpine"

    assert web["deploy"]["resources"]["limits"] == {"cpus": "1.0", "memory": "1G"}
    assert worker["deploy"]["resources"]["limits"] == {"cpus": "1.0", "memory": "1G"}
    assert clickhouse["deploy"]["resources"]["limits"] == {"cpus": "1.0", "memory": "1536M"}
    assert postgres["deploy"]["resources"]["limits"] == {"cpus": "0.50", "memory": "512M"}
    assert minio["deploy"]["resources"]["limits"] == {"cpus": "0.50", "memory": "256M"}

    worker_env = _env_to_dict(worker["environment"])
    web_env = _env_to_dict(web["environment"])
    assert "LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED" in worker_env
    assert "LANGFUSE_OBSERVATION_FIELD_SIZE_LIMIT_BYTES" in worker_env
    assert "LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED" not in web_env

    expected_mounts = {
        "./langfuse/clickhouse/config.d/low-memory.xml:/etc/clickhouse-server/config.d/low-memory.xml:ro",
        "./langfuse/clickhouse/config.d/disable-logs.xml:/etc/clickhouse-server/config.d/disable-logs.xml:ro",
        "./langfuse/clickhouse/users.d/low-memory-profile.xml:/etc/clickhouse-server/users.d/low-memory-profile.xml:ro",
    }
    assert expected_mounts.issubset(set(clickhouse["volumes"]))
    assert clickhouse["ulimits"]["nofile"] == {"soft": 262144, "hard": 262144}
    assert clickhouse["healthcheck"]["test"] == [
        "CMD",
        "wget",
        "--spider",
        "-q",
        "http://127.0.0.1:8123/ping",
    ]


def test_langfuse_container_names_match_manage_services() -> None:
    """Ensure Compose container_name values stay aligned with manage_services.SERVICE_GROUPS."""
    services = _load_compose()["services"]
    compose_names = {
        services["postgres"]["container_name"],
        services["clickhouse"]["container_name"],
        services["minio"]["container_name"],
        services["langfuse-web"]["container_name"],
        services["langfuse-worker"]["container_name"],
    }
    managed_names = set(manage_services.SERVICE_GROUPS["langfuse"].containers)
    assert compose_names == managed_names


def test_litellm_and_langflow_opt_in_tracing_wiring() -> None:
    """Verify optional Langfuse v4 tracing env vars and commented default callback."""
    services = _load_compose()["services"]

    litellm_env = _env_to_dict(services["litellm"]["environment"])
    assert litellm_env["LANGFUSE_PUBLIC_KEY"] == "${LITELLM_LANGFUSE_PUBLIC_KEY:-}"
    assert litellm_env["LANGFUSE_SECRET_KEY"] == "${LITELLM_LANGFUSE_SECRET_KEY:-}"
    assert litellm_env["LANGFUSE_OTEL_HOST"] == "${LANGFUSE_OTEL_HOST:-http://langfuse-web:3000}"
    assert litellm_env["LITELLM_OTEL_V2"] == "${LITELLM_OTEL_V2:-true}"
    assert (
        litellm_env["LITELLM_OTEL_LANGFUSE_SPAN_SCOPE"]
        == "${LITELLM_OTEL_LANGFUSE_SPAN_SCOPE:-llm_only}"
    )

    langflow_env = _env_to_dict(services["langflow"]["environment"])
    assert langflow_env["LANGFUSE_PUBLIC_KEY"] == "${LANGFLOW_LANGFUSE_PUBLIC_KEY:-}"
    assert langflow_env["LANGFUSE_SECRET_KEY"] == "${LANGFLOW_LANGFUSE_SECRET_KEY:-}"
    assert langflow_env["LANGFUSE_BASE_URL"] == "${LANGFUSE_BASE_URL:-http://langfuse-web:3000}"

    litellm_config_text = (REPO_ROOT / "litellm" / "config.yaml").read_text(encoding="utf-8")
    litellm_config = yaml.safe_load(litellm_config_text)
    assert "callbacks" not in litellm_config.get("litellm_settings", {})
    assert '# callbacks: ["langfuse_otel"]' in litellm_config_text


def test_env_example_and_observability_guide_present() -> None:
    """Ensure .env.example documents the new Langfuse v4 keys and the guide exists."""
    env_keys = start_services.parse_env_file(str(REPO_ROOT / ".env.example"))
    for key in (
        "LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED",
        "LITELLM_LANGFUSE_PUBLIC_KEY",
        "LITELLM_LANGFUSE_SECRET_KEY",
        "LANGFLOW_LANGFUSE_PUBLIC_KEY",
        "LANGFLOW_LANGFUSE_SECRET_KEY",
    ):
        assert key in env_keys

    guide_path = REPO_ROOT / "docs" / "langfuse-v4-observability.md"
    assert guide_path.is_file()
    guide_text = guide_path.read_text(encoding="utf-8")
    assert "x-langfuse-ingestion-version: 4" in guide_text
    assert "langfuse_otel" in guide_text
