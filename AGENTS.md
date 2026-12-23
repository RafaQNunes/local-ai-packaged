# AGENTS.md

Guidance for any agent harness working in this repository (`CLAUDE.md` delegates here via `@AGENTS.md`).  
For full service specs, volume mounts, workflow details, and runbooks, see [docs/APPLICATION_MAP.md](docs/APPLICATION_MAP.md).

## Project Overview

A unified Docker Compose (`-p localai`) self-hosted AI development stack combining **n8n**, **Supabase** (included from `supabase/docker/docker-compose.yml`), **Ollama**, **Open WebUI**, **Langflow**, **Qdrant**, **Neo4j**, **SearXNG**, **Langfuse v3** (`langfuse-web`, `langfuse-worker`, dedicated `postgres`, `clickhouse`, `minio`), shared **Redis/Valkey**, and **Caddy**.

## Commands

### Start Services (Recommended Entry Point)
```bash
python start_services.py --profile gpu-nvidia --check      # Validate .env, SearXNG, and host tools without starting containers
python start_services.py --profile gpu-nvidia              # NVIDIA multi-GPU, private (127.0.0.1 ports)
python start_services.py --profile gpu-amd                 # AMD GPU (ROCm, Linux only)
python start_services.py --profile cpu                     # CPU-only Ollama
python start_services.py --profile none                    # No Ollama container (e.g., host/Mac Ollama)
python start_services.py --profile gpu-nvidia --environment public  # Caddy :80/:443 only
python start_services.py --profile gpu-nvidia --upgrade             # Pull latest images and restart in one command
python start_services.py --profile gpu-nvidia --upgrade --update-supabase  # Also pull upstream supabase/docker updates
```

### Stop Services
```bash
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <profile> down
```

### Single-Command Upgrades & Manual `docker compose` Usage
- **Recommended upgrade command**: `python start_services.py --profile <profile> --environment private --upgrade` (pulls all local AI + included Supabase images, checks `supabase/docker/.env.example` sync, stops containers, and restarts the stack). Add `--update-supabase` to also pull upstream `supabase/docker` changes.
- `docker-compose.yml` has `include: [./supabase/docker/docker-compose.yml]` — manual `docker compose` commands will fail unless `./supabase/` has already been cloned by `start_services.py`.
- Always pass the matching override file (`-f docker-compose.override.private.yml` or `-f docker-compose.override.public.yml`) when running `docker compose` manually; otherwise private `127.0.0.1` ports will not bind (or public ports will stay open).

## Service & Port Mapping (Authoritative)

> **Correction vs legacy `README.md`:** Open WebUI is on **`127.0.0.1:8080`** (not `:3000`); **`127.0.0.1:3000`** is Langfuse Web; Supabase Studio/API (Kong) is on **`:8000`** (`8443` HTTPS). Caddy's default fallback `:8001`–`:8008` blocks are internal to Caddy only — `caddy` only publishes host ports `80` and `443`.

