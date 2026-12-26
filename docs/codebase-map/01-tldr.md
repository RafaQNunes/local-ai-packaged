# TL;DR

## What This Repository Does

MyHub (`localai`) is a Docker Compose-orchestrated, self-hosted AI and low-code development stack (based on `coleam00/local-ai-packaged` and `n8n-io/self-hosted-ai-starter-kit`). It combines a sparse-cloned **Supabase** stack (Postgres + pgvector, Envoy/Kong alias, Auth, Storage, Studio, Supavisor) with **Ollama** (local LLM/embedding inference), **LiteLLM Proxy** (centralized AI gateway & encrypted credential vault in Supabase schema `litellm`), **n8n** (workflow automation), **Open WebUI** (chat UI), **Langflow** (visual RAG/agent builder), **Qdrant** (vector DB), **Neo4j** (knowledge graph), **SearXNG** (metasearch), **Langfuse v4** (observability backed by Postgres, ClickHouse `26.8-alpine`, MinIO, and Redis/Valkey), and **Caddy** (reverse proxy + static `dashboard/` landing page).

## Detected Archetypes

- **Infrastructure as Code / Docker Compose Orchestration** (`CONFIRMED`): `docker-compose.yml` (including `./supabase/docker/docker-compose.yml`), `docker-compose.override.private.yml`, `docker-compose.override.public.yml`, `docker-compose.override.public.supabase.yml`, `Caddyfile`, and `searxng/settings-base.yml`. Tracing strategy: resource/service dependencies and environment blast radius.
- **CLI Bootstrapper & Utility CLIs** (`CONFIRMED`): `start_services.py` (bootstrapper, stdlib-only Python), `manage_services.py` (independent CLI and private HTTP API server for optional service groups, stdlib-only Python), and `manage_litellm.py` (backup, restore, and masked/decrypted key export CLI for schema `litellm`, stdlib-only Python). Tracing strategy: CLI flags / HTTP routes -> validation -> subprocess or `docker-socket-proxy` calls -> atomic state JSON / gitignored dumps.
- **Dashboard Frontend** (`CONFIRMED`): `dashboard/index.html`, `dashboard/app.js`, `dashboard/styles.css` (zero-dependency static assets served by Caddy, with optional private-mode control panel backed by `/api/control/*` and `dashboard/state/services-state.json`). Tracing strategy: DOM load -> `/config.json` and optional `/api/control/status` fetch -> state resolution -> render and on-demand `no-cors` health probes.

## Major Domains

1. **Orchestration & Bootstrap**: `start_services.py`, `docker-compose.yml`, `docker-compose.override.*.yml`, `.env.example` / `.env`.
2. **Optional Services Control Plane**: `manage_services.py` (host CLI + private `stack-control` API), `docker-socket-proxy` (private override only), `dashboard/state/services-state.json` (gitignored), `tests/test_manage_services.py`.
3. **Ingress Proxy & Landing Page**: `Caddyfile`, `caddy-addon/` (`private-control.caddy` mounted only in private mode; `dashboard-api/.gitkeep` placeholder), `dashboard/`.
3. **AI & Agent Runtimes**: `ollama-{cpu,gpu,gpu-amd}`, `ollama-pull-llama-{cpu,gpu,gpu-amd}`, `litellm` (+ `litellm-db-init`), `n8n`, `open-webui`, `langflow`.
4. **Data & Search**: `supabase/` (runtime sparse checkout), `qdrant`, `neo4j`, `searxng/`.
5. **Observability & Storage (Langfuse v4)**: `langfuse-web`, `langfuse-worker`, `postgres` (`postgres:17`), `clickhouse` (`26.8-alpine` + `langfuse/clickhouse/` Low-RAM XML), `minio`, `redis` (`valkey:8-alpine`).
6. **Legacy / Archived Artifacts (unwired)**: `archive/` (legacy n8n RAG workflow JSONs, tool workflow JSONs, `archive/n8n_pipe.py`, `archive/.github/`).

## Main Entry Points

- `start_services.py` — Primary host CLI (`--profile`, `--environment`, `--check`, `--upgrade`, `--update-supabase`).
- `manage_services.py` — Independent host CLI (`status`, `start`, `stop`, `sync`) and private HTTP API (`serve`) for optional groups (`neo4j`, `langflow`, `qdrant`, `langfuse`, or `all`).
- `manage_litellm.py` — Standalone host CLI (`backup`, `restore`, `export-keys`) for LiteLLM's `litellm` schema in `supabase-db`.
- `Caddyfile` — HTTP/HTTPS reverse proxy, dynamic `/config.json` endpoint, `/state/*` (`no-store`), and private-only `/api/control/*` import (`:80`, `:443`, and `${DASHBOARD_PORT:-8090}`).
- `dashboard/index.html` — Dashboard landing page UI (served at `/srv/dashboard` or opened directly via `file://`).

## Primary Data Stores

