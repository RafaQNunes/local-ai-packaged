#!/usr/bin/env python3
"""
Independent CLI and private HTTP control API for optional MyHub services.

This module manages eight optional service groups without modifying
``docker-compose.yml`` or ``.env``:

- ``neo4j``: ``localai-neo4j-1``
- ``langflow``: ``langflow``
- ``qdrant``: ``qdrant``
- ``langfuse``: stage 1 (``langfuse-postgres``, ``langfuse-clickhouse``,
  ``langfuse-minio``) followed by stage 2 (``langfuse-web``,
  ``langfuse-worker``). The shared ``redis`` container is explicitly excluded
  so ``searxng`` remains unaffected.
- ``open-webui``: ``open-webui``
- ``n8n``: ``n8n``
- ``supabase-extras``: stage 1 (``supabase-imgproxy``, ``supabase-meta``,
  ``realtime-dev.supabase-realtime``, ``supabase-edge-functions``) followed by
  stage 2 (``supabase-storage``, ``supabase-studio``). Core Supabase
  containers (``db``, ``pooler``, ``envoy``, ``rest``, ``auth``) remain
  protected so Postgres, API, and n8n keep running.
- ``comfyui``: ``comfyui`` (profile-scoped, desired ``False`` by default)

It supports two execution modes:

- Host CLI (default): uses the local ``docker`` binary.
- Private API server (``serve``): exposes a minimal stdlib HTTP API intended
  to run behind Caddy in private mode against ``docker-socket-proxy``.
  Includes a read-only cached ``GET /api/control/metrics`` endpoint for live
  container status, CPU/RAM usage, detected hardware profile, Ollama VRAM, and
  ComfyUI VRAM.

"""


# %% [markdown]
# # `manage_services.py` — Optional Service Groups CLI & Private Control API
#
# Manages the eight optional MyHub (`localai`) service groups independently via
# host Docker CLI or the private `stack-control` HTTP API behind Caddy and
# `docker-socket-proxy`.

# %% 0.1 Imports
from __future__ import annotations

import argparse
import contextlib
import hmac
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, quote, urlparse

# %% [markdown]
# ## 1. Constants & Defaults
#
# Project identifiers, default state-file resolution, timeouts, headers, and unit tables.

# %% 1.1 Project & Schema Constants
DEFAULT_PROJECT_NAME = "localai"
PROJECT_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
SCHEMA_VERSION = 1


# %% 1.2 _read_env_value
def _read_env_value(key_name: str, repo_root: Path | None = None) -> str:
    """
    Read a setting using Docker Compose precedence (env var > root ``.env``).

    Args:
        key_name: Environment variable name to look up.
        repo_root: Optional repository root directory override.

    Returns:
        Stripped setting value, or an empty string if unset.

    """

    raw_value = os.environ.get(key_name, "").strip()
    if raw_value:
        return raw_value

    root = (Path(__file__).resolve().parent if repo_root is None else repo_root).resolve()
    env_file = root / ".env"
    if not env_file.is_file():
        return ""

    with contextlib.suppress(OSError):
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            if key.strip() != key_name:
                continue
            cleaned = value.strip()
            if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
                cleaned = cleaned[1:-1]
            elif " #" in cleaned:
                cleaned = cleaned.split(" #", 1)[0].rstrip()
            return cleaned.strip()
    return ""


# %% 1.3 resolve_project_name
def resolve_project_name(repo_root: Path | None = None) -> str:
    """
    Resolve and validate the Docker Compose project name from ``COMPOSE_PROJECT_NAME``.

    Precedence matches Docker Compose: shell environment variable > root ``.env``
    > ``DEFAULT_PROJECT_NAME`` (``localai``).

    Args:
        repo_root: Optional repository root directory override.

    Returns:
        Validated Compose project name.

    Raises:
        ValueError: If ``COMPOSE_PROJECT_NAME`` does not match ``^[a-z0-9][a-z0-9_-]*$``.

    """

    raw_value = _read_env_value("COMPOSE_PROJECT_NAME", repo_root=repo_root)
    if not raw_value:
        return DEFAULT_PROJECT_NAME
    if not PROJECT_NAME_PATTERN.fullmatch(raw_value):
        raise ValueError(
            f"Invalid COMPOSE_PROJECT_NAME '{raw_value}': must match "
            "'^[a-z0-9][a-z0-9_-]*$' (lowercase letters, digits, hyphens, or underscores; "
            "must start with a letter or digit)."
        )
    return raw_value


PROJECT_NAME = resolve_project_name()


# %% 1.4 _resolve_default_state_file
def _resolve_default_state_file(repo_root: Path | None = None) -> Path:
    """
    Resolve the default host-CLI state snapshot path from ``DATA_DIR`` (env > ``.env`` > ``./data``).

    Matches Docker Compose variable precedence. Inside ``stack-control``,
    ``STATE_FILE=/state/services-state.json`` takes precedence via CLI defaults.

    Args:
        repo_root: Optional repository root directory override.

    Returns:
        Resolved path to ``<data_dir>/state/services-state.json``.

    Raises:
        ValueError: If ``DATA_DIR`` uses ``~``.

    """

    root = (Path(__file__).resolve().parent if repo_root is None else repo_root).resolve()
    raw_data_dir = _read_env_value("DATA_DIR", repo_root=root) or "data"
    if raw_data_dir == "~" or raw_data_dir.startswith(("~/", "~\\")):
        raise ValueError(
            "DATA_DIR cannot use '~' because Docker Compose does not expand tilde paths; "
            "use a relative path (e.g., './data') or an explicit absolute path."
        )
    candidate = Path(raw_data_dir)
    resolved_data = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    return resolved_data / "state" / "services-state.json"


# %% 1.3 Network, Timeout & Security Defaults
DEFAULT_STATE_FILE = _resolve_default_state_file()
DEFAULT_PROXY_URL = "http://docker-socket-proxy:2375"
DEFAULT_OLLAMA_URL = "http://ollama:11434"
DEFAULT_COMFYUI_URL = "http://comfyui:8188"
DEFAULT_LISTEN_HOST = "0.0.0.0"  # noqa: S104 - container listens on private Docker network
DEFAULT_LISTEN_PORT = 8095
DEFAULT_HEALTH_TIMEOUT_SECONDS = 90
DEFAULT_HEALTH_POLL_SECONDS = 2.0
DEFAULT_STOP_TIMEOUT_SECONDS = 15
DEFAULT_HTTP_TIMEOUT_SECONDS = 30.0
DEFAULT_CLI_TIMEOUT_SECONDS = 60.0
DEFAULT_OLLAMA_TIMEOUT_SECONDS = 3.0
DEFAULT_COMFYUI_TIMEOUT_SECONDS = 3.0
DEFAULT_METRICS_CACHE_SECONDS = 15.0
MIN_FORCE_REFRESH_INTERVAL_SECONDS = 2.0
MAX_REQUEST_BODY_BYTES = 16 * 1024
CONTROL_TOKEN_HEADER = "X-Control-Token"
CSRF_HEADER = "X-MyHub-Control"
STATS_MAX_WORKERS = 8
MIN_HEALTH_POLL_SECONDS = 0.05

# %% 1.4 Profile & Size Parsing Constants
OLLAMA_SERVICE_TO_PROFILE: dict[str, str] = {
    "ollama-gpu": "gpu-nvidia",
    "ollama-cpu": "cpu",
    "ollama-gpu-amd": "gpu-amd",
}
COMFYUI_SERVICE_TO_PROFILE: dict[str, str] = {
    "comfyui-gpu": "gpu-nvidia",
    "comfyui-cpu": "cpu",
    "comfyui-gpu-amd": "gpu-amd",
}
BYTE_UNIT_MULTIPLIERS: dict[str, float] = {
    "b": 1,
    "kb": 1000,
    "mb": 1000**2,
    "gb": 1000**3,
    "tb": 1000**4,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
    "tib": 1024**4,
}
HUMAN_BYTES_PATTERN = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]+)\s*$")


# %% [markdown]
# ## 2. Service Group Catalog & Guards
#
# Group definitions, allowed/excluded container sets, custom error type, and backend protocol.


# %% 2.1 ServiceGroup
@dataclass(frozen=True)
class ServiceGroup:
    """
    Definition of an optional service group and its startup stages.

    """

    name: str
    label: str
    description: str
    start_stages: tuple[tuple[str, ...], ...]
    dashboard_services: tuple[str, ...]
    wait_for_health: bool = False
    default_desired: bool = True
    profile_scoped: bool = False

    @property
    def containers(self) -> tuple[str, ...]:
        """
        Return all container names belonging to this group in start order.

        """

        return tuple(name for stage in self.start_stages for name in stage)

    @property
    def stop_stages(self) -> tuple[tuple[str, ...], ...]:
        """
        Return stages in reverse order for graceful shutdown.

        """

        return tuple(reversed(self.start_stages))


