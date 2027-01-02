"""Unit tests for manage_services.py and start_services.py snapshot integration."""

from __future__ import annotations

import json
import threading
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest

import manage_services
import start_services


def _make_inspect(
    *,
    running: bool,
    health: str | None = None,
    project: str = "localai",
) -> dict[str, Any]:
    """Build a minimal Docker inspect payload for testing."""
    state: dict[str, Any] = {
        "Status": "running" if running else "exited",
        "Running": running,
    }
    if health is not None:
        state["Health"] = {"Status": health}
    return {
        "State": state,
        "Config": {"Labels": {"com.docker.compose.project": project}},
    }


class FakeDockerBackend:
    """In-memory Docker backend recording calls and simulating health transitions."""

    def __init__(self, initial: dict[str, dict[str, Any] | None]) -> None:
        """Initialize the fake backend with container inspect payloads."""
        self.containers = dict(initial)
        self.events: list[str] = []
        self._health_polls: dict[str, int] = {}

    def inspect_container(self, container_name: str) -> dict[str, Any] | None:
        """Return container inspect data, flipping starting -> healthy on second poll."""
        payload = self.containers.get(container_name)
        if payload is None:
            return None
        state = payload.get("State", {})
        health_obj = state.get("Health")
        if isinstance(health_obj, dict) and health_obj.get("Status") == "starting":
            count = self._health_polls.get(container_name, 0) + 1
            self._health_polls[container_name] = count
            if count >= 2:
                health_obj["Status"] = "healthy"
        return payload

    def start_container(self, container_name: str) -> None:
        """Record start and mark container running."""
        self.events.append(f"start:{container_name}")
        payload = self.containers.get(container_name)
        if payload is None:
            raise manage_services.ControlError(f"missing {container_name}")
        payload["State"]["Running"] = True
        payload["State"]["Status"] = "running"

    def stop_container(self, container_name: str, timeout_seconds: int) -> None:
        """Record stop and mark container exited."""
        self.events.append(f"stop:{container_name}")
        payload = self.containers.get(container_name)
        if payload is None:
            return
        payload["State"]["Running"] = False
        payload["State"]["Status"] = "exited"
        if "Health" in payload["State"]:
            payload["State"]["Health"]["Status"] = "unhealthy"

    def collect_container_metrics(self) -> dict[str, dict[str, Any]]:
        """Return deterministic read-only metrics derived from in-memory container states."""
        self.events.append("collect_metrics")
        metrics: dict[str, dict[str, Any]] = {}
        for name, payload in self.containers.items():
            if payload is None:
                continue
            state = payload.get("State", {})
            labels = payload.get("Config", {}).get("Labels", {})
            running = bool(state.get("Running"))
            health_obj = state.get("Health")
            health = str(health_obj.get("Status")).lower() if isinstance(health_obj, dict) else None
            metrics[name] = {
                "service": str(labels.get("com.docker.compose.service") or name),
                "status": "running" if running else "exited",
                "running": running,
                "health": health,
                "cpu_percent": 1.25 if running else 0.0,
                "mem_bytes": 100 * 1024 * 1024 if running else 0,
                "mem_limit_bytes": 512 * 1024 * 1024 if running else None,
            }
        return metrics


def _default_containers(
    *,
    running: bool = True,
    langfuse_starting: bool = False,
    supabase_extras_starting: bool = False,
    comfyui_running: bool | None = False,
) -> dict[str, dict[str, Any] | None]:
    """Create a complete fake set of managed optional containers."""
    langfuse_health = "starting" if langfuse_starting else ("healthy" if running else "unhealthy")
    supa_health = (
        "starting" if supabase_extras_starting else ("healthy" if running else "unhealthy")
    )
    containers: dict[str, dict[str, Any] | None] = {
        "localai-neo4j-1": _make_inspect(running=running),
        "langflow": _make_inspect(running=running),
        "qdrant": _make_inspect(running=running),
        "langfuse-postgres": _make_inspect(running=running, health=langfuse_health),
        "langfuse-clickhouse": _make_inspect(running=running, health=langfuse_health),
        "langfuse-minio": _make_inspect(running=running, health=langfuse_health),
        "langfuse-web": _make_inspect(running=running),
        "langfuse-worker": _make_inspect(running=running),
        "open-webui": _make_inspect(running=running, health="healthy" if running else "unhealthy"),
        "n8n": _make_inspect(running=running),
        "supabase-imgproxy": _make_inspect(running=running, health=supa_health),
        "supabase-meta": _make_inspect(running=running, health=supa_health),
        "realtime-dev.supabase-realtime": _make_inspect(running=running, health=supa_health),
        "supabase-edge-functions": _make_inspect(running=running, health=supa_health),
        "supabase-storage": _make_inspect(running=running, health=supa_health),
        "supabase-studio": _make_inspect(running=running, health=supa_health),
    }
    if comfyui_running is not None:
        containers["comfyui"] = _make_inspect(running=comfyui_running)
    return containers


