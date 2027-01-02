# Flow 3 — Optional Services Control (`manage_services.py` & `stack-control`)

Archetype strategy: **CLI tool + Private HTTP API** (command/route → whitelist & project guard → staged Docker mutations → atomic JSON state). Diagram embedded below.

```mermaid
sequenceDiagram
  participant Caller as CLI User / Dashboard UI
  participant Caddy as Caddy (config/caddy/addons/private-control.caddy)
  participant API as stack-control (manage_services.py)
  participant Proxy as docker-socket-proxy (:2375)
  participant State as data/state/services-state.json

  alt Host CLI mode
    Caller->>API: python manage_services.py {status|start|stop|sync}
    API->>API: DockerCliBackend (docker inspect/start/stop)
  else Private HTTP API mode
    Caller->>Caddy: GET/POST /api/control/*
    Caddy->>API: reverse_proxy stack-control:8095
    API->>Proxy: GET/POST /containers/<name>/{json|start|stop}
  end
  Note over API: Langfuse start: Stage 1 (pg,ch,minio) → wait healthy (90s) → Stage 2 (web,worker)
  API->>State: write_state_atomic() (.tmp → rename)
  API-->>Caller: JSON snapshot or status table
```

## Trigger

- Host CLI: `python manage_services.py {status|metrics|start|stop|sync|serve}`.
- Private Dashboard UI calling `/api/control/status`, `/api/control/metrics[?refresh=1]`, `/api/control/groups/<target>/{start|stop}`, `/api/control/sync[?apply=true]`.
- Container boot: `stack-control` runs `manage_services.py serve` with `RECONCILE_ON_START=true` (`docker-compose.override.private.yml:131-140`), spawning `reconcile_on_startup()` daemon thread (`manage_services.py:939-947`).
- Post-boot snapshot: `start_services.py` invokes `manage_services.py sync --updated-by start_services` (adding `--apply-desired` in `public` mode).

## Path — CONFIRMED unless labelled

