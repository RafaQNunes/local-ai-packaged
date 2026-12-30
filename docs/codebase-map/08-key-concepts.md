# Key Concepts

## Data stores & separation (CONFIRMED)

- **Supabase Postgres (`db:5432`)**: Shared by Supabase services and `n8n` (`public` schema).
- **Langfuse Postgres (`postgres:5432`, host `127.0.0.1:5433`)**: Dedicated `postgres:17` for Langfuse v4 only. Never mix backups/migrations with `db`.
- **SQLite volumes**: `bifrost` stores config and request logs in `bifrost_data` (`/app/data/config.db`, `/app/data/logs.db`); `langflow` stores flows in `langflow` (`/app/langflow/langflow.db`).
- **Shared Redis (`redis:6379`, `valkey:8-alpine`)**: Serves Langfuse queues/cache and SearXNG (DB `/0`, `searxng/settings-base.yml:11`) with empty auth (`REDIS_AUTH`). Excluded from `manage_services.py`.

## Default local models & AI Gateway (CONFIRMED)

- **Default Ollama models** (`docker-compose.yml:60,145-147`, `.env.example:259-260`): `DEFAULT_CHAT_MODEL=gemma4:e2b` and `DEFAULT_EMBEDDING_MODEL=bge-m3`. Pulled automatically by `ollama-pull-llama-*` and configured on `open-webui`.
- **Bifrost AI Gateway** (`maximhq/bifrost:latest`, `http://bifrost:4000/v1`, UI `http://localhost:4000`): Pre-configured with Ollama (`http://ollama:11434`, `models: ["*"]`) and an opt-in Langfuse v4 OTel plugin (`enabled: false`). Cloud providers, virtual keys, and dashboard auth are managed in Bifrost UI and persisted in `bifrost_data/config.db`.

## Immutable secrets & password constraints (CONFIRMED)

- **Do not rotate after first boot**: `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `ENCRYPTION_KEY` (64 hex chars, validated by `start_services.py:88-94`), `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `JWT_SECRET`/`ANON_KEY`/`SERVICE_ROLE_KEY`, `VAULT_ENC_KEY`/`SECRET_KEY_BASE`, `BIFROST_ENCRYPTION_KEY` (if set).
- **URI-safe `POSTGRES_PASSWORD`**: Must NOT contain `@`, `%`, `:`, or `/` (`start_services.py:96-103`), as it is interpolated raw into `DATABASE_URL`.

## Langfuse v4 low-RAM tuning (CONFIRMED)

- Total Langfuse ceiling is **`4.25G`**: `langfuse-web` (`1G`), `langfuse-worker` (`1G`), `clickhouse` (`1536M`), `postgres` (`512M`), `minio` (`256M`).
- `langfuse/clickhouse/config.d/low-memory.xml` caps RAM ratio at `0.75`, caches at `128 MiB`/`64 MiB`, and sets `background_pool_size=4` × `background_merges_mutations_concurrency_ratio=8` (`32 >= 25` required by ClickHouse 26.8 `PROJECTION` sanity check).
- `disable-logs.xml` disables 15 ClickHouse system log tables; `low-memory-profile.xml` caps `max_threads=2` and spills sorts/group-bys at `256 MiB`.
- `langfuse-worker` enables `LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED=true` with a `2 MiB` (`2097152`) MinIO offload threshold (`docker-compose.yml:300-301`).

## Private-only control plane & security (CONFIRMED)