# %% 2.2 build_service_groups & SERVICE_GROUPS Catalog
def build_service_groups(project_name: str = PROJECT_NAME) -> dict[str, ServiceGroup]:
    """
    Build the optional service group catalog for the given Compose project name.

    Args:
        project_name: Compose project name used for unnamed containers (e.g., ``neo4j``).

    Returns:
        Mapping of group names to ``ServiceGroup`` definitions.

    """

    return {
        "neo4j": ServiceGroup(
            name="neo4j",
            label="Neo4j",
            description="Knowledge graph database (GraphRAG / LightRAG).",
            start_stages=((f"{project_name}-neo4j-1",),),
            dashboard_services=("neo4j",),
        ),
        "langflow": ServiceGroup(
            name="langflow",
            label="Langflow",
            description="Visual low-code RAG and agent flow builder.",
            start_stages=(("langflow",),),
            dashboard_services=("langflow",),
        ),
        "qdrant": ServiceGroup(
            name="qdrant",
            label="Qdrant",
            description="High-performance vector database.",
            start_stages=(("qdrant",),),
            dashboard_services=("qdrant",),
        ),
        "langfuse": ServiceGroup(
            name="langfuse",
            label="Langfuse (+MinIO)",
            description="Observability stack (Postgres, ClickHouse, MinIO, Web, Worker); excludes shared Redis.",
            start_stages=(
                ("langfuse-postgres", "langfuse-clickhouse", "langfuse-minio"),
                ("langfuse-web", "langfuse-worker"),
            ),
            dashboard_services=("langfuse", "minio"),
            wait_for_health=True,
        ),
        "open-webui": ServiceGroup(
            name="open-webui",
            label="Open WebUI",
            description="Chat UI for local Ollama models and Bifrost gateway.",
            start_stages=(("open-webui",),),
            dashboard_services=("open-webui",),
        ),
        "n8n": ServiceGroup(
            name="n8n",
            label="n8n",
            description="Workflow automation and AI agent orchestration (pauses webhooks and crons when stopped).",
            start_stages=(("n8n",),),
            dashboard_services=("n8n",),
        ),
        "supabase-extras": ServiceGroup(
            name="supabase-extras",
            label="Supabase Extras",
            description="Studio, Storage, Realtime, Edge Functions, Meta, and Imgproxy; keeps DB/Pooler/REST/Auth running.",
            start_stages=(
                (
                    "supabase-imgproxy",
                    "supabase-meta",
                    "realtime-dev.supabase-realtime",
                    "supabase-edge-functions",
                ),
                ("supabase-storage", "supabase-studio"),
            ),
            dashboard_services=("supabase",),
            wait_for_health=True,
        ),
        "comfyui": ServiceGroup(
            name="comfyui",
            label="ComfyUI",
            description="Node-based image, video, and audio generation UI (multi-profile GPU/CPU).",
            start_stages=(("comfyui",),),
            dashboard_services=("comfyui",),
            default_desired=False,
            profile_scoped=True,
        ),
    }


SERVICE_GROUPS: dict[str, ServiceGroup] = build_service_groups(PROJECT_NAME)

# %% 2.3 Container Allow/Exclude Lists
ALLOWED_CONTAINERS: frozenset[str] = frozenset(
    container for group in SERVICE_GROUPS.values() for container in group.containers
)
EXCLUDED_SHARED_CONTAINERS: frozenset[str] = frozenset(
    {
        "redis",
        "caddy",
        "db",
        "supabase-db",
        "supabase-pooler",
        "supabase-envoy",
        "supabase-rest",
        "supabase-auth",
        "bifrost",
        "stack-control",
        "docker-socket-proxy",
    }
)


# %% 2.4 ControlError
class ControlError(RuntimeError):
    """
    Raised when a service control request fails validation or execution.

    Args:
        message: Human-readable error message.
        status_code: Preferred HTTP status code when returned by the API server.

    """

    def __init__(self, message: str, *, status_code: int = int(HTTPStatus.BAD_GATEWAY)) -> None:
        """
        Initialize the error with a message and HTTP status code.

        """

        super().__init__(message)
        self.status_code = status_code


# %% 2.5 ContainerBackend Protocol
class ContainerBackend(Protocol):
    """
    Backend protocol for inspecting, starting, stopping, and collecting metrics.

    """

    def inspect_container(self, container_name: str) -> dict[str, Any] | None:
        """
        Return raw Docker inspect JSON for ``container_name``, or ``None`` if missing.

        """

    def start_container(self, container_name: str) -> None:
        """
        Start an existing container by name.

        """

    def stop_container(self, container_name: str, timeout_seconds: int) -> None:
        """
        Stop a running container by name with a graceful timeout.

        """

    def collect_container_metrics(self) -> dict[str, dict[str, Any]]:
        """
        Return read-only status and CPU/RAM metrics keyed by container name.

        """


# %% [markdown]
# ## 3. Container Inspection & Metrics Helpers
#
# Container whitelist/project validation, state normalization, CPU/RAM math, and Ollama VRAM query.


# %% 3.1 _validate_container_allowed
def _validate_container_allowed(container_name: str) -> None:
    """
    Ensure ``container_name`` belongs to the optional-group whitelist.

    """

    if container_name in EXCLUDED_SHARED_CONTAINERS or container_name not in ALLOWED_CONTAINERS:
        raise ControlError(
            f"Container '{container_name}' is not allowed for optional control.",
            status_code=int(HTTPStatus.BAD_REQUEST),
        )


# %% 3.2 _validate_project_label
def _validate_project_label(container_name: str, inspect_data: dict[str, Any]) -> None:
    """
    Ensure the inspected container belongs to the ``localai`` Compose project.

    """

    config = inspect_data.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    project = labels.get("com.docker.compose.project") if isinstance(labels, dict) else None
    if project != PROJECT_NAME:
        raise ControlError(
            f"Refusing to control '{container_name}': expected Compose project '{PROJECT_NAME}', "
            f"found '{project}'.",
            status_code=int(HTTPStatus.FORBIDDEN),
        )


# %% 3.3 _extract_container_state
def _extract_container_state(inspect_data: dict[str, Any] | None) -> dict[str, Any]:
    """
    Normalize Docker inspect data into a compact status dictionary.

    """

    if inspect_data is None:
        return {
            "exists": False,
            "status": "missing",
            "running": False,
            "health": None,
            "project_match": False,
        }

    raw_state = inspect_data.get("State")
    state: dict[str, Any] = raw_state if isinstance(raw_state, dict) else {}
    raw_config = inspect_data.get("Config")
    config: dict[str, Any] = raw_config if isinstance(raw_config, dict) else {}
    raw_labels = config.get("Labels")
    labels: dict[str, Any] = raw_labels if isinstance(raw_labels, dict) else {}
    raw_health = state.get("Health")
    health_obj: dict[str, Any] | None = raw_health if isinstance(raw_health, dict) else None

    raw_status = str(state.get("Status") or "unknown").lower()
    running = bool(state.get("Running", raw_status == "running"))
    health = (
        str(health_obj.get("Status")).lower() if health_obj and health_obj.get("Status") else None
    )
    project_match = labels.get("com.docker.compose.project") == PROJECT_NAME

    return {
        "exists": True,
        "status": raw_status,
        "running": running,
        "health": health,
        "project_match": project_match,
    }


# %% 3.4 _summarize_group_status
def _summarize_group_status(container_states: dict[str, dict[str, Any]]) -> str:
    """
    Compute aggregate group state from individual container states.

    """

    states = list(container_states.values())
    if not states or all(not item["exists"] for item in states):
        return "missing"
    running_count = sum(1 for item in states if item["running"])
    if running_count == len(states):
        return "running"
    if running_count == 0:
        return "stopped"
    return "partial"


# %% 3.4b _is_group_in_sync
def _is_group_in_sync(group: ServiceGroup, actual_status: str, want_running: bool) -> bool:
    """
    Determine whether a group's observed status matches its desired running flag.

    Profile-scoped groups (such as ``comfyui``) treat ``missing`` as in sync when
    ``want_running`` is ``False`` so ``--profile none`` stacks do not report drift.

    Args:
        group: Optional service group definition.
        actual_status: Aggregated group status (``running``, ``stopped``, ``partial``, or ``missing``).
        want_running: Persisted desired running flag.

    Returns:
        bool: ``True`` when the observed state satisfies ``want_running``.

    """

    if want_running:
        return actual_status == "running"
    if group.profile_scoped:
        return actual_status in {"stopped", "missing"}
    return actual_status == "stopped"


# %% 3.5 _compute_cpu_percent
def _compute_cpu_percent(stats: dict[str, Any]) -> float:
    """
    Calculate Docker container CPU percentage from a single stats snapshot.

    """

    cpu_stats = stats.get("cpu_stats")
    precpu_stats = stats.get("precpu_stats")
    if not isinstance(cpu_stats, dict) or not isinstance(precpu_stats, dict):
        return 0.0

    cpu_usage = cpu_stats.get("cpu_usage")
    pre_usage = precpu_stats.get("cpu_usage")
    if not isinstance(cpu_usage, dict) or not isinstance(pre_usage, dict):
        return 0.0

    total_now = cpu_usage.get("total_usage")
    total_prev = pre_usage.get("total_usage")
    sys_now = cpu_stats.get("system_cpu_usage")
    sys_prev = precpu_stats.get("system_cpu_usage")
    if not all(isinstance(v, (int, float)) for v in (total_now, total_prev, sys_now, sys_prev)):
        return 0.0

    cpu_delta = float(total_now) - float(total_prev)
    system_delta = float(sys_now) - float(sys_prev)
    if cpu_delta <= 0.0 or system_delta <= 0.0:
        return 0.0

    online_cpus_raw = cpu_stats.get("online_cpus")
    percpu = cpu_usage.get("percpu_usage")
    if isinstance(online_cpus_raw, (int, float)) and online_cpus_raw > 0:
        online_cpus = float(online_cpus_raw)
    elif isinstance(percpu, list) and percpu:
        online_cpus = float(len(percpu))
    else:
        online_cpus = 1.0

    return round((cpu_delta / system_delta) * online_cpus * 100.0, 2)


# %% 3.6 _compute_mem_bytes
def _compute_mem_bytes(stats: dict[str, Any]) -> tuple[int, int | None]:
    """
    Extract effective RAM usage (``usage - inactive_file``) and limit in bytes.

    """

    mem_stats = stats.get("memory_stats")
    if not isinstance(mem_stats, dict):
        return 0, None

    usage_raw = mem_stats.get("usage")
    usage = int(usage_raw) if isinstance(usage_raw, (int, float)) else 0
    sub_stats = mem_stats.get("stats")
    inactive_file = 0
    if isinstance(sub_stats, dict):
        raw_inactive = sub_stats.get("inactive_file")
        if not isinstance(raw_inactive, (int, float)):
            raw_inactive = sub_stats.get("total_inactive_file")
        if isinstance(raw_inactive, (int, float)):
            inactive_file = int(raw_inactive)

    used_bytes = max(0, usage - inactive_file)
    limit_raw = mem_stats.get("limit")
    limit_bytes = int(limit_raw) if isinstance(limit_raw, (int, float)) and limit_raw > 0 else None
    return used_bytes, limit_bytes


