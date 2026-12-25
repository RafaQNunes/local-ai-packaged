# Flow 4 — Optional Services Control (`manage_services.py` & `stack-control`)

Archetype strategy: **CLI Tool + Backend API** — trace group resolution, whitelist/project guards, staged Docker lifecycle actions (CLI or `docker-socket-proxy`), and atomic snapshot persistence to `dashboard/state/services-state.json`. Diagram: embedded below.

```mermaid
sequenceDiagram
    participant Op as Operator / Browser
    participant CLI as manage_services.py (host CLI)
    participant Caddy as Caddy (/api/control/* private)
    participant API as stack-control (manage_services.py serve)
    participant Proxy as docker-socket-proxy (control-internal)
    participant Docker as Docker Engine (localai)
    participant State as dashboard/state/services-state.json

    alt Host CLI invocation
        Op->>CLI: python manage_services.py <status|start|stop|sync> [targets]
        CLI->>Docker: docker inspect / start / stop (DockerCliBackend)
        CLI->>State: write_state_atomic(desired, actual, in_sync)
    else Private Dashboard button click
        Op->>Caddy: POST /api/control/groups/<group|all>/<start|stop>
        Caddy->>API: reverse_proxy stack-control:8095
        API->>Proxy: GET /containers/<name>/json (DockerProxyBackend)
        Proxy->>Docker: /var/run/docker.sock:ro
        API->>Proxy: POST /containers/<name>/<start|stop>
        opt group == "langfuse" and action == "start"
            API->>Proxy: poll stage 1 health until healthy (timeout 90s)
            API->>Proxy: start stage 2 (langfuse-web, langfuse-worker)
        end
        API->>State: write_state_atomic(desired, actual, in_sync)
        API-->>Caddy: 200 OK JSON snapshot (no-store)
        Caddy-->>Op: update Optional Services panel & card badges
    end
```

## Trigger

- **Host CLI**: `python manage_services.py status [--json]`, `start <group...|all> [--dry-run] [--json]`, `stop <group...|all> [--dry-run] [--json]`, `sync [--apply-desired] [--updated-by <actor>] [--dry-run] [--json]` (`manage_services.py`).
- **Bootstrap hook**: `start_services.py` invokes `manage_services.py sync --updated-by start_services` (read-only Docker inspect refresh, 30 s timeout) at the end of `main()`.
- **Private Dashboard UI**: `GET /api/control/status` on load in local mode, plus `POST /api/control/groups/<group|all>/<start|stop>` and `POST /api/control/sync[?apply=true]` via `caddy-addon/private-control.caddy` -> `stack-control:8095` (`docker-compose.override.private.yml`).

## Path — [CONFIRMED unless labelled]

1. `manage_services.py` defines four immutable `ServiceGroup` entries in `SERVICE_GROUPS`:
   - `neo4j` -> `("localai-neo4j-1",)` (Compose default name, since `neo4j` omits `container_name`; card: `neo4j`)
   - `langflow` -> `("langflow",)` (card: `langflow`)
   - `qdrant` -> `("qdrant",)` (card: `qdrant`)
   - `langfuse` -> stage 1 `("langfuse-postgres", "langfuse-clickhouse", "langfuse-minio")`, stage 2 `("langfuse-web", "langfuse-worker")`, `wait_for_health=True` (cards: `langfuse`, `minio`).
2. `ALLOWED_CONTAINERS` holds only those 8 container names; `EXCLUDED_SHARED_CONTAINERS` explicitly blocks `redis`, `caddy`, and `db`.
3. `resolve_target_groups()` validates requested targets against `SERVICE_GROUPS` and expands `all` in declaration order.
4. `ServiceController` serializes all mutations with a `threading.Lock`:
   - `_ensure_container_ready_for_action()` inspects each target and calls `_validate_project_label()` requiring `Config.Labels["com.docker.compose.project"] == "localai"`.
   - Start runs stages forward; when `wait_for_health=True` (`langfuse`), `_wait_for_stage_healthy()` polls every `2.0` s up to `90` s until stage 1 containers report `healthy` (or `running` when no healthcheck exists).
   - Stop runs `stop_stages` in reverse order with a `15` s graceful timeout (`langfuse-web` and `langfuse-worker` stop before `langfuse-postgres`, `langfuse-clickhouse`, and `langfuse-minio`).
5. Backend selection:
   - Host CLI uses `DockerCliBackend` (`docker inspect --type=container`, `docker start`, `docker stop`, default timeout `60.0` s).
   - `serve` mode uses `DockerProxyBackend` over `http.client.HTTPConnection` / `HTTPSConnection` against `DOCKER_PROXY_URL` (`http://docker-socket-proxy:2375`, timeout `30.0` s). Only `http`/`https` URLs are accepted; HTTP `204` and `304` are treated as success on `start`/`stop`.
