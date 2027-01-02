# AGENTS.md

Guidance for coding agents in this repository. Architecture map & runbook:

- [`docs/codebase-map/INDEX.md`](docs/codebase-map/INDEX.md)
- Stores, secrets & commands in [`08-key-concepts.md`](docs/codebase-map/08-key-concepts.md)
- Host folders & Docker volumes inventory in [`docs/folders-and-volumes.md`](docs/folders-and-volumes.md).

## Overview

Docker Compose (`-p localai`, overridable via `COMPOSE_PROJECT_NAME`) self-hosted AI stack:

- **Supabase** (`./supabase/docker/docker-compose.yml`)
- **Ollama**, **Bifrost AI Gateway**
- **n8n**
- **Open WebUI**
- **Langflow**
- **ComfyUI** (multi-profile `gpu-nvidia` / `gpu-amd` / `cpu`, optional & stopped by default)
- **Qdrant**
- **Neo4j**
- **SearXNG**
- **Langfuse v4** (`langfuse-web`, `langfuse-worker`, `postgres:17`, `clickhouse:26.8-alpine`, `minio`)
- **Valkey/Redis** (shared DB `/0` for SearXNG + Langfuse)
- **Caddy** (reverse proxy + static `dashboard/`)

## Directory Layout (3-Bucket Architecture)

- **`config/`** (100% tracked): static service configs & templates — `config/caddy/Caddyfile`, `config/caddy/addons/`, `config/bifrost/config.base.json`, `config/searxng/settings-base.yml`, `config/langfuse/clickhouse/`, `config/comfyui/`.
- **`data/`** (100% gitignored, configurable via `DATA_DIR=./data`): unified host-data root — `shared/{inbox,media,projects,vault}` (n8n + ComfyUI `media/{input,output,workflows,models}` + future OpenCode/T3 Code/Obsidian), `services/n8n/backup/`, `state/services-state.json`, and generated `runtime/{bifrost/config.json,searxng/settings.yml,dashboard/config.json}`.
- **`dashboard/`** (100% tracked): pure static web assets only (`index.html`, `app.js`, `styles.css`). No state or runtime config files live here.
- **Root orchestration & unchanged roots**: `docker-compose*.yml`, `start_services.py`, `manage_services.py`, `docs/`, `tests/`, `supabase/`, `docker-data/`, `archive/`.

## Commands

```bash
python start_services.py --init-env                                      # Create .env with 25 secrets + paired JWTs + data/ tree
python start_services.py --check                                         # Read-only preflight (uses .env STACK_PROFILE & DATA_DIR)
python start_services.py                                                 # Start (reads STACK_PROFILE; prompts if empty/mismatch)
python start_services.py --profile gpu-nvidia --environment public       # Caddy :80/:443 only
python start_services.py --upgrade                                       # Pull images & restart
python start_services.py --upgrade --update-supabase                     # Also pull upstream supabase/docker
python start_services.py --apply-langfuse [--dry-run]                    # Validate raw Langfuse v4 keys, toggle Bifrost OTel, recreate bifrost
python manage_services.py status                                         # Optional groups status + JSON snapshot
python manage_services.py metrics [--json]                               # Read-only live status, CPU/RAM, detected profile, Ollama VRAM
python manage_services.py stop|start <group|all>                         # Toggle neo4j|langflow|qdrant|langfuse|open-webui|n8n|supabase-extras|comfyui|all
python manage_services.py sync --apply-desired [--dry-run]               # Reconcile Docker to data/state/services-state.json
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <profile> down --remove-orphans
```

- Always use `start_services.py` on first boot (clones `./supabase/`). Manual `docker compose` requires `-f docker-compose.override.private.yml` or `-f docker-compose.override.public.yml`.

## Ports & Internal DNS