| Service | Internal Docker DNS & Port | Private Host Port | Public Caddy Var (Internal Target) |
| :--- | :--- | :--- | :--- |
| `dashboard` (static via `caddy`) | `/srv/dashboard` (`http://caddy:8090`) | `127.0.0.1:8090` (`DASHBOARD_PORT`) | `DASHBOARD_HOSTNAME` (default `:${DASHBOARD_PORT:-8090}` -> `/srv/dashboard` + `/config.json`; standard HTTPS `:443` when public) |
| `n8n` | `http://n8n:5678` | `127.0.0.1:5678` | `N8N_HOSTNAME` (`:8001` -> `n8n:5678`) |
| `open-webui` | `http://open-webui:8080` | `127.0.0.1:8080` | `WEBUI_HOSTNAME` (`:8002` -> `open-webui:8080`) |
| `langflow` | `http://langflow:7860` | `127.0.0.1:7860` | `LANGFLOW_HOSTNAME` (`:8003` -> `langflow:7860`) |
| `ollama` (`ollama-*`) | `http://ollama:11434` | `127.0.0.1:11434` | `OLLAMA_HOSTNAME` (`:8004`, commented in `Caddyfile`) |
| `kong` (Supabase) | `http://kong:8000` | `0.0.0.0:8000` (HTTP), `0.0.0.0:8443` (HTTPS) | `SUPABASE_HOSTNAME` (`:8005` -> `kong:8000`) |
| `searxng` | `http://searxng:8080` | `127.0.0.1:8081` | `SEARXNG_HOSTNAME` (`:8006`, commented in `Caddyfile`) |
| `langfuse-web` | `http://langfuse-web:3000` | `127.0.0.1:3000` | `LANGFUSE_HOSTNAME` (`:8007` -> `langfuse-web:3000`) |
| `langfuse-worker` | `http://langfuse-worker:3030` | `127.0.0.1:3030` | — |
| `neo4j` | `neo4j:7474` / `7473` / `7687` | `127.0.0.1:7474`, `7473`, `7687` | `NEO4J_HOSTNAME` (`:8008` -> `neo4j:7474`) |
| `qdrant` | `http://qdrant:6333` (`6334` gRPC) | `127.0.0.1:6333`, `127.0.0.1:6334` | — |
| `postgres` (Langfuse) | `postgres:5432` | `127.0.0.1:5433` | — |
| `db` (Supabase) | `db:5432` (`supavisor` `6543`) | `0.0.0.0:6543` / `0.0.0.0:5432` (pooler) | — |
| `clickhouse` | `clickhouse:8123` / `9000` / `9009` | `127.0.0.1:8123`, `9000`, `9009` | — |
| `minio` | `http://minio:9000` (`9001` UI) | `127.0.0.1:9010` (`9000`), `127.0.0.1:9011` (`9001`) | — |
| `redis` (`valkey`) | `redis:6379` | `127.0.0.1:6379` | — |
| `caddy` | `caddy:80` / `443` / `2019` | `0.0.0.0:80`, `0.0.0.0:443` | Reverse proxy entrypoint |

## Dual-Database & Shared Infrastructure Rules

1. **Two Separate PostgreSQL Servers**:
   - `db` (Supabase Postgres + `pgvector`): Stores Supabase schemas, n8n internal DB, n8n Postgres Chat Memory, and `V2`/`V3` RAG tables.
   - `postgres` (`postgres:17`): Dedicated exclusively to **Langfuse v3** (`langfuse-web` / `langfuse-worker`).
   - Both consume `${POSTGRES_PASSWORD}` from `.env` — never confuse them when running migrations, backups, or queries.
2. **Shared Redis (`valkey:8-alpine`)**:
   - Container `redis` (`redis:6379`) serves **both** Langfuse and SearXNG (`searxng/settings-base.yml`). Changing Redis auth affects both stacks.
3. **Container-to-Container URLs**:
   - Inside n8n, Open WebUI (`n8n_pipe.py`), and Langflow components/MCP tools, use internal service DNS (`http://ollama:11434`, `http://qdrant:6333`, `http://n8n:5678`, `db:5432`, `http://kong:8000`, `http://langfuse-web:3000`), not `localhost`.

## Change & Upgrade Guardrails ("Do Not Break" Rules)