# %% 3.7 _parse_human_bytes
def _parse_human_bytes(raw: str) -> int:
    """
    Parse a human-readable Docker size token (e.g., ``308.7MiB``) into integer bytes.

    """

    match = HUMAN_BYTES_PATTERN.match(raw)
    if not match:
        return 0
    number = float(match.group(1))
    unit = match.group(2).lower()
    multiplier = BYTE_UNIT_MULTIPLIERS.get(unit, 1.0)
    return max(0, int(number * multiplier))


# %% 3.8 _parse_health_from_status_text
def _parse_health_from_status_text(status_text: str) -> str | None:
    """
    Extract container health string from ``docker ps`` status text if present.

    """

    lowered = status_text.lower()
    for state in ("healthy", "unhealthy", "starting"):
        if f"({state})" in lowered:
            return state
    return None


# %% 3.9 _detect_profile_from_containers
def _detect_profile_from_containers(
    containers: dict[str, dict[str, Any]],
) -> tuple[str, str | None]:
    """
    Infer active hardware profile from Ollama or fallback ComfyUI Compose service labels.

    Args:
        containers: Mapping of container names to collected metric dictionaries.

    Returns:
        Tuple of ``(profile_name, matched_service_name)``.

    """

    for mapping in (OLLAMA_SERVICE_TO_PROFILE, COMFYUI_SERVICE_TO_PROFILE):
        fallback: tuple[str, str | None] | None = None
        for info in containers.values():
            service = info.get("service")
            if isinstance(service, str) and service in mapping:
                profile = mapping[service]
                if info.get("status") == "running":
                    return profile, service
                if fallback is None:
                    fallback = (profile, service)
        if fallback is not None:
            return fallback
    return "none", None


