#!/usr/bin/env python3
"""Independent CLI and private HTTP control API for optional MyHub services.

This module manages four memory-intensive optional service groups without
modifying ``docker-compose.yml`` or ``.env``:

- ``neo4j``: ``neo4j``
- ``langflow``: ``langflow``
- ``qdrant``: ``qdrant``
- ``langfuse``: stage 1 (``langfuse-postgres``, ``langfuse-clickhouse``,
  ``langfuse-minio``) followed by stage 2 (``langfuse-web``,
  ``langfuse-worker``). The shared ``redis`` container is explicitly excluded
  so ``searxng`` and ``n8n`` remain unaffected.

It supports two execution modes:

- Host CLI (default): uses the local ``docker`` binary.
- Private API server (``serve``): exposes a minimal stdlib HTTP API intended
  to run behind Caddy in private mode against ``docker-socket-proxy``.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, quote, urlparse

PROJECT_NAME = "localai"
SCHEMA_VERSION = 1
DEFAULT_STATE_FILE = Path(__file__).resolve().parent / "dashboard" / "state" / "services-state.json"
DEFAULT_PROXY_URL = "http://docker-socket-proxy:2375"
DEFAULT_LISTEN_HOST = "0.0.0.0"  # noqa: S104 - container listens on private Docker network
DEFAULT_LISTEN_PORT = 8095
DEFAULT_HEALTH_TIMEOUT_SECONDS = 90
DEFAULT_HEALTH_POLL_SECONDS = 2.0
DEFAULT_STOP_TIMEOUT_SECONDS = 15
DEFAULT_HTTP_TIMEOUT_SECONDS = 30.0
DEFAULT_CLI_TIMEOUT_SECONDS = 60.0
MIN_HEALTH_POLL_SECONDS = 0.05


@dataclass(frozen=True)
class ServiceGroup:
    """Definition of an optional service group and its startup stages."""

    name: str
    label: str
    description: str
    start_stages: tuple[tuple[str, ...], ...]
    dashboard_services: tuple[str, ...]
    wait_for_health: bool = False

    @property
    def containers(self) -> tuple[str, ...]:
        """Return all container names belonging to this group in start order."""
        return tuple(name for stage in self.start_stages for name in stage)

    @property
    def stop_stages(self) -> tuple[tuple[str, ...], ...]:
        """Return stages in reverse order for graceful shutdown."""
        return tuple(reversed(self.start_stages))


SERVICE_GROUPS: dict[str, ServiceGroup] = {
    "neo4j": ServiceGroup(
        name="neo4j",
        label="Neo4j",
        description="Knowledge graph database (GraphRAG / LightRAG).",
        start_stages=(("localai-neo4j-1",),),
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
}

ALLOWED_CONTAINERS: frozenset[str] = frozenset(
    container for group in SERVICE_GROUPS.values() for container in group.containers
)
EXCLUDED_SHARED_CONTAINERS: frozenset[str] = frozenset(
    {"redis", "caddy", "db", "litellm", "litellm-db-init"}
)


class ControlError(RuntimeError):
    """Raised when a service control request fails validation or execution."""


class ContainerBackend(Protocol):
    """Backend protocol for inspecting, starting, and stopping containers."""

    def inspect_container(self, container_name: str) -> dict[str, Any] | None:
        """Return raw Docker inspect JSON for ``container_name``, or ``None`` if missing."""

    def start_container(self, container_name: str) -> None:
        """Start an existing container by name."""

    def stop_container(self, container_name: str, timeout_seconds: int) -> None:
        """Stop a running container by name with a graceful timeout."""


def _validate_container_allowed(container_name: str) -> None:
    """Ensure ``container_name`` belongs to the optional-group whitelist."""
    if container_name in EXCLUDED_SHARED_CONTAINERS or container_name not in ALLOWED_CONTAINERS:
        raise ControlError(f"Container '{container_name}' is not allowed for optional control.")


def _validate_project_label(container_name: str, inspect_data: dict[str, Any]) -> None:
    """Ensure the inspected container belongs to the ``localai`` Compose project."""
    config = inspect_data.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    project = labels.get("com.docker.compose.project") if isinstance(labels, dict) else None
    if project != PROJECT_NAME:
        raise ControlError(
            f"Refusing to control '{container_name}': expected Compose project '{PROJECT_NAME}', "
            f"found '{project}'."
        )


def _extract_container_state(inspect_data: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize Docker inspect data into a compact status dictionary."""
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