- `docker-socket-proxy` (allows only `CONTAINERS=1`, `POST=1`, `ALLOW_START=1`, `ALLOW_STOP=1` on `internal: true` network `control-internal`) and `stack-control` exist **only** in `docker-compose.override.private.yml`.
- `caddy-addon/private-control.caddy` is bind-mounted over the inert `caddy-addon/dashboard-api/control.conf` only in private mode.
- `n8n` sets `NODES_EXCLUDE=[]` (`docker-compose.yml:33`) so `LocalFileTrigger` and `ExecuteCommand` work in n8n v2+.
- `manage_services.py` and `stack-control` protect `redis`, `caddy`, `db`, `supabase-db`, `supabase-pooler`, `supabase-envoy`, `supabase-rest`, `supabase-auth`, `bifrost`, `stack-control`, and `docker-socket-proxy`.
- See [folders-and-volumes.md](../folders-and-volumes.md) for the read-only inventory of host bind mounts, Docker named volumes, and Supabase database schemas (including the leftover `litellm` schema).
- `ollama` defaults `CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}` (`docker-compose.yml:48`); never set `CUDA_VISIBLE_DEVICES=""` (hides GPUs).

## Operational commands (CONFIRMED)

```bash
python start_services.py --check                                         # Preflight check (uses .env STACK_PROFILE)
python start_services.py                                                 # Start (private; prompts if STACK_PROFILE empty/mismatch)
python start_services.py --profile gpu-nvidia --environment public       # Public (:80/:443)
python start_services.py --upgrade                                       # Pull & restart
python start_services.py --upgrade --update-supabase                     # + upstream Supabase
python start_services.py --apply-langfuse [--dry-run]                    # Raw Langfuse v4 keys -> Bifrost OTel
python manage_services.py status                                         # Optional group status
python manage_services.py metrics                                        # Live CPU/RAM, detected profile, Ollama VRAM
python manage_services.py stop|start <group|all>                         # neo4j|langflow|qdrant|langfuse|open-webui|n8n|supabase-extras|all
python manage_services.py sync --apply-desired                           # Reconcile to saved JSON
```

## Resolved from previous audit (2026-12-27)

1. `.env.example` dashboard URL (`:8090`), `Bifrost` spelling, and raw empty `BIFROST_LANGFUSE_PUBLIC_KEY=` / `BIFROST_LANGFUSE_SECRET_KEY=` defaults are fixed (no Base64 `BIFROST_LANGFUSE_AUTH` needed on Langfuse v4).
2. `manage_services.py` and `dashboard/index.html` no longer state that `n8n` uses shared `redis`.
3. `LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST` now defaults to `host.docker.internal,ollama,bifrost`.
4. `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` now reset `api-gw` (Envoy) and `supavisor` (no stale `analytics`/`kong`).
5. `docker-compose.override.private.yml` now binds `caddy`, `api-gw`, and `supavisor` strictly to `127.0.0.1` via `!override`.
6. `searxng` runs Granian with `valkey.url`, `GRANIAN_WORKERS`/`GRANIAN_BLOCKING_THREADS`, permanent `cap_drop: [ALL]`, and a healthcheck; obsolete `uwsgi.ini` Compose mutator removed.
7. `n8n` uses `N8N_WEBHOOK_URL` and waits for `db` healthy; `open-webui` waits for `bifrost` healthy; `ollama` leaves `CUDA_VISIBLE_DEVICES` unset by default.

## Follow one real request

Stopping Langfuse from the local Dashboard:

```text
User clicks "Stop" on Langfuse card in dashboard/index.html
→ toggleBtn click handler in dashboard/app.js:856-862
→ runControlAction() POST /api/control/groups/langfuse/stop (120s timeout)
→ Caddy (Caddyfile:13 → caddy-addon/private-control.caddy:1-3)
→ reverse_proxy stack-control:8095
→ ControlRequestHandler.do_POST() in manage_services.py:727-764
→ ServiceController.set_groups_running(["langfuse"], running=False)
→ DockerProxyBackend.stop_container() via http://docker-socket-proxy:2375
   Stage 1 (reverse): POST /containers/langfuse-web/stop?t=15, langfuse-worker
   Stage 2 (reverse): POST /containers/langfuse-postgres/stop?t=15, clickhouse, minio
→ write_state_atomic() → dashboard/state/services-state.json
→ HTTP 200 JSON snapshot → dashboard/app.js updates cards & shows toast
```