# %% 3.10 fetch_ollama_ps
def fetch_ollama_ps(
    ollama_url: str = DEFAULT_OLLAMA_URL,
    timeout_seconds: float = DEFAULT_OLLAMA_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """
    Query Ollama ``/api/ps`` for currently loaded models and VRAM usage.

    Always fails gracefully (returning ``reachable: False`` and ``vram_bytes: None``)
    so an offline or stopped Ollama container never breaks ``/api/control/metrics``.

    """

    parsed = urlparse(ollama_url.rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return {"reachable": False, "vram_bytes": None, "models": []}

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = f"{parsed.path.rstrip('/')}/api/ps"
    conn: HTTPConnection = (
        HTTPSConnection(parsed.hostname, port, timeout=timeout_seconds)
        if parsed.scheme == "https"
        else HTTPConnection(parsed.hostname, port, timeout=timeout_seconds)
    )
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read()
        if response.status != HTTPStatus.OK:
            return {"reachable": False, "vram_bytes": None, "models": []}
        payload = json.loads(body.decode("utf-8"))
    except (HTTPException, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"reachable": False, "vram_bytes": None, "models": []}
    finally:
        conn.close()

    raw_models = payload.get("models") if isinstance(payload, dict) else None
    models: list[dict[str, Any]] = []
    total_vram = 0
    if isinstance(raw_models, list):
        for entry in raw_models:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or entry.get("model") or "unknown")
            size_vram_raw = entry.get("size_vram")
            size_vram = int(size_vram_raw) if isinstance(size_vram_raw, (int, float)) else 0
            total_vram += max(0, size_vram)
            models.append({"name": name, "size_vram": max(0, size_vram)})

    return {"reachable": True, "vram_bytes": total_vram, "models": models}


def _safe_non_negative_int(value: Any) -> int | None:
    """
    Convert a finite, non-boolean, non-negative JSON number to ``int``.

    Args:
        value: Raw JSON field value.

    Returns:
        Non-negative integer value, or ``None`` for booleans, non-finite floats, or invalid inputs.

    """

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return int(value)


# %% 3.11 fetch_comfyui_stats
def fetch_comfyui_stats(
    comfyui_url: str = DEFAULT_COMFYUI_URL,
    timeout_seconds: float = DEFAULT_COMFYUI_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """
    Query ComfyUI ``/system_stats`` for GPU/CPU devices and aggregate VRAM usage.

    Always fails gracefully (returning ``reachable: False``) so an offline or
    slow ComfyUI container never breaks ``/api/control/metrics``.

    Args:
        comfyui_url: Base URL of the ComfyUI HTTP API.
        timeout_seconds: Explicit HTTP request timeout in seconds.

    Returns:
        Dictionary containing reachability, VRAM totals, CPU-only flag, and device entries.

    """

    unreachable: dict[str, Any] = {
        "reachable": False,
        "stopped": False,
        "vram_used_bytes": None,
        "vram_total_bytes": None,
        "cpu_only": False,
        "devices": [],
    }
    parsed = urlparse(comfyui_url.rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return unreachable

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = f"{parsed.path.rstrip('/')}/system_stats"
    conn: HTTPConnection = (
        HTTPSConnection(parsed.hostname, port, timeout=timeout_seconds)
        if parsed.scheme == "https"
        else HTTPConnection(parsed.hostname, port, timeout=timeout_seconds)
    )
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read()
        if response.status != HTTPStatus.OK:
            return unreachable
        payload = json.loads(body.decode("utf-8"))
    except (HTTPException, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        return unreachable
    finally:
        conn.close()

    raw_devices = payload.get("devices") if isinstance(payload, dict) else None
    devices: list[dict[str, Any]] = []
    total_vram = 0
    used_vram = 0
    gpu_with_vram_count = 0

    if isinstance(raw_devices, list):
        for entry in raw_devices:
            if not isinstance(entry, dict):
                continue
            dev_name = str(entry.get("name") or "unknown")
            dev_type = str(entry.get("type") or "unknown").lower()
            raw_index = entry.get("index")
            dev_index = (
                raw_index
                if isinstance(raw_index, int) and not isinstance(raw_index, bool)
                else None
            )
            parsed_total = _safe_non_negative_int(entry.get("vram_total"))
            parsed_free = _safe_non_negative_int(entry.get("vram_free"))
            vram_total = parsed_total if parsed_total is not None and parsed_total > 0 else 0
            vram_free = parsed_free if parsed_free is not None else 0
            vram_used: int | None = None
            clamped_free: int | None = None
            if dev_type != "cpu" and vram_total > 0:
                clamped_free = min(vram_total, vram_free)
                vram_used = vram_total - clamped_free
                total_vram += vram_total
                used_vram += vram_used
                gpu_with_vram_count += 1
            devices.append(
                {
                    "name": dev_name,
                    "type": dev_type,
                    "index": dev_index,
                    "vram_total": vram_total if vram_total > 0 else None,
                    "vram_free": clamped_free,
                    "vram_used": vram_used,
                }
            )

    cpu_only = (
        gpu_with_vram_count == 0
        and bool(devices)
        and all(device["type"] == "cpu" for device in devices)
    )
    return {
        "reachable": True,
        "stopped": False,
        "vram_used_bytes": used_vram if gpu_with_vram_count > 0 else None,
        "vram_total_bytes": total_vram if gpu_with_vram_count > 0 else None,
        "cpu_only": cpu_only,
        "devices": devices,
    }


# %% [markdown]
# ## 4. Docker CLI Backend
#
# Host-mode backend invoking the local `docker` binary for inspect, start, stop, and stats.


# %% 4.1 DockerCliBackend
class DockerCliBackend:
    """
    Container backend backed by the local ``docker`` CLI binary.

    """

    def __init__(self, timeout_seconds: float = DEFAULT_CLI_TIMEOUT_SECONDS) -> None:
        """
        Initialize the CLI backend with a per-command timeout.

        """

        self._timeout_seconds = timeout_seconds

    def inspect_container(self, container_name: str) -> dict[str, Any] | None:
        """
        Inspect a container using ``docker inspect``.

        """

        _validate_container_allowed(container_name)
        try:
            result = subprocess.run(
                ["docker", "inspect", "--type=container", container_name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=self._timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise ControlError("Docker CLI ('docker') not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ControlError(f"Timed out inspecting container '{container_name}'.") from exc

        if result.returncode != 0:
            stderr_lower = result.stderr.lower()
            if "no such object" in stderr_lower or "no such container" in stderr_lower:
                return None
            raise ControlError(
                f"Failed to inspect '{container_name}': {result.stderr.strip() or 'unknown error'}"
            )

        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ControlError(
                f"Invalid JSON returned by docker inspect for '{container_name}'."
            ) from exc

        if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
            return None
        return payload[0]

    def start_container(self, container_name: str) -> None:
        """
        Start an existing container using ``docker start``.

        """

        _validate_container_allowed(container_name)
        try:
            result = subprocess.run(
                ["docker", "start", container_name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=self._timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise ControlError("Docker CLI ('docker') not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ControlError(f"Timed out starting container '{container_name}'.") from exc

        if result.returncode != 0:
            raise ControlError(
                f"Failed to start '{container_name}': {result.stderr.strip() or 'unknown error'}"
            )

    def stop_container(self, container_name: str, timeout_seconds: int) -> None:
        """
        Stop a container using ``docker stop``.

        """

        _validate_container_allowed(container_name)
        try:
            result = subprocess.run(
                ["docker", "stop", "-t", str(timeout_seconds), container_name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=max(self._timeout_seconds, timeout_seconds + 15.0),
            )
        except FileNotFoundError as exc:
            raise ControlError("Docker CLI ('docker') not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ControlError(f"Timed out stopping container '{container_name}'.") from exc

        if result.returncode != 0:
            raise ControlError(
                f"Failed to stop '{container_name}': {result.stderr.strip() or 'unknown error'}"
            )

    def collect_container_metrics(self) -> dict[str, dict[str, Any]]:
        """
        Collect status and CPU/RAM metrics for ``localai`` containers via Docker CLI.

        """

        try:
            ps_res = subprocess.run(
                [
                    "docker",
                    "ps",
                    "-a",
                    "--filter",
                    f"label=com.docker.compose.project={PROJECT_NAME}",
                    "--format",
                    '{{.Names}}\t{{.State}}\t{{.Status}}\t{{.Label "com.docker.compose.service"}}',
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=self._timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise ControlError("Docker CLI ('docker') not found on PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            raise ControlError("Timed out listing containers.") from exc

        if ps_res.returncode != 0:
            raise ControlError(
                f"Failed to list containers: {ps_res.stderr.strip() or 'unknown error'}"
            )

        metrics: dict[str, dict[str, Any]] = {}
        running_names: list[str] = []
        for raw_line in ps_res.stdout.splitlines():
            parts = raw_line.split("\t")
            if len(parts) < 4:
                continue
            name, state, status_text, service = (p.strip() for p in parts[:4])
            normalized_state = state.lower() or "unknown"
            metrics[name] = {
                "service": service or name,
                "status": normalized_state,
                "running": normalized_state == "running",
                "health": _parse_health_from_status_text(status_text),
                "cpu_percent": 0.0,
                "mem_bytes": 0,
                "mem_limit_bytes": None,
            }
            if normalized_state == "running":
                running_names.append(name)

        if not running_names:
            return metrics

        try:
            stats_res = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{json .}}", *running_names],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=self._timeout_seconds,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return metrics

        if stats_res.returncode != 0:
            return metrics

        for raw_line in stats_res.stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            name = str(entry.get("Name") or "").lstrip("/")
            if name not in metrics:
                continue
            cpu_raw = str(entry.get("CPUPerc") or "0").rstrip("%").strip()
            try:
                metrics[name]["cpu_percent"] = round(float(cpu_raw), 2)
            except ValueError:
                metrics[name]["cpu_percent"] = 0.0
            mem_usage = str(entry.get("MemUsage") or "")
            if "/" in mem_usage:
                used_part, limit_part = mem_usage.split("/", 1)
                metrics[name]["mem_bytes"] = _parse_human_bytes(used_part)
                parsed_limit = _parse_human_bytes(limit_part)
                metrics[name]["mem_limit_bytes"] = parsed_limit if parsed_limit > 0 else None

        return metrics


# %% [markdown]
# ## 5. Docker Socket Proxy Backend
#
# Container-mode backend talking to `tecnativa/docker-socket-proxy` over HTTP.


# %% 5.1 DockerProxyBackend
class DockerProxyBackend:
    """
    Container backend talking to ``tecnativa/docker-socket-proxy`` over HTTP.

    """

    def __init__(
        self,
        proxy_url: str = DEFAULT_PROXY_URL,
        timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    ) -> None:
        """
        Initialize the HTTP proxy backend with explicit URL and timeout.

        """

        parsed = urlparse(proxy_url.rstrip("/"))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ControlError(
                f"Invalid Docker proxy URL '{proxy_url}': expected http:// or https:// URL."
            )
        self._proxy_url = proxy_url.rstrip("/")
        self._scheme = parsed.scheme
        self._host = parsed.hostname
        self._port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self._base_path = parsed.path.rstrip("/")
        self._timeout_seconds = timeout_seconds

    def _request(self, method: str, path: str, allowed_codes: frozenset[int]) -> bytes | None:
        """
        Send an HTTP request to the Docker socket proxy with strict status handling.

        """

        conn: HTTPConnection = (
            HTTPSConnection(self._host, self._port, timeout=self._timeout_seconds)
            if self._scheme == "https"
            else HTTPConnection(self._host, self._port, timeout=self._timeout_seconds)
        )
        full_path = f"{self._base_path}{path}"
        try:
            conn.request(method, full_path)
            response = conn.getresponse()
            status_code = response.status
            body_bytes = response.read()
        except (HTTPException, TimeoutError, OSError) as exc:
            raise ControlError(f"Unable to reach Docker proxy at {self._proxy_url}: {exc}") from exc
        finally:
            conn.close()

        if status_code in allowed_codes:
            return body_bytes if status_code == HTTPStatus.OK else None
        if status_code == HTTPStatus.NOT_FOUND and method == "GET":
            return None
        body = body_bytes.decode("utf-8", errors="replace").strip()
        raise ControlError(
            f"Docker proxy returned HTTP {status_code} for {method} {path}: {body or 'error'}"
        )

    def inspect_container(self, container_name: str) -> dict[str, Any] | None:
        """
        Inspect a container through ``GET /containers/<name>/json``.

        """

        _validate_container_allowed(container_name)
        encoded = quote(container_name, safe="")
        raw = self._request("GET", f"/containers/{encoded}/json", frozenset({HTTPStatus.OK}))
        if raw is None:
            return None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ControlError(f"Invalid JSON from Docker proxy for '{container_name}'.") from exc
        return payload if isinstance(payload, dict) else None

    def start_container(self, container_name: str) -> None:
        """
        Start a container through ``POST /containers/<name>/start``.

        """

        _validate_container_allowed(container_name)
        encoded = quote(container_name, safe="")
        self._request(
            "POST",
            f"/containers/{encoded}/start",
            frozenset({HTTPStatus.NO_CONTENT, HTTPStatus.NOT_MODIFIED}),
        )

    def stop_container(self, container_name: str, timeout_seconds: int) -> None:
        """
        Stop a container through ``POST /containers/<name>/stop``.

        """

        _validate_container_allowed(container_name)
        encoded = quote(container_name, safe="")
        self._request(
            "POST",
            f"/containers/{encoded}/stop?t={timeout_seconds}",
            frozenset({HTTPStatus.NO_CONTENT, HTTPStatus.NOT_MODIFIED}),
        )

    def _fetch_single_container_stats(self, container_id: str) -> dict[str, Any] | None:
        """
        Fetch a single non-streaming stats snapshot for ``container_id``.

        """

        encoded = quote(container_id, safe="")
        try:
            raw = self._request(
                "GET",
                f"/containers/{encoded}/stats?stream=false",
                frozenset({HTTPStatus.OK}),
            )
        except ControlError:
            return None
        if raw is None:
            return None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def collect_container_metrics(self) -> dict[str, dict[str, Any]]:
        """
        List ``localai`` containers and fetch parallel stats via the Docker socket proxy.

        """

        filters_json = json.dumps({"label": [f"com.docker.compose.project={PROJECT_NAME}"]})
        encoded_filters = quote(filters_json, safe="")
        raw = self._request(
            "GET",
            f"/containers/json?all=1&filters={encoded_filters}",
            frozenset({HTTPStatus.OK}),
        )
        if raw is None:
            return {}
        try:
            listing = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ControlError("Invalid JSON from Docker proxy while listing containers.") from exc
        if not isinstance(listing, list):
            return {}

        metrics: dict[str, dict[str, Any]] = {}
        running_targets: list[tuple[str, str]] = []
        for item in listing:
            if not isinstance(item, dict):
                continue
            names = item.get("Names")
            raw_name = (
                str(names[0]).lstrip("/")
                if isinstance(names, list) and names
                else str(item.get("Id") or "")[:12]
            )
            if not raw_name:
                continue
            labels = item.get("Labels") if isinstance(item.get("Labels"), dict) else {}
            service = str(labels.get("com.docker.compose.service") or raw_name)
            state = str(item.get("State") or "unknown").lower()
            status_text = str(item.get("Status") or "")
            container_id = str(item.get("Id") or raw_name)
            metrics[raw_name] = {
                "service": service,
                "status": state,
                "running": state == "running",
                "health": _parse_health_from_status_text(status_text),
                "cpu_percent": 0.0,
                "mem_bytes": 0,
                "mem_limit_bytes": None,
            }
            if state == "running":
                running_targets.append((raw_name, container_id))

        if running_targets:
            worker_count = min(STATS_MAX_WORKERS, len(running_targets))
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                future_map = {
                    name: executor.submit(self._fetch_single_container_stats, cid)
                    for name, cid in running_targets
                }
                for name, future in future_map.items():
                    stats = future.result()
                    if stats is None:
                        continue
                    cpu_pct = _compute_cpu_percent(stats)
                    mem_bytes, mem_limit = _compute_mem_bytes(stats)
                    metrics[name]["cpu_percent"] = cpu_pct
                    metrics[name]["mem_bytes"] = mem_bytes
                    metrics[name]["mem_limit_bytes"] = mem_limit

        return metrics


# %% [markdown]
# ## 6. Target Resolution & State Persistence
#
# Group expansion, corruption backup, cross-process locking, and atomic `services-state.json` writes.


# %% 6.1 resolve_target_groups
def resolve_target_groups(targets: list[str]) -> list[str]:
    """
    Expand and deduplicate CLI/API group targets, supporting ``all``.

    """

    resolved: list[str] = []
    for raw_target in targets:
        target = raw_target.strip().lower()
        if target == "all":
            for group_name in SERVICE_GROUPS:
                if group_name not in resolved:
                    resolved.append(group_name)
        elif target in SERVICE_GROUPS:
            if target not in resolved:
                resolved.append(target)
        else:
            valid = ", ".join([*SERVICE_GROUPS.keys(), "all"])
            raise ControlError(
                f"Unknown service group '{raw_target}'. Valid targets: {valid}.",
                status_code=int(HTTPStatus.BAD_REQUEST),
            )
    if not resolved:
        raise ControlError(
            "At least one service group (or 'all') is required.",
            status_code=int(HTTPStatus.BAD_REQUEST),
        )
    return resolved


# %% 6.2 default_desired_state
def default_desired_state() -> dict[str, bool]:
    """
    Return the default desired state using each service group's ``default_desired`` flag.

    Returns:
        Mapping of optional group names to their default desired running state.

    """

    return {name: group.default_desired for name, group in SERVICE_GROUPS.items()}


# %% 6.3 _backup_corrupt_state_file
def _backup_corrupt_state_file(state_path: Path) -> Path | None:
    """
    Copy a corrupt state file aside with a UTC timestamp suffix for inspection.

    """

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = state_path.with_name(f"{state_path.name}.corrupt.{timestamp}")
    try:
        shutil.copy2(state_path, backup_path)
    except OSError:
        return None
    return backup_path


# %% 6.4 load_state_file_checked
def load_state_file_checked(
    state_path: Path, *, backup_on_error: bool = False
) -> tuple[dict[str, Any], bool]:
    """
    Load the persisted dashboard state JSON and report whether corruption occurred.

    Args:
        state_path: Path to ``services-state.json``.
        backup_on_error: When ``True``, copy unreadable/corrupt files to a timestamped backup.

    Returns:
        Tuple of ``(state_dict, corrupted)``. Missing files return defaults with ``False``.

    """

    if not state_path.exists():
        return {"desired": default_desired_state()}, False
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(
            f"[stack-control] Warning: failed to read state file '{state_path}': {exc}\n"
        )
        if backup_on_error:
            backup = _backup_corrupt_state_file(state_path)
            if backup is not None:
                sys.stderr.write(f"[stack-control] Backed up corrupt state file to '{backup}'.\n")
        return {"desired": default_desired_state()}, True
    if not isinstance(data, dict):
        sys.stderr.write(
            f"[stack-control] Warning: state file '{state_path}' root must be a JSON object.\n"
        )
        if backup_on_error:
            _backup_corrupt_state_file(state_path)
        return {"desired": default_desired_state()}, True
    return data, False


# %% 6.5 load_state_file
def load_state_file(state_path: Path) -> dict[str, Any]:
    """
    Load the persisted dashboard state JSON, falling back to defaults if absent or corrupt.

    """

    data, _ = load_state_file_checked(state_path)
    return data


# %% 6.6 _normalize_desired
def _normalize_desired(raw_desired: Any) -> dict[str, bool]:
    """
    Normalize persisted desired flags strictly against the current group catalog.

    Only actual JSON booleans are accepted; strings such as ``"false"`` fall back to
    the default with a warning instead of coercing to ``True``.

    """

    defaults = default_desired_state()
    if not isinstance(raw_desired, dict):
        return defaults
    normalized: dict[str, bool] = {}
    for group_name in SERVICE_GROUPS:
        if group_name not in raw_desired:
            normalized[group_name] = defaults[group_name]
            continue
        value = raw_desired[group_name]
        if isinstance(value, bool):
            normalized[group_name] = value
        else:
            sys.stderr.write(
                f"[stack-control] Warning: ignoring non-boolean desired flag for "
                f"'{group_name}' ({value!r}); using default {defaults[group_name]}.\n"
            )
            normalized[group_name] = defaults[group_name]
    return normalized


# %% 6.7 _state_file_lock
@contextlib.contextmanager
def _state_file_lock(state_path: Path) -> Generator[None]:
    """
    Acquire an advisory cross-process lock alongside ``state_path``.

    """

    state_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = state_path.with_name(f".{state_path.name}.lock")
    with lock_path.open("a+b") as lock_file:
        if os.name == "nt":
            import msvcrt

            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock_file.seek(0)
                with contextlib.suppress(OSError):
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


# %% 6.8 write_state_atomic
def write_state_atomic(state_path: Path, payload: dict[str, Any]) -> None:
    """
    Atomically write the state snapshot JSON to disk with ``fsync`` durability.

    """

    state_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = state_path.with_name(
        f".{state_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    try:
        with temp_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.replace(state_path)
    finally:
        if temp_path.exists():
            with contextlib.suppress(OSError):
                temp_path.unlink()


# %% 6.9 _utc_now_iso
def _utc_now_iso() -> str:
    """
    Return the current UTC timestamp formatted as ISO-8601.

    """

    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


# %% [markdown]
# ## 7. Service Controller
#
# Orchestrates cached read-only metrics, staged start/stop operations, and desired-state sync.


# %% 7.1 ServiceController
class ServiceController:
    """
    Coordinates staged start/stop operations and synchronized state persistence.

    """

    def __init__(
        self,
        backend: ContainerBackend,
        state_path: Path = DEFAULT_STATE_FILE,
        health_timeout_seconds: int = DEFAULT_HEALTH_TIMEOUT_SECONDS,
        health_poll_seconds: float = DEFAULT_HEALTH_POLL_SECONDS,
        stop_timeout_seconds: int = DEFAULT_STOP_TIMEOUT_SECONDS,
        ollama_url: str = DEFAULT_OLLAMA_URL,
        comfyui_url: str = DEFAULT_COMFYUI_URL,
        metrics_cache_seconds: float = DEFAULT_METRICS_CACHE_SECONDS,
    ) -> None:
        """
        Initialize the controller with a Docker backend, state file path, and metrics config.

        """

        self._backend = backend
        self._state_path = state_path
        self._health_timeout_seconds = health_timeout_seconds
        self._health_poll_seconds = max(MIN_HEALTH_POLL_SECONDS, health_poll_seconds)
        self._stop_timeout_seconds = stop_timeout_seconds
        self._ollama_url = ollama_url
        self._comfyui_url = comfyui_url
        self._metrics_cache_seconds = max(0.0, metrics_cache_seconds)
        self._lock = threading.Lock()
        self._metrics_lock = threading.Lock()
        self._metrics_cache: dict[str, Any] | None = None
        self._metrics_cached_at: float = 0.0
        self._status_cache: dict[str, Any] | None = None
        self._status_cached_at: float = 0.0

    def _invalidate_metrics_cache(self) -> None:
        """
        Clear cached read-only metrics and status snapshots after a mutation.

        """

        with self._metrics_lock:
            self._metrics_cache = None
            self._metrics_cached_at = 0.0
            self._status_cache = None
            self._status_cached_at = 0.0

    def get_metrics(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """
        Collect read-only container metrics, detected profile, and Ollama VRAM with caching.

        Never modifies ``services-state.json``. Cached for ``metrics_cache_seconds`` (default 15s)
        to protect Docker from burst polling across multiple browser tabs. Force refreshes are
        coalesced behind a short minimum interval (``MIN_FORCE_REFRESH_INTERVAL_SECONDS``).

        """

        with self._metrics_lock:
            now = time.monotonic()
            age = now - self._metrics_cached_at
            cache_valid = self._metrics_cache is not None and (
                (not force_refresh and age < self._metrics_cache_seconds)
                or (force_refresh and age < MIN_FORCE_REFRESH_INTERVAL_SECONDS)
            )
            if cache_valid and self._metrics_cache is not None:
                cached = dict(self._metrics_cache)
                cached["cached"] = True
                return cached

            containers = self._backend.collect_container_metrics()
            ollama = fetch_ollama_ps(self._ollama_url)
            comfyui_info = containers.get("comfyui")
            if comfyui_info is not None and comfyui_info.get("running"):
                comfyui = fetch_comfyui_stats(self._comfyui_url)
            else:
                comfyui = {
                    "reachable": False,
                    "stopped": True,
                    "vram_used_bytes": None,
                    "vram_total_bytes": None,
                    "cpu_only": False,
                    "devices": [],
                }
            detected_profile, detected_ollama_service = _detect_profile_from_containers(containers)

            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))

            groups_summary: dict[str, dict[str, Any]] = {}
            all_in_sync = True
            for group_name, group in SERVICE_GROUPS.items():
                group_containers: dict[str, dict[str, Any]] = {}
                for cname in group.containers:
                    info = containers.get(cname)
                    if info is None:
                        group_containers[cname] = {
                            "exists": False,
                            "status": "missing",
                            "running": False,
                            "health": None,
                        }
                    else:
                        group_containers[cname] = {
                            "exists": True,
                            "status": info["status"],
                            "running": bool(info["running"]),
                            "health": info["health"],
                        }
                status = _summarize_group_status(group_containers)
                want_running = desired[group_name]
                in_sync = _is_group_in_sync(group, status, want_running)
                if not in_sync:
                    all_in_sync = False
                groups_summary[group_name] = {
                    "name": group.name,
                    "label": group.label,
                    "description": group.description,
                    "dashboard_services": list(group.dashboard_services),
                    "desired": want_running,
                    "status": status,
                    "in_sync": in_sync,
                }

            running_containers = [info for info in containers.values() if info["running"]]
            total_cpu = round(sum(float(info["cpu_percent"]) for info in running_containers), 2)
            total_mem = sum(int(info["mem_bytes"]) for info in running_containers)
            limits = [
                int(info["mem_limit_bytes"])
                for info in running_containers
                if isinstance(info.get("mem_limit_bytes"), int) and info["mem_limit_bytes"] > 0
            ]
            host_mem_bytes = max(limits) if limits else None

            payload: dict[str, Any] = {
                "generated_at": _utc_now_iso(),
                "cached": False,
                "detected_profile": detected_profile,
                "detected_ollama_service": detected_ollama_service,
                "in_sync": all_in_sync,
                "desired": desired,
                "updated_at": existing.get("updated_at"),
                "updated_by": existing.get("updated_by"),
                "totals": {
                    "running": len(running_containers),
                    "total": len(containers),
                    "cpu_percent": total_cpu,
                    "mem_bytes": total_mem,
                    "host_mem_bytes": host_mem_bytes,
                },
                "containers": containers,
                "ollama": ollama,
                "comfyui": comfyui,
                "groups": groups_summary,
            }
            self._metrics_cache = payload
            self._metrics_cached_at = time.monotonic()
            return payload

    @property
    def state_path(self) -> Path:
        """
        Return the path of the synchronized state snapshot file.

        """

        return self._state_path

    def build_snapshot(
        self,
        desired: dict[str, bool],
        updated_by: str,
    ) -> dict[str, Any]:
        """
        Inspect all managed groups and construct a synchronized state snapshot.

        """

        normalized_desired = _normalize_desired(desired)
        groups_payload: dict[str, dict[str, Any]] = {}
        all_in_sync = True

        for group_name, group in SERVICE_GROUPS.items():
            container_states: dict[str, dict[str, Any]] = {}
            for container_name in group.containers:
                inspect_data = self._backend.inspect_container(container_name)
                container_states[container_name] = _extract_container_state(inspect_data)

            actual_status = _summarize_group_status(container_states)
            want_running = normalized_desired[group_name]
            group_in_sync = _is_group_in_sync(group, actual_status, want_running)
            if not group_in_sync:
                all_in_sync = False

            groups_payload[group_name] = {
                "name": group.name,
                "label": group.label,
                "description": group.description,
                "dashboard_services": list(group.dashboard_services),
                "desired": want_running,
                "status": actual_status,
                "in_sync": group_in_sync,
                "containers": container_states,
            }

        return {
            "schema_version": SCHEMA_VERSION,
            "project": PROJECT_NAME,
            "updated_at": _utc_now_iso(),
            "updated_by": updated_by,
            "desired": normalized_desired,
            "in_sync": all_in_sync,
            "groups": groups_payload,
        }

    def get_status_cached(self) -> dict[str, Any]:
        """
        Return a read-only, cached snapshot without writing disk or blocking on mutations.

        """

        with self._metrics_lock:
            now = time.monotonic()
            if (
                self._status_cache is not None
                and (now - self._status_cached_at) < self._metrics_cache_seconds
            ):
                return dict(self._status_cache)
            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            snapshot = self.build_snapshot(
                desired=desired,
                updated_by=str(existing.get("updated_by") or "api-readonly"),
            )
            self._status_cache = snapshot
            self._status_cached_at = time.monotonic()
            return dict(snapshot)

    def refresh_status(self, updated_by: str = "cli") -> dict[str, Any]:
        """
        Inspect Docker and persist a refreshed snapshot without altering desired flags.

        """

        with self._lock, _state_file_lock(self._state_path):
            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            snapshot = self.build_snapshot(desired=desired, updated_by=updated_by)
            write_state_atomic(self._state_path, snapshot)
            self._invalidate_metrics_cache()
            return snapshot

    def _inspect_and_validate_container(self, container_name: str) -> dict[str, Any] | None:
        """
        Inspect a container and validate its Compose project label when present.

        """

        inspect_data = self._backend.inspect_container(container_name)
        if inspect_data is None:
            return None
        _validate_project_label(container_name, inspect_data)
        return inspect_data

    def _wait_for_stage_healthy(self, stage: tuple[str, ...]) -> None:
        """
        Poll containers in a stage until all report ``healthy`` (or fail fast).

        """

        deadline = time.monotonic() + self._health_timeout_seconds
        pending = set(stage)

        while pending:
            still_pending: set[str] = set()
            for container_name in sorted(pending):
                inspect_data = self._backend.inspect_container(container_name)
                normalized = _extract_container_state(inspect_data)
                if not normalized["exists"]:
                    raise ControlError(
                        f"Container '{container_name}' disappeared while waiting for health."
                    )
                health = normalized["health"]
                if not normalized["running"]:
                    raise ControlError(
                        f"Container '{container_name}' exited ({normalized['status']}) "
                        "while waiting for health."
                    )
                if health == "healthy":
                    continue
                if health == "unhealthy":
                    raise ControlError(
                        f"Container '{container_name}' reported unhealthy while starting."
                    )
                if health is None:
                    continue
                still_pending.add(container_name)

            pending = still_pending
            if not pending:
                return
            if time.monotonic() >= deadline:
                raise ControlError(
                    "Timed out waiting for healthy containers: " + ", ".join(sorted(pending))
                )
            time.sleep(self._health_poll_seconds)

    def _start_group_unlocked(
        self,
        group: ServiceGroup,
        dry_run: bool,
        only_if_needed: bool = False,
    ) -> list[str]:
        """
        Start one group in staged order, optionally skipping already-running containers.

        """

        actions: list[str] = []
        for stage_index, stage in enumerate(group.start_stages):
            present_containers: list[str] = []
            for container_name in stage:
                if dry_run and not only_if_needed:
                    actions.append(f"start {container_name}")
                    continue
                inspect_data = self._inspect_and_validate_container(container_name)
                if inspect_data is None:
                    if dry_run:
                        actions.append(f"missing {container_name}")
                        continue
                    raise ControlError(
                        f"Container '{container_name}' does not exist yet. "
                        "Run 'python start_services.py' first to create stack containers."
                    )
                if only_if_needed and _extract_container_state(inspect_data)["running"]:
                    actions.append(f"already running {container_name}")
                    present_containers.append(container_name)
                    continue
                if dry_run:
                    actions.append(f"start {container_name}")
                    continue
                self._backend.start_container(container_name)
                actions.append(f"started {container_name}")
                present_containers.append(container_name)

            if (
                not dry_run
                and group.wait_for_health
                and stage_index < len(group.start_stages) - 1
                and present_containers
            ):
                self._wait_for_stage_healthy(tuple(present_containers))
        return actions

    def _stop_group_unlocked(
        self,
        group: ServiceGroup,
        dry_run: bool,
        only_if_needed: bool = False,
    ) -> list[str]:
        """
        Stop one group in reverse staged order, optionally skipping stopped containers.

        """

        actions: list[str] = []
        for stage in group.stop_stages:
            for container_name in stage:
                if dry_run and not only_if_needed:
                    actions.append(f"stop {container_name}")
                    continue
                inspect_data = self._inspect_and_validate_container(container_name)
                if inspect_data is None:
                    actions.append(f"skipped missing {container_name}")
                    continue
                if only_if_needed and not _extract_container_state(inspect_data)["running"]:
                    actions.append(f"already stopped {container_name}")
                    continue
                if dry_run:
                    actions.append(f"stop {container_name}")
                    continue
                self._backend.stop_container(
                    container_name, timeout_seconds=self._stop_timeout_seconds
                )
                actions.append(f"stopped {container_name}")
        return actions

    def _group_all_missing(self, group: ServiceGroup) -> bool:
        """
        Return ``True`` when every container belonging to ``group`` is absent from Docker.

        Args:
            group: Optional service group definition.

        Returns:
            bool: ``True`` if no container in ``group.containers`` exists.

        """

        return all(
            self._inspect_and_validate_container(cname) is None for cname in group.containers
        )

    def set_groups_running(
        self,
        group_names: list[str],
        running: bool,
        updated_by: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """
        Start or stop one or more optional groups and persist synchronized state.

        When starting ``all`` groups on a stack profile where a ``profile_scoped``
        group (such as ``comfyui`` on ``--profile none``) has no containers created,
        that group is skipped and kept desired ``False`` instead of failing mid-batch.

        """

        is_bulk_all = any(raw.strip().lower() == "all" for raw in group_names)
        targets = resolve_target_groups(group_names)
        with self._lock, _state_file_lock(self._state_path):
            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            actions: list[str] = []

            if dry_run:
                for group_name in targets:
                    group = SERVICE_GROUPS[group_name]
                    if running:
                        if is_bulk_all and group.profile_scoped and self._group_all_missing(group):
                            actions.extend(f"skipped missing {cname}" for cname in group.containers)
                            desired[group_name] = False
                            continue
                        actions.extend(self._start_group_unlocked(group, dry_run=True))
                    else:
                        actions.extend(self._stop_group_unlocked(group, dry_run=True))
                    desired[group_name] = running
                return {
                    "dry_run": True,
                    "action": "start" if running else "stop",
                    "groups": targets,
                    "planned_actions": actions,
                    "desired": desired,
                }

            try:
                for group_name in targets:
                    group = SERVICE_GROUPS[group_name]
                    if running:
                        if is_bulk_all and group.profile_scoped and self._group_all_missing(group):
                            actions.extend(f"skipped missing {cname}" for cname in group.containers)
                            desired[group_name] = False
                            continue
                        actions.extend(self._start_group_unlocked(group, dry_run=False))
                    else:
                        actions.extend(self._stop_group_unlocked(group, dry_run=False))
                    desired[group_name] = running
                snapshot = self.build_snapshot(desired=desired, updated_by=updated_by)
                snapshot["actions"] = actions
                write_state_atomic(self._state_path, snapshot)
                return snapshot
            finally:
                self._invalidate_metrics_cache()

    def sync(
        self,
        apply_desired: bool,
        updated_by: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """
        Refresh state from Docker, or reconcile Docker containers to match saved ``desired``.

        Refuses ``apply_desired=True`` (outside ``dry_run``) when the persisted state file is
        corrupt, backing it up instead of silently resetting optional groups from defaults.

        """

        with self._lock, _state_file_lock(self._state_path):
            if apply_desired and not dry_run:
                existing, corrupted = load_state_file_checked(
                    self._state_path, backup_on_error=True
                )
                if corrupted:
                    raise ControlError(
                        f"Refusing to apply desired state because '{self._state_path}' is corrupt "
                        "(a backup copy was created when possible)."
                    )
            else:
                existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            actions: list[str] = []

            if dry_run:
                if apply_desired:
                    for group_name, group in SERVICE_GROUPS.items():
                        if desired[group_name]:
                            actions.extend(
                                self._start_group_unlocked(group, dry_run=True, only_if_needed=True)
                            )
                        else:
                            actions.extend(
                                self._stop_group_unlocked(group, dry_run=True, only_if_needed=True)
                            )
                return {
                    "dry_run": True,
                    "action": "sync-apply" if apply_desired else "sync-refresh",
                    "planned_actions": actions,
                    "desired": desired,
                }

            try:
                if apply_desired:
                    for group_name, group in SERVICE_GROUPS.items():
                        if desired[group_name]:
                            actions.extend(
                                self._start_group_unlocked(
                                    group, dry_run=False, only_if_needed=True
                                )
                            )
                        else:
                            actions.extend(
                                self._stop_group_unlocked(group, dry_run=False, only_if_needed=True)
                            )
                snapshot = self.build_snapshot(desired=desired, updated_by=updated_by)
                if actions:
                    snapshot["actions"] = actions
                write_state_atomic(self._state_path, snapshot)
                return snapshot
            finally:
                self._invalidate_metrics_cache()


# %% [markdown]
# ## 8. Private HTTP Control API
#
# `Host`/CSRF/token validation and stdlib HTTP handler for `/api/control/*` endpoints.


# %% 8.1 build_allowed_hosts
def build_allowed_hosts(dashboard_hostname: str, dashboard_port: int) -> set[str]:
    """
    Compute lowercase allowed ``Host`` hostnames (without port) for DNS-rebinding defense.

    """

    hosts = {"localhost", "127.0.0.1", "::1"}
    raw = dashboard_hostname.strip()
    if raw and not raw.startswith(":"):
        parsed = urlparse(raw if "://" in raw else f"http://{raw}")
        if parsed.hostname:
            hosts.add(parsed.hostname.lower())
    _ = dashboard_port
    return hosts


# %% 8.2 _extract_hostname
def _extract_hostname(host_header: str) -> str:
    """
    Extract lowercase hostname from an HTTP ``Host`` or URL authority header.

    """

    raw = host_header.strip()
    if not raw:
        return ""
    parsed = urlparse(f"//{raw}")
    return (parsed.hostname or "").lower()


# %% 8.3 make_api_handler
def make_api_handler(
    controller: ServiceController,
    *,
    auth_token: str | None = None,
    allowed_hosts: set[str] | None = None,
    require_csrf_header: bool = False,
) -> type[BaseHTTPRequestHandler]:
    """
    Build an HTTP request handler class bound to ``controller``.

    """

    normalized_hosts = {h.lower() for h in allowed_hosts} if allowed_hosts else None

    class ControlRequestHandler(BaseHTTPRequestHandler):
        """
        HTTP handler exposing the private dashboard optional-services API.

        """

        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            """
            Emit concise single-line logs to stderr.

            """

            sys.stderr.write(f"[stack-control] {self.address_string()} - {format % args}\n")

        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            """
            Serialize and write a JSON response with ``no-store`` caching.

            """

            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(int(status))
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                return

        def _drain_request_body(self) -> bool:
            """
            Read and discard bounded POST bodies so HTTP/1.1 keep-alive stays clean.

            """

            raw_len = self.headers.get("Content-Length")
            if not raw_len:
                return True
            try:
                content_length = int(raw_len)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length."})
                return False
            if content_length < 0 or content_length > MAX_REQUEST_BODY_BYTES:
                self.close_connection = True
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "Request body too large."},
                )
                return False
            if content_length > 0:
                self.rfile.read(content_length)
            return True

        def _authorize_request(self, *, is_post: bool) -> bool:
            """
            Validate token auth, DNS-rebinding ``Host``, and CSRF headers/origin.

            """

            if auth_token:
                supplied = self.headers.get(CONTROL_TOKEN_HEADER, "")
                if not hmac.compare_digest(supplied, auth_token):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Unauthorized."})
                    return False

            if normalized_hosts is not None:
                host_name = _extract_hostname(self.headers.get("Host", ""))
                if not host_name or host_name not in normalized_hosts:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid Host header."})
                    return False

            if is_post:
                if require_csrf_header and self.headers.get(CSRF_HEADER) != "1":
                    self._send_json(
                        HTTPStatus.FORBIDDEN,
                        {"error": f"Missing required {CSRF_HEADER} header."},
                    )
                    return False
                origin = self.headers.get("Origin")
                if origin and normalized_hosts is not None:
                    origin_host = (urlparse(origin).hostname or "").lower()
                    if not origin_host or origin_host not in normalized_hosts:
                        self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid Origin header."})
                        return False
                referer = self.headers.get("Referer")
                if not origin and referer and normalized_hosts is not None:
                    referer_host = (urlparse(referer).hostname or "").lower()
                    if not referer_host or referer_host not in normalized_hosts:
                        self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid Referer header."})
                        return False
            return True

        def do_GET(self) -> None:
            """
            Handle read-only ``GET /api/control/status`` and ``GET /api/control/metrics``.

            """

            if not self._authorize_request(is_post=False):
                return
            parsed = urlparse(self.path)
            if parsed.path == "/api/control/status":
                try:
                    snapshot = controller.get_status_cached()
                    self._send_json(HTTPStatus.OK, snapshot)
                except ControlError as exc:
                    self._send_json(HTTPStatus(exc.status_code), {"error": str(exc)})
                return

            if parsed.path == "/api/control/metrics":
                query = parse_qs(parsed.query)
                force_refresh = query.get("refresh", ["0"])[0].lower() in {"1", "true", "yes"}
                try:
                    payload = controller.get_metrics(force_refresh=force_refresh)
                    self._send_json(HTTPStatus.OK, payload)
                except ControlError as exc:
                    self._send_json(HTTPStatus(exc.status_code), {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

        def do_POST(self) -> None:
            """
            Handle group start/stop and sync POST endpoints.

            """

            if not self._drain_request_body():
                return
            if not self._authorize_request(is_post=True):
                return
            parsed = urlparse(self.path)
            parts = [segment for segment in parsed.path.split("/") if segment]
            try:
                if parts == ["api", "control", "sync"]:
                    query = parse_qs(parsed.query)
                    apply_flag = query.get("apply", ["false"])[0].lower() in {"1", "true", "yes"}
                    snapshot = controller.sync(apply_desired=apply_flag, updated_by="api")
                    self._send_json(HTTPStatus.OK, snapshot)
                    return

                if len(parts) == 5 and parts[:3] == ["api", "control", "groups"]:
                    target_group = parts[3]
                    action = parts[4]
                    if action not in {"start", "stop"}:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown action."})
                        return
                    snapshot = controller.set_groups_running(
                        group_names=[target_group],
                        running=(action == "start"),
                        updated_by="api",
                    )
                    self._send_json(HTTPStatus.OK, snapshot)
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            except ControlError as exc:
                self._send_json(HTTPStatus(exc.status_code), {"error": str(exc)})

    return ControlRequestHandler


# %% [markdown]
# ## 9. Output Formatting
#
# Human-readable terminal tables for group status and live container metrics.


# %% 9.1 format_status_table
def format_status_table(snapshot: dict[str, Any]) -> str:
    """
    Format a human-readable status summary for terminal output.

    """

    lines = [
        f"Project: {snapshot['project']} | Updated: {snapshot['updated_at']} "
        f"(by {snapshot['updated_by']}) | In sync: {'yes' if snapshot['in_sync'] else 'NO'}",
        "",
        f"{'GROUP':<12} {'ACTUAL':<10} {'DESIRED':<10} {'SYNC':<6} CONTAINERS",
        "-" * 78,
    ]
    for group_name, info in snapshot["groups"].items():
        desired_label = "running" if info["desired"] else "stopped"
        sync_label = "ok" if info["in_sync"] else "drift"
        details = ", ".join(
            f"{cname}={cdata['status']}" + (f"({cdata['health']})" if cdata["health"] else "")
            for cname, cdata in info["containers"].items()
        )
        lines.append(
            f"{group_name:<12} {info['status']:<10} {desired_label:<10} {sync_label:<6} {details}"
        )
    return "\n".join(lines)


# %% 9.2 _format_bytes_human
def _format_bytes_human(num_bytes: int | None) -> str:
    """
    Format byte counts into concise human-readable strings.

    """

    if num_bytes is None:
        return "n/a"
    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} TiB"


# %% 9.3 format_metrics_table
def format_metrics_table(payload: dict[str, Any]) -> str:
    """
    Format a human-readable live metrics summary for terminal output.

    """

    totals = payload["totals"]
    ollama = payload["ollama"]
    comfyui = payload.get("comfyui") or {}
    vram_label = (
        _format_bytes_human(ollama["vram_bytes"]) if ollama.get("reachable") else "unreachable"
    )
    if comfyui.get("stopped"):
        comfyui_label = "stopped"
    elif comfyui.get("reachable"):
        if comfyui.get("cpu_only"):
            comfyui_label = "cpu"
        elif (
            isinstance(comfyui.get("vram_used_bytes"), int)
            and not isinstance(comfyui.get("vram_used_bytes"), bool)
            and isinstance(comfyui.get("vram_total_bytes"), int)
            and not isinstance(comfyui.get("vram_total_bytes"), bool)
        ):
            comfyui_label = (
                f"{_format_bytes_human(comfyui['vram_used_bytes'])} / "
                f"{_format_bytes_human(comfyui['vram_total_bytes'])}"
            )
        else:
            comfyui_label = "online"
    else:
        comfyui_label = "unreachable"
    lines = [
        f"Detected profile: {payload['detected_profile']} | "
        f"Running: {totals['running']}/{totals['total']} | "
        f"RAM: {_format_bytes_human(totals['mem_bytes'])} | "
        f"CPU: {totals['cpu_percent']:.1f}% | "
        f"Ollama VRAM: {vram_label} | "
        f"ComfyUI VRAM: {comfyui_label}",
        "",
        f"{'CONTAINER':<32} {'STATE':<10} {'HEALTH':<10} {'CPU%':>6} {'RAM':>11}",
        "-" * 74,
    ]
    for name in sorted(payload["containers"]):
        info = payload["containers"][name]
        lines.append(
            f"{name:<32} {info['status']:<10} {(info['health'] or '-'):<10} "
            f"{info['cpu_percent']:>5.1f}% {_format_bytes_human(info['mem_bytes']):>11}"
        )
    return "\n".join(lines)


# %% [markdown]
# ## 10. CLI & Entrypoint
#
# Subcommand parser, startup reconciliation loop, output dispatcher, and script guard.


# %% 10.1 build_parser
def build_parser() -> argparse.ArgumentParser:
    """
    Build the CLI argument parser for ``manage_services.py``.

    """

    valid_group_help = ", ".join([*SERVICE_GROUPS.keys(), "all"])
    parser = argparse.ArgumentParser(
        description=f"Manage optional MyHub ({PROJECT_NAME}) Docker service groups independently."
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=Path(os.environ.get("STATE_FILE", str(DEFAULT_STATE_FILE))),
        help="Path to the synchronized dashboard state JSON file.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    status_parser = subparsers.add_parser("status", help="Inspect optional service groups.")
    status_parser.add_argument("--json", action="store_true", help="Print status as JSON.")

    metrics_parser = subparsers.add_parser(
        "metrics", help="Show live read-only status, CPU/RAM usage, detected profile, and VRAM."
    )
    metrics_parser.add_argument("--json", action="store_true", help="Print metrics as JSON.")
    metrics_parser.add_argument(
        "--ollama-url",
        default=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
        help="Ollama base URL for /api/ps VRAM query (default: http://127.0.0.1:11434).",
    )
    metrics_parser.add_argument(
        "--comfyui-url",
        default=os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188"),
        help="ComfyUI base URL for /system_stats VRAM query (default: http://127.0.0.1:8188).",
    )

    start_parser = subparsers.add_parser(
        "start", help="Start one or more optional groups (or 'all')."
    )
    start_parser.add_argument("groups", nargs="+", help=f"Group names: {valid_group_help}.")
    start_parser.add_argument(
        "--dry-run", action="store_true", help="Print planned actions without executing."
    )
    start_parser.add_argument("--json", action="store_true", help="Print result as JSON.")

    stop_parser = subparsers.add_parser("stop", help="Stop one or more optional groups (or 'all').")
    stop_parser.add_argument("groups", nargs="+", help=f"Group names: {valid_group_help}.")
    stop_parser.add_argument(
        "--dry-run", action="store_true", help="Print planned actions without executing."
    )
    stop_parser.add_argument("--json", action="store_true", help="Print result as JSON.")

    sync_parser = subparsers.add_parser(
        "sync",
        help="Refresh dashboard state from Docker or reconcile containers to saved desired state.",
    )
    sync_parser.add_argument(
        "--apply-desired",
        action="store_true",
        help="Start/stop containers so Docker matches the saved desired state.",
    )
    sync_parser.add_argument(
        "--updated-by",
        default="cli",
        help="Actor label recorded in the state snapshot (default: cli).",
    )
    sync_parser.add_argument(
        "--dry-run", action="store_true", help="Print planned actions without executing."
    )
    sync_parser.add_argument("--json", action="store_true", help="Print result as JSON.")

    serve_parser = subparsers.add_parser("serve", help="Run the private HTTP control API server.")
    serve_parser.add_argument(
        "--host",
        default=os.environ.get("CONTROL_HOST", DEFAULT_LISTEN_HOST),
        help=f"Bind address (default: {DEFAULT_LISTEN_HOST}).",
    )
    raw_port = os.environ.get("CONTROL_PORT", str(DEFAULT_LISTEN_PORT)).strip()
    try:
        default_port = int(raw_port) if raw_port else DEFAULT_LISTEN_PORT
    except ValueError:
        default_port = DEFAULT_LISTEN_PORT
    serve_parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help=f"Bind port (default: {DEFAULT_LISTEN_PORT}).",
    )
    serve_parser.add_argument(
        "--proxy-url",
        default=os.environ.get("DOCKER_PROXY_URL", DEFAULT_PROXY_URL),
        help=f"Docker socket proxy base URL (default: {DEFAULT_PROXY_URL}).",
    )
    serve_parser.add_argument(
        "--ollama-url",
        default=os.environ.get("OLLAMA_URL", DEFAULT_OLLAMA_URL),
        help=f"Ollama base URL for /api/ps VRAM query (default: {DEFAULT_OLLAMA_URL}).",
    )
    serve_parser.add_argument(
        "--comfyui-url",
        default=os.environ.get("COMFYUI_URL", DEFAULT_COMFYUI_URL),
        help=f"ComfyUI base URL for /system_stats VRAM query (default: {DEFAULT_COMFYUI_URL}).",
    )
    serve_parser.add_argument(
        "--reconcile-on-start",
        action="store_true",
        default=os.environ.get("RECONCILE_ON_START", "").strip().lower() in {"1", "true", "yes"},
        help="Reconcile Docker containers to the saved desired state when the API server boots.",
    )
    return parser


# %% 10.2 reconcile_on_startup
def reconcile_on_startup(
    controller: ServiceController,
    *,
    max_attempts: int = 10,
    retry_delay_seconds: float = 3.0,
) -> bool:
    """
    Reconcile optional containers to saved ``desired`` state with retries on boot.

    Returns ``True`` when reconciliation succeeds, or ``False`` if all retries fail or the
    state file is corrupt (to avoid auto-starting every group from fallback defaults).

    """

    _, corrupted = load_state_file_checked(controller.state_path, backup_on_error=True)
    if corrupted:
        sys.stderr.write(
            "[stack-control] Skipping startup reconcile because the state file could not be "
            "parsed safely.\n"
        )
        sys.stderr.flush()
        return False

    for attempt in range(1, max_attempts + 1):
        try:
            snapshot = controller.sync(apply_desired=True, updated_by="startup-reconcile")
            changed = [
                item
                for item in snapshot.get("actions", [])
                if item.startswith(("started ", "stopped "))
            ]
            summary = ", ".join(changed) if changed else "all groups already match saved state"
            sys.stdout.write(f"[stack-control] Startup reconcile complete: {summary}\n")
            sys.stdout.flush()
            return True
        except ControlError as exc:
            sys.stderr.write(
                f"[stack-control] Startup reconcile attempt {attempt}/{max_attempts} failed: {exc}\n"
            )
            sys.stderr.flush()
            if attempt < max_attempts:
                time.sleep(retry_delay_seconds)
    return False


# %% 10.3 _print_result
def _print_result(payload: dict[str, Any], as_json: bool) -> None:
    """
    Write either JSON or human-readable output for CLI commands.

    """

    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        return
    if payload.get("dry_run"):
        sys.stdout.write(f"[DRY RUN] {payload['action']}:\n")
        for action in payload.get("planned_actions", []):
            sys.stdout.write(f"  - {action}\n")
        return
    if "actions" in payload:
        for action in payload["actions"]:
            sys.stdout.write(f"  - {action}\n")
    sys.stdout.write(format_status_table(payload) + "\n")


# %% 10.4 main
def main(argv: list[str] | None = None) -> int:
    """
    Run the CLI or private API server based on parsed arguments.

    """

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "serve":
            control_token = os.environ.get("STACK_CONTROL_TOKEN", "").strip()
            if not control_token:
                sys.stderr.write(
                    "Error: STACK_CONTROL_TOKEN must be set before starting stack-control.\n"
                )
                return 1
            dashboard_hostname = os.environ.get("DASHBOARD_HOSTNAME", f":{args.port}")
            allowed_hosts = build_allowed_hosts(dashboard_hostname, args.port)
            backend: ContainerBackend = DockerProxyBackend(proxy_url=args.proxy_url)
            controller = ServiceController(
                backend=backend,
                state_path=args.state_file,
                ollama_url=args.ollama_url,
                comfyui_url=args.comfyui_url,
            )
            handler = make_api_handler(
                controller,
                auth_token=control_token,
                allowed_hosts=allowed_hosts,
                require_csrf_header=True,
            )
            server = ThreadingHTTPServer((args.host, args.port), handler)
            sys.stdout.write(
                f"[stack-control] Listening on http://{args.host}:{args.port} "
                f"(proxy={args.proxy_url}, ollama={args.ollama_url}, comfyui={args.comfyui_url}, "
                f"state={args.state_file}, reconcile_on_start={args.reconcile_on_start})\n"
            )
            sys.stdout.flush()
            if args.reconcile_on_start:
                threading.Thread(
                    target=reconcile_on_startup,
                    args=(controller,),
                    name="startup-reconcile",
                    daemon=True,
                ).start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
            return 0

        if args.command == "metrics":
            controller = ServiceController(
                backend=DockerCliBackend(),
                state_path=args.state_file,
                ollama_url=args.ollama_url,
                comfyui_url=args.comfyui_url,
            )
            result = controller.get_metrics(force_refresh=True)
            if args.json:
                sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            else:
                sys.stdout.write(format_metrics_table(result) + "\n")
            return 0

        controller = ServiceController(backend=DockerCliBackend(), state_path=args.state_file)

        if args.command == "status":
            result = controller.refresh_status(updated_by="cli")
            _print_result(result, as_json=args.json)
            return 0

        if args.command == "start":
            result = controller.set_groups_running(
                group_names=args.groups,
                running=True,
                updated_by="cli",
                dry_run=args.dry_run,
            )
            _print_result(result, as_json=args.json)
            return 0

        if args.command == "stop":
            result = controller.set_groups_running(
                group_names=args.groups,
                running=False,
                updated_by="cli",
                dry_run=args.dry_run,
            )
            _print_result(result, as_json=args.json)
            return 0

        if args.command == "sync":
            result = controller.sync(
                apply_desired=args.apply_desired,
                updated_by=args.updated_by,
                dry_run=args.dry_run,
            )
            _print_result(result, as_json=args.json)
            return 0
    except ControlError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1

    return 0


# %% 10.5 Script Entrypoint
if __name__ == "__main__":
    raise SystemExit(main())