| Service | Internal DNS | Private Host Port |
| :--- | :--- | :--- |
| `dashboard` (`caddy`) | `http://caddy:8090` | `127.0.0.1:8090` |
| `stack-control` (private only) | `http://stack-control:8095` | internal via `/api/control/*` |
| `bifrost` | `http://bifrost:4000/v1` | `127.0.0.1:4000` |
| `ollama` (`ollama-*`) | `http://ollama:11434` | `127.0.0.1:11434` |
| `open-webui` | `http://open-webui:8080` | `127.0.0.1:8080` |
| `n8n` | `http://n8n:5678` | `127.0.0.1:5678` |
| `langflow` | `http://langflow:7860` | `127.0.0.1:7860` |
| `comfyui` (`comfyui-*`) | `http://comfyui:8188` | `127.0.0.1:8188` |
| `kong` / `api-gw` (Supabase Envoy alias) | `http://kong:8000` | `127.0.0.1:8000` (`8443` only with Kong override) |
| `searxng` | `http://searxng:8080` | `127.0.0.1:8081` |
| `langfuse-web` / `worker` | `http://langfuse-web:3000` / `:3030` | `127.0.0.1:3000` / `:3030` |
| `neo4j` | `neo4j:7474` / `7687` | `127.0.0.1:7474` / `7473` / `7687` |
| `qdrant` | `http://qdrant:6333` | `127.0.0.1:6333` / `6334` |
| `db` (Supabase) / `postgres` (Langfuse) | `db:5432` / `postgres:5432` | `127.0.0.1:6543,5432` / `127.0.0.1:5433` |
| `clickhouse` / `minio` / `redis` | `clickhouse:8123` / `minio:9000` / `redis:6379` | `127.0.0.1:8123,9000,9009` / `:9010,9011` / `:6379` |

## Models & AI Gateway

- **Default Ollama models** (`.env.example`, `docker-compose.yml`): `DEFAULT_CHAT_MODEL=gemma4:e2b`, `DEFAULT_EMBEDDING_MODEL=bge-m3`. Pulled by `ollama-pull-llama-*` and set as defaults on `open-webui` (direct `OLLAMA_BASE_URL`).
- **Bifrost** (`maximhq/bifrost:${BIFROST_VERSION:-v2.9.2}`, `512M` RAM / `GOMEMLIMIT=450MiB`): stores config & logs in SQLite (`bifrost_data:/app/data/config.db`, `logs.db`). Tracked template `config/bifrost/config.base.json` (`otel.enabled: false`) generates gitignored runtime `${DATA_DIR}/runtime/bifrost/config.json` (`:ro`), pre-wiring Ollama (`*`) and opt-in Langfuse v4 OTel (`BIFROST_LANGFUSE_PUBLIC_KEY` + `BIFROST_LANGFUSE_SECRET_KEY` wired to `Bearer` + `langfuse-project-id` via `start_services.py --apply-langfuse`).
- **Pinned image versions**: `N8N_VERSION`, `NEO4J_VERSION`, `QDRANT_VERSION`, `BIFROST_VERSION`, `LANGFLOW_VERSION`, `DOCKER_SOCKET_PROXY_VERSION`, `COMFYUI_NVIDIA_TAG`, `COMFYUI_AMD_TAG`, and `COMFYUI_CPU_TAG` default to pinned versions in `docker-compose*.yml` and can be overridden in `.env`.

## Critical Guardrails