def _summarize_group_status(container_states: dict[str, dict[str, Any]]) -> str:
    """Compute aggregate group state from individual container states."""
    states = list(container_states.values())
    if not states or all(not item["exists"] for item in states):
        return "missing"
    running_count = sum(1 for item in states if item["running"])
    if running_count == len(states):
        return "running"
    if running_count == 0:
        return "stopped"
    return "partial"


class DockerCliBackend:
    """Container backend backed by the local ``docker`` CLI binary."""

    def __init__(self, timeout_seconds: float = DEFAULT_CLI_TIMEOUT_SECONDS) -> None:
        """Initialize the CLI backend with a per-command timeout."""
        self._timeout_seconds = timeout_seconds

    def inspect_container(self, container_name: str) -> dict[str, Any] | None:
        """Inspect a container using ``docker inspect``."""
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
        """Start an existing container using ``docker start``."""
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
        """Stop a container using ``docker stop``."""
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


class DockerProxyBackend:
    """Container backend talking to ``tecnativa/docker-socket-proxy`` over HTTP."""

    def __init__(
        self,
        proxy_url: str = DEFAULT_PROXY_URL,
        timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    ) -> None:
        """Initialize the HTTP proxy backend with explicit URL and timeout."""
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
        """Send an HTTP request to the Docker socket proxy with strict status handling."""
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
        """Inspect a container through ``GET /containers/<name>/json``."""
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
        """Start a container through ``POST /containers/<name>/start``."""
        _validate_container_allowed(container_name)
        encoded = quote(container_name, safe="")
        self._request(
            "POST",
            f"/containers/{encoded}/start",
            frozenset({HTTPStatus.NO_CONTENT, HTTPStatus.NOT_MODIFIED}),
        )

    def stop_container(self, container_name: str, timeout_seconds: int) -> None:
        """Stop a container through ``POST /containers/<name>/stop``."""
        _validate_container_allowed(container_name)
        encoded = quote(container_name, safe="")
        self._request(
            "POST",
            f"/containers/{encoded}/stop?t={timeout_seconds}",
            frozenset({HTTPStatus.NO_CONTENT, HTTPStatus.NOT_MODIFIED}),
        )


def resolve_target_groups(targets: list[str]) -> list[str]:
    """Expand and deduplicate CLI/API group targets, supporting ``all``."""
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
            raise ControlError(f"Unknown service group '{raw_target}'. Valid targets: {valid}.")
    if not resolved:
        raise ControlError("At least one service group (or 'all') is required.")
    return resolved


def default_desired_state() -> dict[str, bool]:
    """Return the default desired state with every optional group enabled."""
    return dict.fromkeys(SERVICE_GROUPS, True)


def load_state_file(state_path: Path) -> dict[str, Any]:
    """Load the persisted dashboard state JSON, falling back to defaults if absent."""
    if not state_path.exists():
        return {"desired": default_desired_state()}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"desired": default_desired_state()}
    if not isinstance(data, dict):
        return {"desired": default_desired_state()}
    return data


def _normalize_desired(raw_desired: Any) -> dict[str, bool]:
    """Normalize persisted desired flags against the current group catalog."""
    defaults = default_desired_state()
    if not isinstance(raw_desired, dict):
        return defaults
    return {
        group_name: bool(raw_desired[group_name])
        if group_name in raw_desired
        else defaults[group_name]
        for group_name in SERVICE_GROUPS
    }


