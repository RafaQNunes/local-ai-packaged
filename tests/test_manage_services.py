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


def _default_containers(
    *, running: bool = True, langfuse_starting: bool = False
) -> dict[str, dict[str, Any] | None]:
    """Create a complete fake set of managed optional containers."""
    langfuse_health = "starting" if langfuse_starting else ("healthy" if running else "unhealthy")
    return {
        "localai-neo4j-1": _make_inspect(running=running),
        "langflow": _make_inspect(running=running),
        "qdrant": _make_inspect(running=running),
        "langfuse-postgres": _make_inspect(running=running, health=langfuse_health),
        "langfuse-clickhouse": _make_inspect(running=running, health=langfuse_health),
        "langfuse-minio": _make_inspect(running=running, health=langfuse_health),
        "langfuse-web": _make_inspect(running=running),
        "langfuse-worker": _make_inspect(running=running),
    }


def test_redis_and_core_services_are_excluded() -> None:
    """Shared infrastructure containers must never appear in managed groups."""
    for excluded in ("redis", "caddy", "db", "bifrost"):
        assert excluded not in manage_services.ALLOWED_CONTAINERS
        with pytest.raises(manage_services.ControlError):
            manage_services._validate_container_allowed(excluded)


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
    assert result["groups"] == ["neo4j", "langflow", "qdrant", "langfuse"]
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
        assert set(body["groups"].keys()) == {"neo4j", "langflow", "qdrant", "langfuse"}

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