- **Separate Data Stores**: `db` = Supabase (`public`) + n8n (`n8n_schema` via `DB_POSTGRESDB_SCHEMA=n8n_schema`, excluded from `PGRST_DB_SCHEMAS`); `postgres` (`postgres:17`) = Langfuse v4 only; `bifrost_data` = Bifrost SQLite (`config.db`/`logs.db`); `langflow` = SQLite (`langflow.db`); `neo4j_data` / `neo4j_logs` = Neo4j named volumes on WSL2 `ext4`. Never mix Postgres backups/migrations.
- **WSL2 Storage Rule (Active & Future Containers)**: Heavy ML weights, databases, and caches (e.g., `ollama_storage`, `neo4j_data`, `comfyui_models`) belong in Docker named volumes on WSL2 `ext4`. User-edited and cross-container files belong under `${DATA_DIR}/shared/*` (e.g., `media/{input,output,workflows}` shared between ComfyUI and n8n, plus read-only drop-in `media/models/`).
- **Immutable Secrets**: Never rotate `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `ENCRYPTION_KEY` (64 hex chars), `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `JWT_SECRET`/`ANON_KEY`/`SERVICE_ROLE_KEY`, `VAULT_ENC_KEY`/`SECRET_KEY_BASE`, or `BIFROST_ENCRYPTION_KEY` after first boot. Never use `@`, `%`, `:`, or `/` in `POSTGRES_PASSWORD`.
- **Profile & Project Name Source of Truth**: `STACK_PROFILE` in `.env` (left empty in `.env.example`). Passing `--profile` when `.env` is empty saves it automatically; omitting both prompts interactively; passing a conflicting `--profile` asks confirmation and cancels if declined (exit 1). `COMPOSE_PROJECT_NAME` in `.env` is optional and defaults to `localai` (must match `^[a-z0-9][a-z0-9_-]*$`, immutable after first boot). Caddy exposes `stack_profile` and `project_name` in `/config.json` (private mode only); `stack-control` receives `COMPOSE_PROJECT_NAME` and reports `detected_profile` from Ollama's service label in `GET /api/control/metrics`.
- **Shared Redis & Core Exclusions**: `redis` (`valkey:8-alpine`) serves Langfuse and SearXNG (DB `/0`) with empty auth (`REDIS_AUTH`). Update `REDIS_AUTH` and `config/searxng/settings-base.yml` together if enabling `--requirepass`. `manage_services.py` explicitly excludes `redis`, `caddy`, `db`, `supabase-db`, `supabase-pooler`, `supabase-envoy`, `supabase-rest`, `supabase-auth`, `bifrost`, `stack-control`, and `docker-socket-proxy`.
- **Private-Only Control Plane**: `docker-socket-proxy` (pinned `${DOCKER_SOCKET_PROXY_VERSION:-lts}`) and non-root `stack-control` exist strictly in `docker-compose.override.private.yml` on internal network `control-internal`, mounting `config/caddy/addons/private-control.caddy` only in private mode. Keep `bifrost` off `control-internal`. `stack-control` enforces `X-Control-Token` (`STACK_CONTROL_TOKEN`, auto-generated on boot if missing), `Host`/`Origin` allowlist, and `X-MyHub-Control: 1` on `POST`. Both `GET /api/control/metrics` and `GET /api/control/status` are read-only (cached 15s, never write `services-state.json`). Caddy does **not** mount `${DATA_DIR}/state` or serve `/state/*`.
- **Safe Base Defaults**: `NODES_EXCLUDE=[]` (`n8n`) and `LANGFLOW_AUTO_LOGIN=true` live strictly in `docker-compose.override.private.yml`. Base `docker-compose.yml` uses `LANGFLOW_AUTO_LOGIN=false` and `${VAR:?...}` secret guards.
- **Generated Runtime Files (gitignored under `data/`)**: `start_services.py` generates `${DATA_DIR}/runtime/bifrost/config.json` (from `config/bifrost/config.base.json`), `${DATA_DIR}/runtime/dashboard/config.json` (escaped JSON, redacted in public mode, served by Caddy from `/srv/runtime/dashboard`), `${DATA_DIR}/runtime/searxng/settings.yml` (from `config/searxng/settings-base.yml`), and `supabase/docker/.env` (LF line endings, `0600` on POSIX). Never modify `supabase/docker/.env` directly.
- **Docs & Review**: Keep [`docs/folders-and-volumes.md`](docs/folders-and-volumes.md) updated whenever bind mounts, named volumes, or primary database schemas change (reviewed alongside `docs/codebase-map/`).
- **Container DNS & Naming**: Inside containers, use internal DNS names (never `localhost`). Do not rename services (`config/caddy/Caddyfile`, `config/searxng/settings-base.yml`, `start_services.py`, `manage_services.py`, and `dashboard/app.js` depend on them).
- **Ollama GPU**: Never set `CUDA_VISIBLE_DEVICES=""` (hides all GPUs); leave unset or pass indices.
- **Public Exposure**: Set `LANGFLOW_AUTO_LOGIN=false`, `LANGFLOW_SUPERUSER`, `LANGFLOW_SUPERUSER_PASSWORD`, `LANGFLOW_SECRET_KEY`, and `NEXTAUTH_URL=https://...`. Uncomment `{$BIFROST_HOSTNAME}` in `config/caddy/Caddyfile` only after enabling Bifrost dashboard auth.

## Codebase Map

Use `.agents/skills/codebase-map/SKILL.md` for `docs/codebase-map/` at the end of each session:

- **Read first**: Start at `docs/codebase-map/INDEX.md` instead of rescanning the repo; verify critical details against source files.
- **Keep updated**: After architectural or flow changes, run `codebase-map update` (`init` / `update` / `explain <topic>` / `trace <flow>` / `check`). Only edit `docs/codebase-map/` during map runs.

## Other important reviews

- `docs/setup-tutorial.md` (setup, upgrades, and Supabase)
- `docs/folders-and-volumes.md` (host bind mounts, Docker named volumes, Supabase schemas, and future container storage guidance)