6. After mutating (unless `--dry-run`) or refreshing, `build_snapshot()` inspects all 8 containers, computes per-group `status` (`running`, `stopped`, `partial`, `missing`) and `in_sync` (`desired` vs `status`), and `write_state_atomic()` writes `dashboard/state/services-state.json` via a temp file and `Path.replace()`.
7. `stack-control` runs `python:3.12-alpine` with `read_only: true`, `tmpfs: /tmp`, `cap_drop: ALL`, `no-new-privileges:true`, `0.25` CPU / `128M` memory, attached to `default` and internal network `control-internal`.
8. `docker-socket-proxy` (`tecnativa/docker-socket-proxy:latest`) runs with `read_only: true` and `tmpfs: [/run, /tmp]`, mounts `/var/run/docker.sock:ro`, and exposes only `CONTAINERS=1`, `POST=1`, `ALLOW_START=1`, and `ALLOW_STOP=1` (all other flags `0`) solely on `control-internal`.

## Data touched

| Value | Where it is stored | Which flow writes it |
| :--- | :--- | :--- |
| Desired flags (`neo4j`, `langflow`, `qdrant`, `langfuse`) | `dashboard/state/services-state.json` (gitignored) | `manage_services.py` CLI or `stack-control` API |
| Live container status & health per group | `dashboard/state/services-state.json` | `ServiceController.build_snapshot()` |
| Snapshot metadata (`schema_version`, `updated_at`, `updated_by`, `in_sync`) | `dashboard/state/services-state.json` | `write_state_atomic()` |
| Optional group catalog & whitelist | `manage_services.py` (`SERVICE_GROUPS`) | Source code |
| Private Caddy API route | `caddy-addon/private-control.caddy` (mounted over placeholder `caddy-addon/dashboard-api/control.conf` inside `:ro` `/etc/caddy/addons` in private mode only) | Repository |

## Failure modes — [CONFIRMED from code, not observed]

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Unknown group name or excluded container (`redis`, `caddy`, `db`) | Raises `ControlError` | CLI exits `1` with error on stderr; HTTP API returns `400 Bad Request` |
| Container belongs to another Compose project | `_validate_project_label()` raises `ControlError` | Refuses start/stop; CLI exits `1` or API returns `502 Bad Gateway` |
| Target container does not exist yet on `start` | Raises `ControlError` telling operator to run `start_services.py` | CLI exits `1` or API returns `502`; on `stop`, missing containers are skipped |
| Stage 1 healthcheck timeout (> 90 s) for `langfuse` | Raises `ControlError` listing pending containers | `langfuse-web`/`worker` are not started; error reported |
| `docker-socket-proxy` unreachable from `stack-control` | Catches `HTTPException`/`TimeoutError`/`OSError`, raises `ControlError` | API returns `502 Bad Gateway`; Dashboard shows toast error |
| Corrupt or missing `services-state.json` | `load_state_file()` falls back to all `desired: true` | Defaults cleanly on next snapshot write |
| `restart: always` restarts stopped containers after Docker reboot | `docker-compose.override.private.yml` overrides all 5 (`neo4j`, `langfuse-web`, `langfuse-worker`, `clickhouse`, `minio`) to `restart: unless-stopped`, and `stack-control` runs `reconcile_on_startup()` on boot when `RECONCILE_ON_START=true` | Stopped groups stay stopped across Docker/OS restarts and match `services-state.json` |
| Public mode (`--environment public`) | `docker-socket-proxy`, `stack-control`, and `private-control.caddy` are not mounted/deployed | `/api/control/status` is absent; Dashboard hides the Optional Services panel |

## What is NOT in this flow

- **No `docker-compose.yml` or `.env` changes**: No Compose `profiles` or new `.env` variables are used; containers are controlled in-place via `start`/`stop`.
- **No container creation/removal**: `manage_services.py` never runs `docker compose up/down/create`; containers must already exist from `start_services.py`.
- **No authentication inside `stack-control`**: Isolation relies strictly on private-mode-only deployment (`127.0.0.1:8090` via `docker-compose.override.private.yml`).
- **No control over core services**: `supabase`, `n8n`, `open-webui`, `ollama`, `searxng`, `redis`, and `caddy` are outside `SERVICE_GROUPS`.

## Observations — [INFERRED, not verified at runtime]

- **Two-layer restart persistence**: `docker-compose.override.private.yml` sets `restart: unless-stopped` on `neo4j`, `langfuse-web`, `langfuse-worker`, `clickhouse`, and `minio` (keeping `docker-compose.yml` untouched), and `stack-control` runs a retry-tolerant `reconcile_on_startup()` thread (`RECONCILE_ON_START=true`) so Docker restarts always converge to `dashboard/state/services-state.json`.
- **Zero-build container image**: `stack-control` mounts `./manage_services.py` read-only into stock `python:3.12-alpine`, avoiding custom Docker builds at the cost of pulling the image on first private boot.

## Where the trace stops

The trace stops at the Docker Engine boundary (`docker` subprocess on the host, or `docker-socket-proxy` forwarding to `/var/run/docker.sock:ro` inside the container). Internal startup behavior of `neo4j`, `langflow`, `qdrant`, `langfuse-*`, `clickhouse`, and `minio` is outside this repository.