- **Immutable Secrets After First Boot**: Never rotate `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `ENCRYPTION_KEY` (must be 64 hex chars), `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `JWT_SECRET`/`ANON_KEY`/`SERVICE_ROLE_KEY`, or `VAULT_ENC_KEY`/`SECRET_KEY_BASE` without migrating or resetting persistent volumes.
- **Password Character Restriction**: Never put `@`, `%`, `:`, or `/` in `POSTGRES_PASSWORD` — they break `DATABASE_URL` URI parsing across Langfuse, Supavisor, and n8n.
- **Never Rename Core Services or Container Names**: Workflows, `Caddyfile`, `searxng/settings-base.yml`, `start_services.py`, and `docker-compose.yml` depend on exact names (`db`, `postgres`, `ollama`, `qdrant`, `redis`, `minio`, `clickhouse`, `n8n`, `open-webui`, `langflow`, `searxng`, `kong`, `neo4j`).
- **Pre-Upgrade Backups Required**: Before `docker compose pull` or modifying Postgres/Supabase versions, export n8n workflows & decrypted credentials (`/backup` -> `./n8n/backup`) and `pg_dumpall` both `db` and `postgres` (see [docs/APPLICATION_MAP.md](docs/APPLICATION_MAP.md#6-upgrade--change-safety-protocol)).
- **Supabase Sync Check**: Whenever `supabase/` is cloned or pulled, diff `supabase/docker/.env.example` against root `.env` to ensure new required variables (e.g., `POOLER_DB_POOL_SIZE`, `GLOBAL_S3_BUCKET`, `REGION`, `STORAGE_TENANT_ID`, `S3_PROTOCOL_ACCESS_KEY_*`) are present.
- **Unpinned Images**: `n8n`, `open-webui`, `langflow`, `neo4j`, `qdrant`, `minio`, `clickhouse`, and `searxng` track `:latest`/`:main`; check release notes for breaking changes before pulling.

## Operational Guardrails & Resolved Fixes

- **Multi-GPU Ollama (`ollama-gpu`)**: `docker-compose.yml` uses `count: ${OLLAMA_GPU_COUNT:-all}` and `OLLAMA_SCHED_SPREAD=${OLLAMA_SCHED_SPREAD:-1}` with optional `CUDA_VISIBLE_DEVICES` passthrough. **Never** set `CUDA_VISIBLE_DEVICES=""` (empty string hides all GPUs in CUDA); leave it unset/commented to use all GPUs or pass indices (e.g. `1,0`).
- **Dockerized Langflow Storage**: `langflow` mounts the named Docker volume `langflow:/app/langflow` with `LANGFLOW_CONFIG_DIR=/app/langflow`, `LANGFLOW_DATABASE_URL=sqlite:////app/langflow/langflow.db`, and `LANGFLOW_AUTO_LOGIN=${LANGFLOW_AUTO_LOGIN:-true}` (for public deployments, set `LANGFLOW_AUTO_LOGIN=false` along with `LANGFLOW_SUPERUSER`, `LANGFLOW_SUPERUSER_PASSWORD`, and a static `LANGFLOW_SECRET_KEY`).
- **Shared Redis Auth**: `langfuse-web`, `langfuse-worker`, and `searxng` connect to `redis` (`valkey:8-alpine`) without auth (`REDIS_AUTH` defaults to empty). If you ever enable `--requirepass` on Valkey, update `REDIS_AUTH` and `searxng/settings-base.yml` together.
- **SearXNG First-Run `cap_drop`**: `start_services.py` checks `./searxng/uwsgi.ini` and toggles `searxng`'s multiline `cap_drop: - ALL` block only inside the `searxng` service block.
- **Resolved Repo Issues**: `NODES_EXCLUDE=[]` is enabled in `x-n8n`, `langfuse-web` defaults `NEXTAUTH_URL` to `http://localhost:3000`, MinIO external endpoints default to `http://localhost:9010` (with internal `http://minio:9000`), `start_services.py` supports `--check` / `--update-supabase` and `docker-compose` fallback, and `.gitignore` ignores `supabase/`.

## Workflow & Integration Files

- `dashboard/`: Zero-dependency static landing page (`index.html`, `styles.css`, `app.js`) mounted read-only at `/srv/dashboard` inside `caddy`. Auto-detects Local (private) vs Online (public) mode via Caddy's `/config.json` endpoint and also works offline via `file://`.
- `n8n/backup/workflows/`: V1–V3 RAG agents (mounted at `/backup`; `./shared` mounted at `/data/shared`).
- `n8n-tool-workflows/`: 4 standalone n8n webhook workflows (`Create_Google_Doc.json`, `Get_Postgres_Tables.json`, `Post_Message_to_Slack.json`, `Summarize_Slack_Conversation.json`) callable from Langflow (`API Request` / `MCP` / custom Python components) or n8n agents. Note `Get_Postgres_Tables.json` and `Create_Google_Doc.json` share webhook path `d8db9fa3-04fe-43c8-9acf-e1912463477f` (`GET` vs `POST`).
- `n8n_pipe.py`: Open WebUI Pipe function (`n8n_url` must point to `http://n8n:5678/webhook/...`).