def test_redis_and_core_services_are_excluded() -> None:
    """Shared infrastructure and Supabase core containers must never appear in managed groups."""
    for excluded in (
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
    ):
        assert excluded not in manage_services.ALLOWED_CONTAINERS
        with pytest.raises(manage_services.ControlError):
            manage_services._validate_container_allowed(excluded)


def test_supabase_extras_staged_start_and_reverse_stop(tmp_path: Path) -> None:
    """supabase-extras starts dependencies first, waits healthy, and stops studio/storage first."""
    backend = FakeDockerBackend(_default_containers(running=False, supabase_extras_starting=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(
        backend=backend,
        state_path=state_file,
        health_timeout_seconds=5,
        health_poll_seconds=0.05,
    )

    started = controller.set_groups_running(["supabase-extras"], running=True, updated_by="cli")
    assert started["groups"]["supabase-extras"]["status"] == "running"
    assert backend.events[:4] == [
        "start:supabase-imgproxy",
        "start:supabase-meta",
        "start:realtime-dev.supabase-realtime",
        "start:supabase-edge-functions",
    ]
    assert backend.events[4:] == [
        "start:supabase-storage",
        "start:supabase-studio",
    ]

    backend.events.clear()
    stopped = controller.set_groups_running(["supabase-extras"], running=False, updated_by="cli")
    assert stopped["groups"]["supabase-extras"]["status"] == "stopped"
    assert backend.events[:2] == [
        "stop:supabase-storage",
        "stop:supabase-studio",
    ]
    assert backend.events[2:] == [
        "stop:supabase-imgproxy",
        "stop:supabase-meta",
        "stop:realtime-dev.supabase-realtime",
        "stop:supabase-edge-functions",
    ]


def test_langfuse_staged_start_waits_for_health_and_stops_in_reverse(tmp_path: Path) -> None:
    """Langfuse starts data stores first, waits for healthy, and stops web/worker first."""
    backend = FakeDockerBackend(_default_containers(running=False, langfuse_starting=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(
        backend=backend,
        state_path=state_file,
        health_timeout_seconds=5,
        health_poll_seconds=0.05,
    )

    started = controller.set_groups_running(["langfuse"], running=True, updated_by="cli")
    assert started["groups"]["langfuse"]["status"] == "running"
    assert started["desired"]["langfuse"] is True
    assert state_file.exists()

    assert backend.events[:3] == [
        "start:langfuse-postgres",
        "start:langfuse-clickhouse",
        "start:langfuse-minio",
    ]
    assert backend.events[3:] == [
        "start:langfuse-web",
        "start:langfuse-worker",
    ]

    backend.events.clear()
    stopped = controller.set_groups_running(["langfuse"], running=False, updated_by="cli")
    assert stopped["groups"]["langfuse"]["status"] == "stopped"
    assert stopped["desired"]["langfuse"] is False
    assert backend.events[:2] == [
        "stop:langfuse-web",
        "stop:langfuse-worker",
    ]
    assert backend.events[2:] == [
        "stop:langfuse-postgres",
        "stop:langfuse-clickhouse",
        "stop:langfuse-minio",
    ]


def test_all_target_and_dry_run_do_not_touch_docker_or_state(tmp_path: Path) -> None:
    """Dry-run with 'all' reports planned actions without mutating containers or state."""
    backend = FakeDockerBackend(_default_containers(running=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)

    result = controller.set_groups_running(["all"], running=False, updated_by="cli", dry_run=True)
    assert result["dry_run"] is True
    assert result["groups"] == [
        "neo4j",
        "langflow",
        "qdrant",
        "langfuse",
        "open-webui",
        "n8n",
        "supabase-extras",
        "comfyui",
    ]
    assert backend.events == []
    assert not state_file.exists()


def test_project_label_guard_rejects_foreign_container(tmp_path: Path) -> None:
    """Refuse to stop/start containers belonging to a different Compose project."""
    containers = _default_containers(running=True)
    containers["localai-neo4j-1"] = _make_inspect(running=True, project="other-project")
    backend = FakeDockerBackend(containers)
    controller = manage_services.ServiceController(
        backend=backend,
        state_path=tmp_path / "services-state.json",
    )

    with pytest.raises(manage_services.ControlError, match="localai"):
        controller.set_groups_running(["neo4j"], running=False, updated_by="cli")
    assert backend.events == []


def test_sync_detects_drift_and_applies_saved_desired_state(tmp_path: Path) -> None:
    """Sync detects drift between desired JSON and Docker, then reconciles on apply."""
    backend = FakeDockerBackend(_default_containers(running=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)

    # Save desired state with neo4j stopped.
    controller.set_groups_running(["neo4j"], running=False, updated_by="cli")
    assert state_file.exists()

    # Simulate Docker restarting neo4j externally (e.g. restart: always on reboot).
    neo4j_payload = backend.containers["localai-neo4j-1"]
    assert neo4j_payload is not None
    neo4j_payload["State"]["Running"] = True
    neo4j_payload["State"]["Status"] = "running"

    refreshed = controller.sync(apply_desired=False, updated_by="start_services")
    assert refreshed["in_sync"] is False
    assert refreshed["groups"]["neo4j"]["desired"] is False
    assert refreshed["groups"]["neo4j"]["status"] == "running"

    reconciled = controller.sync(apply_desired=True, updated_by="cli")
    assert reconciled["in_sync"] is True
    assert reconciled["groups"]["neo4j"]["status"] == "stopped"


def test_http_api_routes_and_whitelist(tmp_path: Path) -> None:
    """Private HTTP control API supports status, group toggle, all, sync, and rejects invalid groups."""
    backend = FakeDockerBackend(_default_containers(running=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(
        backend=backend,
        state_path=state_file,
        health_timeout_seconds=5,
        health_poll_seconds=0.05,
    )
    handler_class = manage_services.make_api_handler(controller)
    server = manage_services.ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/control/status")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert body["in_sync"] is True
        assert set(body["groups"].keys()) == {
            "neo4j",
            "langflow",
            "qdrant",
            "langfuse",
            "open-webui",
            "n8n",
            "supabase-extras",
            "comfyui",
        }

        conn.request("POST", "/api/control/groups/qdrant/stop")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert body["groups"]["qdrant"]["status"] == "stopped"
        assert body["updated_by"] == "api"

        conn.request("POST", "/api/control/groups/redis/stop")
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 400

        conn.request("POST", "/api/control/groups/all/start")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert body["groups"]["qdrant"]["status"] == "running"

        conn.request("GET", "/api/control/unknown")
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 404
        conn.close()
    finally:
        server.shutdown()
        server.server_close()


def test_start_services_refresh_is_non_blocking_on_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """start_services.refresh_optional_services_state must warn instead of raising."""

    def fail_run(*args: Any, **kwargs: Any) -> Any:
        raise OSError("docker unavailable")

    monkeypatch.setattr(start_services.subprocess, "run", fail_run)
    # Should return cleanly without raising.
    start_services.refresh_optional_services_state()


def test_cli_json_output_and_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI supports --dry-run and --json flags cleanly."""
    state_file = tmp_path / "services-state.json"
    exit_code = manage_services.main(
        ["--state-file", str(state_file), "stop", "neo4j", "qdrant", "--dry-run", "--json"]
    )
    assert exit_code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["dry_run"] is True
    assert captured["groups"] == ["neo4j", "qdrant"]
    assert captured["planned_actions"] == ["stop localai-neo4j-1", "stop qdrant"]


def test_sync_apply_skips_already_matching_containers(tmp_path: Path) -> None:
    """sync(apply_desired=True) only starts stopped desired-ON and stops running desired-OFF."""
    containers = _default_containers(running=False)
    containers["qdrant"] = _make_inspect(running=True)
    containers["localai-neo4j-1"] = _make_inspect(running=True)
    backend = FakeDockerBackend(containers)
    state_file = tmp_path / "services-state.json"
    state_file.write_text(
        json.dumps(
            {
                "desired": {
                    "neo4j": True,
                    "langflow": False,
                    "qdrant": False,
                    "langfuse": False,
                    "open-webui": False,
                    "n8n": False,
                    "supabase-extras": False,
                }
            }
        ),
        encoding="utf-8",
    )

    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    result = controller.sync(apply_desired=True, updated_by="startup-reconcile")

    assert result["in_sync"] is True
    assert backend.events == ["stop:qdrant"]


def test_reconcile_on_startup_retries_until_success(tmp_path: Path) -> None:
    """reconcile_on_startup retries transient proxy errors and succeeds once reachable."""
    backend = FakeDockerBackend(_default_containers(running=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    attempts = 0
    original_sync = controller.sync

    def flaky_sync(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise manage_services.ControlError("proxy not ready")
        return original_sync(*args, **kwargs)

    controller.sync = flaky_sync  # type: ignore[method-assign]
    assert manage_services.reconcile_on_startup(
        controller, max_attempts=3, retry_delay_seconds=0.01
    )
    assert attempts == 2


def test_metrics_computation_cache_ollama_offline_and_no_state_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_metrics must be read-only, cache responses for TTL, and tolerate offline Ollama."""
    assert (
        manage_services._compute_cpu_percent(
            {
                "cpu_stats": {
                    "cpu_usage": {"total_usage": 200},
                    "system_cpu_usage": 2000,
                    "online_cpus": 4,
                },
                "precpu_stats": {
                    "cpu_usage": {"total_usage": 100},
                    "system_cpu_usage": 1000,
                },
            }
        )
        == 40.0
    )
    mem_used, mem_limit = manage_services._compute_mem_bytes(
        {
            "memory_stats": {
                "usage": 500_000_000,
                "limit": 1_000_000_000,
                "stats": {"inactive_file": 100_000_000},
            }
        }
    )
    assert mem_used == 400_000_000
    assert mem_limit == 1_000_000_000

    assert manage_services._detect_profile_from_containers(
        {"ollama": {"service": "ollama-gpu", "status": "running"}}
    ) == ("gpu-nvidia", "ollama-gpu")
    assert manage_services._detect_profile_from_containers({}) == ("none", None)

    containers = _default_containers(running=True)
    containers["ollama"] = {
        "State": {"Status": "running", "Running": True},
        "Config": {
            "Labels": {
                "com.docker.compose.project": "localai",
                "com.docker.compose.service": "ollama-gpu",
            }
        },
    }
    backend = FakeDockerBackend(containers)
    state_file = tmp_path / "services-state.json"
    monkeypatch.setattr(
        manage_services,
        "fetch_ollama_ps",
        lambda url: {"reachable": False, "vram_bytes": None, "models": []},
    )
    controller = manage_services.ServiceController(
        backend=backend,
        state_path=state_file,
        metrics_cache_seconds=15.0,
    )

    first = controller.get_metrics()
    assert first["cached"] is False
    assert first["detected_profile"] == "gpu-nvidia"
    assert first["ollama"]["reachable"] is False
    assert first["ollama"]["vram_bytes"] is None
    assert not state_file.exists()

    second = controller.get_metrics()
    assert second["cached"] is True
    assert backend.events.count("collect_metrics") == 1

    # Immediate force_refresh is coalesced behind MIN_FORCE_REFRESH_INTERVAL_SECONDS.
    coalesced = controller.get_metrics(force_refresh=True)
    assert coalesced["cached"] is True
    assert backend.events.count("collect_metrics") == 1

    controller._metrics_cached_at -= manage_services.MIN_FORCE_REFRESH_INTERVAL_SECONDS + 0.1
    refreshed = controller.get_metrics(force_refresh=True)
    assert refreshed["cached"] is False
    assert backend.events.count("collect_metrics") == 2


def test_new_groups_default_desired_true_when_absent_from_saved_state(tmp_path: Path) -> None:
    """Existing state files missing new groups must treat them as desired=True."""
    state_file = tmp_path / "services-state.json"
    state_file.write_text(
        json.dumps(
            {
                "desired": {
                    "neo4j": False,
                    "langflow": False,
                    "qdrant": False,
                    "langfuse": False,
                }
            }
        ),
        encoding="utf-8",
    )
    containers = _default_containers(running=True)
    for name in ("localai-neo4j-1", "langflow", "qdrant"):
        containers[name] = _make_inspect(running=False)
    for name in (
        "langfuse-postgres",
        "langfuse-clickhouse",
        "langfuse-minio",
        "langfuse-web",
        "langfuse-worker",
    ):
        containers[name] = _make_inspect(running=False, health="unhealthy")

    backend = FakeDockerBackend(containers)
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    snapshot = controller.sync(apply_desired=True, updated_by="startup-reconcile")
    assert snapshot["in_sync"] is True
    assert snapshot["desired"]["open-webui"] is True
    assert snapshot["desired"]["n8n"] is True
    assert snapshot["desired"]["supabase-extras"] is True
    assert not any(ev.startswith("stop:") for ev in backend.events)


def test_metrics_http_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/control/metrics serves read-only metrics with optional ?refresh=1."""
    backend = FakeDockerBackend(_default_containers(running=True))
    state_file = tmp_path / "services-state.json"
    monkeypatch.setattr(
        manage_services,
        "fetch_ollama_ps",
        lambda url: {
            "reachable": True,
            "vram_bytes": 4_000_000_000,
            "models": [{"name": "gemma4:e2b", "size_vram": 4_000_000_000}],
        },
    )
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    server = manage_services.ThreadingHTTPServer(
        ("127.0.0.1", 0), manage_services.make_api_handler(controller)
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/control/metrics")
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert body["cached"] is False
        assert body["ollama"]["vram_bytes"] == 4_000_000_000
        assert not state_file.exists()

        conn.request("GET", "/api/control/metrics")
        resp2 = conn.getresponse()
        body2 = json.loads(resp2.read().decode("utf-8"))
        assert resp2.status == 200
        assert body2["cached"] is True

        conn.request("GET", "/api/control/metrics?refresh=1")
        resp3 = conn.getresponse()
        body3 = json.loads(resp3.read().decode("utf-8"))
        assert resp3.status == 200
        # Force refresh is coalesced behind MIN_FORCE_REFRESH_INTERVAL_SECONDS.
        assert body3["cached"] is True
        conn.close()
    finally:
        server.shutdown()
        server.server_close()


def test_api_auth_csrf_and_host_guards(tmp_path: Path) -> None:
    """API handler must enforce X-Control-Token, Host allowlist, and X-MyHub-Control on POST."""
    backend = FakeDockerBackend(_default_containers(running=True))
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    handler = manage_services.make_api_handler(
        controller,
        auth_token="secret-token-value",
        allowed_hosts={"localhost", "127.0.0.1"},
        require_csrf_header=True,
    )
    server = manage_services.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        # Missing token -> 401
        conn.request("GET", "/api/control/status")
        assert conn.getresponse().status == 401
        conn.close()

        # Wrong Host -> 403 (DNS rebinding guard)
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "GET",
            "/api/control/status",
            headers={"X-Control-Token": "secret-token-value", "Host": "evil.example:8090"},
        )
        assert conn.getresponse().status == 403
        conn.close()

        # Valid read-only GET -> 200 and does NOT create state file
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "GET",
            "/api/control/status",
            headers={"X-Control-Token": "secret-token-value"},
        )
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 200
        assert not state_file.exists()
        conn.close()

        # POST without CSRF header -> 403
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/api/control/groups/qdrant/stop",
            headers={"X-Control-Token": "secret-token-value"},
        )
        assert conn.getresponse().status == 403
        conn.close()

        # POST with token + CSRF header -> 200
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/api/control/groups/qdrant/stop",
            headers={"X-Control-Token": "secret-token-value", "X-MyHub-Control": "1"},
        )
        resp_ok = conn.getresponse()
        resp_ok.read()
        assert resp_ok.status == 200
        assert state_file.exists()
        conn.close()
    finally:
        server.shutdown()
        server.server_close()


def test_corrupt_state_skips_reconcile_and_strict_bool_parsing(tmp_path: Path) -> None:
    """Corrupt state files must back up and skip reconcile; string 'false' must not become True."""
    state_file = tmp_path / "services-state.json"
    state_file.write_text("{not-valid-json", encoding="utf-8")

    backend = FakeDockerBackend(_default_containers(running=False))
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    assert manage_services.reconcile_on_startup(controller, max_attempts=1) is False
    backups = list(tmp_path.glob("services-state.json.corrupt.*"))
    assert len(backups) == 1
    assert not any(ev.startswith("start:") for ev in backend.events)

    normalized = manage_services._normalize_desired({"neo4j": "false", "qdrant": False})
    assert normalized["neo4j"] is True  # invalid string ignored -> default True
    assert normalized["qdrant"] is False


def test_sync_apply_desired_dry_run_inspects_real_state(tmp_path: Path) -> None:
    """sync --apply-desired --dry-run must report only drifting containers."""
    state_file = tmp_path / "services-state.json"
    state_file.write_text(json.dumps({"desired": {"qdrant": False}}), encoding="utf-8")
    containers = _default_containers(running=True)
    backend = FakeDockerBackend(containers)
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)

    plan = controller.sync(apply_desired=True, updated_by="cli", dry_run=True)
    assert plan["dry_run"] is True
    assert "stop qdrant" in plan["planned_actions"]
    assert "already running localai-neo4j-1" in plan["planned_actions"]
    assert not any(ev.startswith(("start:", "stop:")) for ev in backend.events)


def test_wait_for_stage_healthy_fails_fast_on_unhealthy_and_exit(tmp_path: Path) -> None:
    """_wait_for_stage_healthy must abort immediately on unhealthy or exited containers."""
    containers = _default_containers(running=True)
    containers["langfuse-postgres"] = _make_inspect(running=True, health="unhealthy")
    controller = manage_services.ServiceController(
        backend=FakeDockerBackend(containers),
        state_path=tmp_path / "services-state.json",
        health_timeout_seconds=30,
        health_poll_seconds=0.05,
    )
    with pytest.raises(manage_services.ControlError, match="unhealthy"):
        controller._wait_for_stage_healthy(("langfuse-postgres",))

    containers_exited = _default_containers(running=True)
    containers_exited["langfuse-postgres"] = _make_inspect(running=False, health="starting")
    controller_exited = manage_services.ServiceController(
        backend=FakeDockerBackend(containers_exited),
        state_path=tmp_path / "services-state.json",
        health_timeout_seconds=30,
        health_poll_seconds=0.05,
    )
    with pytest.raises(manage_services.ControlError, match="exited"):
        controller_exited._wait_for_stage_healthy(("langfuse-postgres",))


def test_resolve_default_state_file_respects_data_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_resolve_default_state_file must follow DATA_DIR from env or .env with ./data default."""
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert (
        manage_services._resolve_default_state_file(tmp_path)
        == (tmp_path / "data" / "state" / "services-state.json").resolve()
    )

    (tmp_path / ".env").write_text("DATA_DIR=./custom # note\n", encoding="utf-8")
    assert (
        manage_services._resolve_default_state_file(tmp_path)
        == (tmp_path / "custom" / "state" / "services-state.json").resolve()
    )

    external = (tmp_path / "ext-data").resolve()
    monkeypatch.setenv("DATA_DIR", str(external))
    assert (
        manage_services._resolve_default_state_file(tmp_path)
        == external / "state" / "services-state.json"
    )

    for tilde_value in ("~", "~/myhub", "~\\myhub"):
        monkeypatch.setenv("DATA_DIR", tilde_value)
        with pytest.raises(ValueError, match="tilde"):
            manage_services._resolve_default_state_file(tmp_path)


def test_resolve_project_name_and_build_service_groups(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Verify ``manage_services.resolve_project_name`` precedence, validation, and dynamic group naming.

    Args:
        tmp_path: Temporary directory for isolated ``.env`` files.
        monkeypatch: Pytest environment variable fixture.

    """

    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    assert manage_services.resolve_project_name(tmp_path) == "localai"

    (tmp_path / ".env").write_text("COMPOSE_PROJECT_NAME=myhub # custom\n", encoding="utf-8")
    assert manage_services.resolve_project_name(tmp_path) == "myhub"

    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "alt-stack")
    assert manage_services.resolve_project_name(tmp_path) == "alt-stack"

    groups = manage_services.build_service_groups("myhub")
    assert groups["neo4j"].containers == ("myhub-neo4j-1",)

    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "Invalid!")
    with pytest.raises(ValueError, match="COMPOSE_PROJECT_NAME"):
        manage_services.resolve_project_name(tmp_path)


def test_validate_project_label_uses_configured_project_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Verify ``_validate_project_label`` enforces the active ``PROJECT_NAME``.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    """

    monkeypatch.setattr(manage_services, "PROJECT_NAME", "myhub")
    manage_services._validate_project_label(
        "myhub-neo4j-1",
        _make_inspect(running=True, project="myhub"),
    )
    with pytest.raises(manage_services.ControlError, match="myhub"):
        manage_services._validate_project_label(
            "myhub-neo4j-1",
            _make_inspect(running=True, project="localai"),
        )


def test_comfyui_default_desired_false_and_legacy_state_migration(tmp_path: Path) -> None:
    """ComfyUI must default to desired=False even when absent from legacy state files."""
    defaults = manage_services.default_desired_state()
    assert defaults["comfyui"] is False
    assert defaults["open-webui"] is True
    assert defaults["n8n"] is True

    state_file = tmp_path / "services-state.json"
    state_file.write_text(
        json.dumps(
            {
                "desired": {
                    "neo4j": False,
                    "langflow": False,
                    "qdrant": False,
                    "langfuse": False,
                    "open-webui": True,
                    "n8n": True,
                    "supabase-extras": True,
                }
            }
        ),
        encoding="utf-8",
    )
    containers = _default_containers(running=True, comfyui_running=False)
    for name in (
        "localai-neo4j-1",
        "langflow",
        "qdrant",
        "langfuse-postgres",
        "langfuse-clickhouse",
        "langfuse-minio",
        "langfuse-web",
        "langfuse-worker",
    ):
        containers[name] = _make_inspect(running=False)

    backend = FakeDockerBackend(containers)
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)
    snapshot = controller.sync(apply_desired=True, updated_by="startup-reconcile")
    assert snapshot["desired"]["comfyui"] is False
    assert snapshot["groups"]["comfyui"]["status"] == "stopped"
    assert snapshot["in_sync"] is True
    assert "start:comfyui" not in backend.events


def test_comfyui_profile_none_missing_is_in_sync(tmp_path: Path) -> None:
    """Missing comfyui container (--profile none) is in sync when desired=False, drift when True."""
    containers = _default_containers(running=True, comfyui_running=None)
    backend = FakeDockerBackend(containers)
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(backend=backend, state_path=state_file)

    snapshot = controller.build_snapshot(
        desired=manage_services.default_desired_state(), updated_by="cli"
    )
    assert snapshot["groups"]["comfyui"]["status"] == "missing"
    assert snapshot["groups"]["comfyui"]["in_sync"] is True
    assert snapshot["in_sync"] is True

    metrics = controller.get_metrics()
    assert metrics["groups"]["comfyui"]["status"] == "missing"
    assert metrics["groups"]["comfyui"]["in_sync"] is True
    assert metrics["in_sync"] is True

    desired_on = manage_services.default_desired_state()
    desired_on["comfyui"] = True
    drift_snapshot = controller.build_snapshot(desired=desired_on, updated_by="cli")
    assert drift_snapshot["groups"]["comfyui"]["in_sync"] is False
    assert drift_snapshot["in_sync"] is False


def test_detect_profile_falls_back_to_comfyui_label() -> None:
    """Profile detection prefers Ollama labels and falls back to ComfyUI service labels."""
    assert manage_services._detect_profile_from_containers(
        {"comfyui": {"service": "comfyui-gpu", "status": "running"}}
    ) == ("gpu-nvidia", "comfyui-gpu")
    assert manage_services._detect_profile_from_containers(
        {"comfyui": {"service": "comfyui-cpu", "status": "exited"}}
    ) == ("cpu", "comfyui-cpu")
    assert manage_services._detect_profile_from_containers(
        {
            "ollama": {"service": "ollama-gpu-amd", "status": "exited"},
            "comfyui": {"service": "comfyui-gpu", "status": "running"},
        }
    ) == ("gpu-amd", "ollama-gpu-amd")


def test_fetch_comfyui_stats_mock_server() -> None:
    """fetch_comfyui_stats must aggregate multi-GPU VRAM, detect CPU mode, and tolerate failures."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    response_state: dict[str, Any] = {"status": 200, "body": b"{}"}

    class MockHandler(BaseHTTPRequestHandler):
        """Return configurable /system_stats payloads for testing."""

        def log_message(self, format: str, *args: Any) -> None:
            """Silence test server stderr output."""

        def do_GET(self) -> None:
            """Respond to GET /system_stats using response_state."""
            if self.path != "/system_stats":
                self.send_response(404)
                self.end_headers()
                return
            body = response_state["body"]
            self.send_response(response_state["status"])
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    try:
        # Multi-GPU VRAM aggregation (ignores CPU device).
        response_state["status"] = 200
        response_state["body"] = json.dumps(
            {
                "devices": [
                    {
                        "name": "RTX 5060 Ti",
                        "type": "cuda",
                        "index": 0,
                        "vram_total": 16_000_000_000,
                        "vram_free": 12_000_000_000,
                    },
                    {
                        "name": "RTX 3060",
                        "type": "cuda",
                        "index": 1,
                        "vram_total": 12_000_000_000,
                        "vram_free": 10_000_000_000,
                    },
                    {"name": "cpu", "type": "cpu", "vram_total": 0, "vram_free": 0},
                ]
            }
        ).encode("utf-8")
        multi = manage_services.fetch_comfyui_stats(base_url, timeout_seconds=2.0)
        assert multi["reachable"] is True
        assert multi["stopped"] is False
        assert multi["cpu_only"] is False
        assert multi["vram_total_bytes"] == 28_000_000_000
        assert multi["vram_used_bytes"] == 6_000_000_000
        assert len(multi["devices"]) == 3

        # CPU-only mode.
        response_state["body"] = json.dumps(
            {"devices": [{"name": "cpu", "type": "cpu", "vram_total": 0, "vram_free": 0}]}
        ).encode("utf-8")
        cpu_only = manage_services.fetch_comfyui_stats(base_url, timeout_seconds=2.0)
        assert cpu_only["reachable"] is True
        assert cpu_only["cpu_only"] is True
        assert cpu_only["vram_used_bytes"] is None
        assert cpu_only["vram_total_bytes"] is None

        # Non-200 response.
        response_state["status"] = 500
        response_state["body"] = b"boom"
        err = manage_services.fetch_comfyui_stats(base_url, timeout_seconds=2.0)
        assert err["reachable"] is False
        assert err["stopped"] is False

        # Invalid JSON response.
        response_state["status"] = 200
        response_state["body"] = b"{not-json"
        bad_json = manage_services.fetch_comfyui_stats(base_url, timeout_seconds=2.0)
        assert bad_json["reachable"] is False

        # Invalid URL.
        assert manage_services.fetch_comfyui_stats("ftp://invalid")["reachable"] is False

        # Non-CPU device without vram_total must NOT be flagged cpu_only.
        response_state["status"] = 200
        response_state["body"] = json.dumps(
            {"devices": [{"name": "AMD Radeon", "type": "rocm", "vram_total": 0, "vram_free": 0}]}
        ).encode("utf-8")
        rocm_no_vram = manage_services.fetch_comfyui_stats(base_url, timeout_seconds=2.0)
        assert rocm_no_vram["reachable"] is True
        assert rocm_no_vram["cpu_only"] is False
        assert rocm_no_vram["vram_total_bytes"] is None

        # Booleans, non-finite floats (NaN/Infinity), and vram_free > vram_total must not crash.
        response_state["body"] = (
            b'{"devices": ['
            b'{"name": "Bad", "type": "cuda", "index": true, "vram_total": Infinity, "vram_free": NaN},'
            b'{"name": "Bool", "type": "cuda", "index": false, "vram_total": true, "vram_free": true},'
            b'{"name": "Clamp", "type": "cuda", "index": 2, "vram_total": 1000, "vram_free": 1500}'
            b"]}"
        )
        edge = manage_services.fetch_comfyui_stats(base_url, timeout_seconds=2.0)
        assert edge["reachable"] is True
        assert edge["cpu_only"] is False
        assert edge["devices"][0]["index"] is None
        assert edge["devices"][0]["vram_total"] is None
        assert edge["devices"][1]["index"] is None
        assert edge["devices"][1]["vram_total"] is None
        assert edge["devices"][2]["index"] == 2
        assert edge["devices"][2]["vram_free"] == 1000
        assert edge["devices"][2]["vram_used"] == 0
        assert edge["vram_total_bytes"] == 1000
        assert edge["vram_used_bytes"] == 0
    finally:
        server.shutdown()
        server.server_close()


def test_get_metrics_skips_comfyui_poll_when_stopped_and_formats_table(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_metrics must skip polling ComfyUI when stopped and poll only when running."""
    poll_calls = 0

    def fake_ollama(url: str) -> dict[str, Any]:
        return {"reachable": False, "vram_bytes": None, "models": []}

    def fake_comfyui(url: str) -> dict[str, Any]:
        nonlocal poll_calls
        poll_calls += 1
        return {
            "reachable": True,
            "stopped": False,
            "vram_used_bytes": 2 * 1024**3,
            "vram_total_bytes": 16 * 1024**3,
            "cpu_only": False,
            "devices": [{"name": "RTX 5060 Ti", "type": "cuda"}],
        }

    monkeypatch.setattr(manage_services, "fetch_ollama_ps", fake_ollama)
    monkeypatch.setattr(manage_services, "fetch_comfyui_stats", fake_comfyui)

    stopped_controller = manage_services.ServiceController(
        backend=FakeDockerBackend(_default_containers(running=True, comfyui_running=False)),
        state_path=tmp_path / "stopped.json",
    )
    stopped_metrics = stopped_controller.get_metrics()
    assert poll_calls == 0
    assert stopped_metrics["comfyui"]["stopped"] is True
    assert stopped_metrics["comfyui"]["reachable"] is False
    assert "ComfyUI VRAM: stopped" in manage_services.format_metrics_table(stopped_metrics)

    running_controller = manage_services.ServiceController(
        backend=FakeDockerBackend(_default_containers(running=True, comfyui_running=True)),
        state_path=tmp_path / "running.json",
    )
    running_metrics = running_controller.get_metrics()
    assert poll_calls == 1
    assert running_metrics["comfyui"]["reachable"] is True
    assert "ComfyUI VRAM: 2.0 GiB / 16.0 GiB" in manage_services.format_metrics_table(
        running_metrics
    )


def test_start_services_refresh_passes_apply_desired_in_public_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """refresh_optional_services_state must pass --apply-desired only in public mode."""
    recorded: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> Any:
        recorded.append(cmd)
        return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(start_services.subprocess, "run", fake_run)
    start_services.refresh_optional_services_state(environment="private")
    start_services.refresh_optional_services_state(environment="public")
    assert len(recorded) == 2
    assert "--apply-desired" not in recorded[0]
    assert "--apply-desired" in recorded[1]


def test_start_all_skips_missing_profile_scoped_comfyui_and_sync_guards_corrupt_state(
    tmp_path: Path,
) -> None:
    """Bulk 'start all' skips missing comfyui; explicit start fails; sync refuses corrupt JSON."""
    containers = _default_containers(
        running=False,
        langfuse_starting=True,
        supabase_extras_starting=True,
        comfyui_running=None,
    )
    backend = FakeDockerBackend(containers)
    state_file = tmp_path / "services-state.json"
    controller = manage_services.ServiceController(
        backend=backend, state_path=state_file, health_poll_seconds=0.01
    )

    dry_plan = controller.set_groups_running(["all"], running=True, updated_by="cli", dry_run=True)
    assert "skipped missing comfyui" in dry_plan["planned_actions"]
    assert dry_plan["desired"]["comfyui"] is False
    assert backend.events == []

    snapshot = controller.set_groups_running(["all"], running=True, updated_by="cli")
    assert "skipped missing comfyui" in snapshot["actions"]
    assert snapshot["desired"]["comfyui"] is False
    assert snapshot["desired"]["n8n"] is True
    assert snapshot["in_sync"] is True
    assert state_file.exists()
    assert json.loads(state_file.read_text(encoding="utf-8"))["desired"]["comfyui"] is False

    with pytest.raises(manage_services.ControlError, match="comfyui"):
        controller.set_groups_running(["comfyui"], running=True, updated_by="cli")

    corrupt_state = tmp_path / "corrupt-state.json"
    corrupt_state.write_text("{corrupt", encoding="utf-8")
    corrupt_backend = FakeDockerBackend(_default_containers(running=False, comfyui_running=False))
    corrupt_controller = manage_services.ServiceController(
        backend=corrupt_backend, state_path=corrupt_state
    )
    with pytest.raises(manage_services.ControlError, match="corrupt"):
        corrupt_controller.sync(apply_desired=True, updated_by="start_services")
    assert corrupt_backend.events == []
    assert len(list(tmp_path.glob("corrupt-state.json.corrupt.*"))) == 1


def test_format_metrics_table_rejects_boolean_vram() -> None:
    """format_metrics_table must not treat boolean VRAM values as 0/1 byte integers."""
    payload = {
        "detected_profile": "gpu-nvidia",
        "totals": {"running": 1, "total": 1, "mem_bytes": 0, "cpu_percent": 0.0},
        "ollama": {"reachable": False, "vram_bytes": None},
        "comfyui": {
            "reachable": True,
            "stopped": False,
            "cpu_only": False,
            "vram_used_bytes": True,
            "vram_total_bytes": True,
        },
        "containers": {},
    }
    table = manage_services.format_metrics_table(payload)
    assert "ComfyUI VRAM: online" in table