def write_state_atomic(state_path: Path, payload: dict[str, Any]) -> None:
    """Atomically write the state snapshot JSON to disk using UTF-8 encoding."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = state_path.with_name(
        f".{state_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    try:
        temp_path.write_text(serialized, encoding="utf-8")
        temp_path.replace(state_path)
    finally:
        if temp_path.exists():
            with contextlib.suppress(OSError):
                temp_path.unlink()


def _utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as ISO-8601."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class ServiceController:
    """Coordinates staged start/stop operations and synchronized state persistence."""

    def __init__(
        self,
        backend: ContainerBackend,
        state_path: Path = DEFAULT_STATE_FILE,
        health_timeout_seconds: int = DEFAULT_HEALTH_TIMEOUT_SECONDS,
        health_poll_seconds: float = DEFAULT_HEALTH_POLL_SECONDS,
        stop_timeout_seconds: int = DEFAULT_STOP_TIMEOUT_SECONDS,
    ) -> None:
        """Initialize the controller with a Docker backend and state file path."""
        self._backend = backend
        self._state_path = state_path
        self._health_timeout_seconds = health_timeout_seconds
        self._health_poll_seconds = max(MIN_HEALTH_POLL_SECONDS, health_poll_seconds)
        self._stop_timeout_seconds = stop_timeout_seconds
        self._lock = threading.Lock()

    @property
    def state_path(self) -> Path:
        """Return the path of the synchronized state snapshot file."""
        return self._state_path

    def build_snapshot(
        self,
        desired: dict[str, bool],
        updated_by: str,
    ) -> dict[str, Any]:
        """Inspect all managed groups and construct a synchronized state snapshot."""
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
            group_in_sync = (
                actual_status == "running" if want_running else actual_status == "stopped"
            )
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

    def refresh_status(self, updated_by: str = "cli") -> dict[str, Any]:
        """Inspect Docker and persist a refreshed snapshot without altering desired flags."""
        with self._lock:
            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            snapshot = self.build_snapshot(desired=desired, updated_by=updated_by)
            write_state_atomic(self._state_path, snapshot)
            return snapshot

    def _inspect_and_validate_container(self, container_name: str) -> dict[str, Any] | None:
        """Inspect a container and validate its Compose project label when present."""
        inspect_data = self._backend.inspect_container(container_name)
        if inspect_data is None:
            return None
        _validate_project_label(container_name, inspect_data)
        return inspect_data

    def _wait_for_stage_healthy(self, stage: tuple[str, ...]) -> None:
        """Poll containers in a stage until all report ``healthy`` (or timeout)."""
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
                if health == "healthy":
                    continue
                if health is None and normalized["running"]:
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
        """Start one group in staged order, optionally skipping already-running containers."""
        actions: list[str] = []
        for stage_index, stage in enumerate(group.start_stages):
            present_containers: list[str] = []
            for container_name in stage:
                if dry_run:
                    actions.append(f"start {container_name}")
                    continue
                inspect_data = self._inspect_and_validate_container(container_name)
                if inspect_data is None:
                    raise ControlError(
                        f"Container '{container_name}' does not exist yet. "
                        "Run 'python start_services.py' first to create stack containers."
                    )
                if only_if_needed and _extract_container_state(inspect_data)["running"]:
                    actions.append(f"already running {container_name}")
                    present_containers.append(container_name)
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
        """Stop one group in reverse staged order, optionally skipping stopped containers."""
        actions: list[str] = []
        for stage in group.stop_stages:
            for container_name in stage:
                if dry_run:
                    actions.append(f"stop {container_name}")
                    continue
                inspect_data = self._inspect_and_validate_container(container_name)
                if inspect_data is None:
                    actions.append(f"skipped missing {container_name}")
                    continue
                if only_if_needed and not _extract_container_state(inspect_data)["running"]:
                    actions.append(f"already stopped {container_name}")
                    continue
                self._backend.stop_container(
                    container_name, timeout_seconds=self._stop_timeout_seconds
                )
                actions.append(f"stopped {container_name}")
        return actions

    def set_groups_running(
        self,
        group_names: list[str],
        running: bool,
        updated_by: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Start or stop one or more optional groups and persist synchronized state."""
        targets = resolve_target_groups(group_names)
        with self._lock:
            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            actions: list[str] = []

            for group_name in targets:
                group = SERVICE_GROUPS[group_name]
                if running:
                    actions.extend(self._start_group_unlocked(group, dry_run=dry_run))
                else:
                    actions.extend(self._stop_group_unlocked(group, dry_run=dry_run))
                desired[group_name] = running

            if dry_run:
                return {
                    "dry_run": True,
                    "action": "start" if running else "stop",
                    "groups": targets,
                    "planned_actions": actions,
                    "desired": desired,
                }

            snapshot = self.build_snapshot(desired=desired, updated_by=updated_by)
            snapshot["actions"] = actions
            write_state_atomic(self._state_path, snapshot)
            return snapshot

    def sync(
        self,
        apply_desired: bool,
        updated_by: str,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Refresh state from Docker, or reconcile Docker containers to match saved ``desired``."""
        with self._lock:
            existing = load_state_file(self._state_path)
            desired = _normalize_desired(existing.get("desired"))
            actions: list[str] = []

            if apply_desired:
                for group_name, group in SERVICE_GROUPS.items():
                    if desired[group_name]:
                        actions.extend(
                            self._start_group_unlocked(group, dry_run=dry_run, only_if_needed=True)
                        )
                    else:
                        actions.extend(
                            self._stop_group_unlocked(group, dry_run=dry_run, only_if_needed=True)
                        )

            if dry_run:
                return {
                    "dry_run": True,
                    "action": "sync-apply" if apply_desired else "sync-refresh",
                    "planned_actions": actions,
                    "desired": desired,
                }

            snapshot = self.build_snapshot(desired=desired, updated_by=updated_by)
            if actions:
                snapshot["actions"] = actions
            write_state_atomic(self._state_path, snapshot)
            return snapshot


def make_api_handler(controller: ServiceController) -> type[BaseHTTPRequestHandler]:
    """Build an HTTP request handler class bound to ``controller``."""

    class ControlRequestHandler(BaseHTTPRequestHandler):
        """HTTP handler exposing the private dashboard optional-services API."""

        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            """Emit concise single-line logs to stderr."""
            sys.stderr.write(f"[stack-control] {self.address_string()} - {format % args}\n")

        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            """Serialize and write a JSON response with ``no-store`` caching."""
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(int(status))
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            """Handle ``GET /api/control/status``."""
            parsed = urlparse(self.path)
            if parsed.path != "/api/control/status":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
                return
            try:
                snapshot = controller.refresh_status(updated_by="api")
                self._send_json(HTTPStatus.OK, snapshot)
            except ControlError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})

        def do_POST(self) -> None:
            """Handle group start/stop and sync POST endpoints."""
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
                status = (
                    HTTPStatus.BAD_REQUEST
                    if "Unknown service group" in str(exc) or "not allowed" in str(exc)
                    else HTTPStatus.BAD_GATEWAY
                )
                self._send_json(status, {"error": str(exc)})

    return ControlRequestHandler


def format_status_table(snapshot: dict[str, Any]) -> str:
    """Format a human-readable status summary for terminal output."""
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


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``manage_services.py``."""
    parser = argparse.ArgumentParser(
        description="Manage optional MyHub (localai) Docker service groups independently."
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

    start_parser = subparsers.add_parser(
        "start", help="Start one or more optional groups (or 'all')."
    )
    start_parser.add_argument(
        "groups", nargs="+", help="Group names: neo4j, langflow, qdrant, langfuse, all."
    )
    start_parser.add_argument(
        "--dry-run", action="store_true", help="Print planned actions without executing."
    )
    start_parser.add_argument("--json", action="store_true", help="Print result as JSON.")

    stop_parser = subparsers.add_parser("stop", help="Stop one or more optional groups (or 'all').")
    stop_parser.add_argument(
        "groups", nargs="+", help="Group names: neo4j, langflow, qdrant, langfuse, all."
    )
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
    serve_parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("CONTROL_PORT", str(DEFAULT_LISTEN_PORT))),
        help=f"Bind port (default: {DEFAULT_LISTEN_PORT}).",
    )
    serve_parser.add_argument(
        "--proxy-url",
        default=os.environ.get("DOCKER_PROXY_URL", DEFAULT_PROXY_URL),
        help=f"Docker socket proxy base URL (default: {DEFAULT_PROXY_URL}).",
    )
    serve_parser.add_argument(
        "--reconcile-on-start",
        action="store_true",
        default=os.environ.get("RECONCILE_ON_START", "").strip().lower() in {"1", "true", "yes"},
        help="Reconcile Docker containers to the saved desired state when the API server boots.",
    )
    return parser


def reconcile_on_startup(
    controller: ServiceController,
    *,
    max_attempts: int = 10,
    retry_delay_seconds: float = 3.0,
) -> bool:
    """Reconcile optional containers to saved ``desired`` state with retries on boot.

    Returns ``True`` when reconciliation succeeds, or ``False`` if all retries fail.
    """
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


def _print_result(payload: dict[str, Any], as_json: bool) -> None:
    """Write either JSON or human-readable output for CLI commands."""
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


def main(argv: list[str] | None = None) -> int:
    """Run the CLI or private API server based on parsed arguments."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "serve":
            backend: ContainerBackend = DockerProxyBackend(proxy_url=args.proxy_url)
            controller = ServiceController(backend=backend, state_path=args.state_file)
            server = ThreadingHTTPServer((args.host, args.port), make_api_handler(controller))
            sys.stdout.write(
                f"[stack-control] Listening on http://{args.host}:{args.port} "
                f"(proxy={args.proxy_url}, state={args.state_file}, "
                f"reconcile_on_start={args.reconcile_on_start})\n"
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


if __name__ == "__main__":
    raise SystemExit(main())