- **Supabase Postgres (`db`)**: Shared by Supabase services, `n8n` (`public`), and `litellm` (isolated schema `litellm` owned by non-superuser role `litellm_app`; `docker-compose.yml:105-145`).
- **Langfuse Postgres (`postgres`, `postgres:17`)**: Dedicated to Langfuse v4 (`512M` memory limit).
- **ClickHouse (`clickhouse`, `26.8-alpine`)**: Analytical trace store for Langfuse v4 (`1536M` limit + `langfuse/clickhouse/` XML overrides).
- **MinIO (`minio`)**: S3-compatible object storage for Langfuse v4 bucket `langfuse` (`256M` limit; receives `> 2 MiB` worker overflow fields when `LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED=true`).
- **Langflow SQLite**: Embedded SQLite DB at `/app/langflow/langflow.db`.
- **Qdrant (`qdrant`)**: Vector database.
- **Neo4j (`neo4j`)**: Graph database with bind-mounted `./neo4j/{logs,config,data,plugins}`.
- **Redis / Valkey (`redis`, `valkey:8-alpine`)**: Shared cache/queue for Langfuse v4, SearXNG (`db=0`), and LiteLLM exact cache (`db=1`; `litellm/config.yaml`).

## Important External Services

- **GitHub (`https://github.com/supabase/supabase.git`)**: Sparse-cloned (`docker/` only) on first boot by `start_services.py:136-163`.
- **Docker Hub / GHCR**: Container images pulled for all services (`n8nio/n8n:latest`, `ollama/ollama:latest`, `ghcr.io/open-webui/open-webui:main`, `langflowai/langflow:latest`, `langfuse/langfuse{,-worker}:3`, etc.).
- **Let's Encrypt / ZeroSSL**: Automatic ACME TLS via Caddy in `--environment public` when `LETSENCRYPT_EMAIL` is valid (`Caddyfile:1-4`, `start_services.py:128-134`).
- **Upstream Search Engines**: Queried dynamically by `searxng` (configured via `use_default_settings: true`).

## Key Architectural Observations & Complexity

- **Dual Postgres & Compose Include**: `docker-compose.yml:1-2` includes `./supabase/docker/docker-compose.yml`, yet `start_services.py:561-568` still runs a two-stage startup (`start_supabase`, `time.sleep(10)`, `start_local_ai`) while `stop_existing_containers` (`down`) affects both stacks via the include.
- **Self-Modifying Compose File**: `start_services.py:364-442` rewrites `docker-compose.yml` via regex to toggle `cap_drop: - ALL` on `searxng` depending on whether `searxng/uwsgi.ini` exists. Currently `uwsgi.ini` is absent, so `cap_drop` is commented out (`docker-compose.yml:393-394`).
- **Notable Doc-vs-Code Drift**: `README.md:332-334` references `qwen2.5:7b-instruct-q4_K_M` and `nomic-embed-text`, whereas `docker-compose.yml:59` actually pulls `gemma4:e2b` and `bge-m3`. `.env.example:19` says the dashboard defaults to port `80`, whereas `docker-compose.override.private.yml:4` and `README.md:53` use `8090`.
- **Empty Bind-Mounted Folders**: `n8n/backup/` and `shared/` exist as bind mounts (`docker-compose.yml:112-113`) but are currently empty; starter workflows were moved to `archive/`.

## If You Remember Only 5 Things

1. Always boot through `python start_services.py` (with `--profile`), because it validates `.env`, sparse-clones `./supabase/`, copies root `.env` to `supabase/docker/.env`, generates SearXNG's secret key, and runs both stacks under `-p localai`.
2. `db` holds Supabase + `n8n` (`public`) + LiteLLM (isolated schema `litellm`, role `litellm_app`); `postgres` (`postgres:17`) is Langfuse v4 only; `langflow` uses its own SQLite file (`/app/langflow/langflow.db`). Never mix them in backups or migrations.
3. Inside containers (`n8n`, `open-webui`, `langflow`), always use internal Docker DNS names (`http://ollama:11434`, `http://litellm:4000/v1`, `http://kong:8000`, `db:5432`), never `localhost`.
4. Secrets (`ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `JWT_SECRET`, `VAULT_ENC_KEY`, `SECRET_KEY_BASE`, `LITELLM_SALT_KEY`, `LITELLM_MASTER_KEY`, `LITELLM_DB_PASSWORD`) are immutable after first boot; `ENCRYPTION_KEY` must be 64 hex chars and `POSTGRES_PASSWORD`/`LITELLM_DB_PASSWORD` cannot contain `@`, `%`, `:`, or `/`.
5. `dashboard/` is zero-dependency static HTML/JS that fetches `/config.json` from Caddy to choose `Local` vs `Online` URLs, uses `no-cors` probes (2200 ms timeout) where HTTP 4xx/5xx still count as "Reachable", and enables interactive optional-service toggles exclusively in private mode via `manage_services.py serve` + `docker-socket-proxy` (excluding shared `redis`).