1. **Whitelist & group catalog**: manages 8 groups — `neo4j` (`<project>-neo4j-1`), `langflow` (`langflow`), `qdrant` (`qdrant`), `langfuse` (stage 1: `langfuse-postgres`, `langfuse-clickhouse`, `langfuse-minio`; stage 2: `langfuse-web`, `langfuse-worker`, `wait_for_health=True`), `open-webui` (`open-webui`), `n8n` (`n8n`), `supabase-extras` (stage 1: `supabase-imgproxy`, `supabase-meta`, `realtime-dev.supabase-realtime`, `supabase-edge-functions`; stage 2: `supabase-storage`, `supabase-studio`, `wait_for_health=True`), and `comfyui` (`comfyui`, `default_desired=False`, `profile_scoped=True`). `EXCLUDED_SHARED_CONTAINERS` protects `redis`, `caddy`, `db`, `supabase-db`, `supabase-pooler`, `supabase-envoy`, `supabase-rest`, `supabase-auth`, `bifrost`, `stack-control`, and `docker-socket-proxy`. Legacy state files missing new groups use each group's `default_desired` (`True` except `comfyui`, which defaults to `False`).
2. **Backend selection**: `serve` uses `DockerProxyBackend` (HTTP `30.0s` timeout against `http://docker-socket-proxy:2375`); CLI commands use `DockerCliBackend` (`60.0s` subprocess timeout).
3. **Validation guards**: every container operation calls `_validate_container_allowed()` (whitelist + exclusion set) and mutating calls verify `com.docker.compose.project == PROJECT_NAME` via `_validate_project_label()`.
4. **Staged start** (`_start_group_unlocked`): iterates `start_stages`; starts each container, and if `wait_for_health` is true and more stages remain, calls `_wait_for_stage_healthy()` (polls every `2.0s` up to `90s` until `health == "healthy"` or running with no healthcheck).
5. **Reverse staged stop** (`_stop_group_unlocked`): iterates `stop_stages` (stops `langfuse-web`/`worker` before Postgres/ClickHouse/MinIO, and `supabase-studio`/`storage` before stage 1) with `stop_timeout_seconds=15`.
6. **Sync & startup reconcile**: `sync(apply_desired=True)` starts stopped desired-ON and stops running desired-OFF containers (`only_if_needed=True`). `_is_group_in_sync()` accepts `{"stopped", "missing"}` when `want_running is False` and `group.profile_scoped is True` (so `--profile none` stacks without `comfyui` stay in sync). On `serve` boot, `reconcile_on_startup()` retries up to `10` times with `3.0s` delay.
7. **Persistence** (`write_state_atomic`): writes JSON with `schema_version=1`, `desired`, `in_sync`, and per-container state to temp file `.services-state.json.<pid>.<tid>.tmp` and atomically replaces `data/state/services-state.json` (on the host CLI, `DEFAULT_STATE_FILE` is resolved from `DATA_DIR` / `.env` via `_resolve_default_state_file()`; inside `stack-control`, `STATE_FILE=/state/services-state.json` mounts `${DATA_DIR:-./data}/state`). All controller methods serialize via `self._lock` + cross-process file lock.
8. **HTTP API** (`make_api_handler`): serves `GET /api/control/status`, read-only cached `GET /api/control/metrics` (15s TTL, `?refresh=1` bypass, parallel stats + Ollama `/api/ps` VRAM + ComfyUI `/system_stats` VRAM skipped when `comfyui` is not running + `detected_profile` with Ollama→ComfyUI fallback; never writes `services-state.json`), `POST /api/control/sync`, and `POST /api/control/groups/<group|all>/{start|stop}` with `Cache-Control: no-store`.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| Desired & observed state JSON | `data/state/services-state.json` (in container `/state/services-state.json`) | `write_state_atomic()` |
| Live container run/health state | Docker Engine daemon | `start_container()` / `stop_container()` |
| Serialization lock | In-memory `threading.Lock` on `ServiceController` | `ServiceController` |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Unknown group or excluded container (`redis`, `caddy`, `db`, `bifrost`) | Raises `ControlError` (`137,387`); API returns `HTTP 400`, CLI exits `1` | Error JSON / toast or stderr message |
| Container belongs to another Compose project | `_validate_project_label()` raises `ControlError` (`146`) | Refused (`HTTP 502` / CLI exit `1`); no mutation |
| Missing container on `start` | Raises `ControlError` advising `start_services.py` (`572-576`) | Error response; partial stage stops |
| Health wait exceeds `90s` or container vanishes | Raises `ControlError` (`541,554`) | `HTTP 502` / CLI exit `1`; stage 2 not started |
| Corrupt or missing `services-state.json` | `load_state_file_checked()` backs up corrupt JSON and skips startup reconcile; missing files fall back to `default_desired_state()` (`comfyui=False`, others `True`) | Corrupt files keep containers untouched until fixed |
| `reconcile_on_startup` fails all 10 attempts | Logs stderr per attempt, returns `False` (`892-901`); API stays up | Silent in UI until status shows `Drift detected` |

## What is NOT in this flow

- Does **not** create/remove containers or edit `docker-compose.yml`/`.env`.
- Does **not** run in `--environment public` (`docker-socket-proxy` and `stack-control` exist only in `docker-compose.override.private.yml`).

## Observations — INFERRED, not verified at runtime

- Unnamed `neo4j` container name is computed as `<PROJECT_NAME>-neo4j-1` (`build_service_groups`); changing `COMPOSE_PROJECT_NAME` after boot requires matching containers and volumes.

## Where the trace stops

Stops at the Docker Engine HTTP API behind `tecnativa/docker-socket-proxy` (`CONTAINERS=1`, `POST=1`, `ALLOW_START=1`, `ALLOW_STOP=1`, all other flags `0` at `docker-compose.override.private.yml:91-111`).
