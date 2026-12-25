# TL;DR — MyHub (`localai`)

MyHub is a unified self-hosted AI development stack orchestrated with Docker Compose under project name `localai` (`docker-compose.yml`, `start_services.py`). It combines **Supabase** (sparse-cloned into `./supabase/docker/docker-compose.yml`), **Ollama** (multi-profile CPU / NVIDIA GPU / AMD ROCm), **n8n**, **Open WebUI**, **Langflow**, **Qdrant**, **Neo4j**, **SearXNG**, **Langfuse v3** (web + worker + dedicated Postgres, ClickHouse, MinIO), a shared **Redis/Valkey** instance, and **Caddy** serving both reverse-proxy routes and a static landing dashboard (`dashboard/`).

## Detected Archetype

**Infrastructure as Code / Docker Compose Stack** combined with **Operational CLI Orchestrator** (`start_services.py`) and **Static Frontend Dashboard** (`dashboard/`). Optional upstream integration artifacts (`n8n_pipe.py`, `n8n-tool-workflows/`, `n8n/backup/workflows/`, `assets/n8n-demo.gif`, `.github/ISSUE_TEMPLATE/`) were moved out of the tracked repo into the git-ignored `archive/` folder.

Evidence:
- `docker-compose.yml:1-2` includes `./supabase/docker/docker-compose.yml` and defines 13 core services, 12 named volumes, and 6 profile-scoped Ollama services.
- `start_services.py:514-581` parses CLI flags (`--profile`, `--environment`, `--update-supabase`, `--upgrade`, `--check`) to validate `.env`, clone/update Supabase, configure SearXNG, and orchestrate Compose startup.
- `dashboard/index.html` and `dashboard/app.js` implement a zero-dependency static SPA served by Caddy at `/srv/dashboard` with `/config.json` auto-detection.
- `archive/n8n_pipe.py:26-148` (git-ignored, optional) implements an Open WebUI `Pipe` class bridging chat messages to n8n webhooks if manually installed in Open WebUI.

## Major Domains

| Domain | Primary Files / Services |
| :--- | :--- |
| Orchestration & Lifecycle | `start_services.py`, `docker-compose.yml`, `docker-compose.override.private.yml`, `docker-compose.override.public.yml`, `docker-compose.override.public.supabase.yml` |
| Reverse Proxy & Portal | `Caddyfile`, `caddy-addon/`, `dashboard/` (`index.html`, `app.js`, `styles.css`) |
| AI & Agent Interfaces | `open-webui`, `n8n`, `langflow`, `ollama-*` (optional archived extras in git-ignored `archive/`: `n8n_pipe.py`, `n8n-tool-workflows/`, `n8n/backup/workflows/`) |
| Data, Vector & Graph Stores | `supabase` (`db`, `kong`, `supavisor`, etc.), `qdrant`, `neo4j` |
| Search & Shared Cache | `searxng`, `searxng/settings-base.yml`, `redis` (`valkey:8-alpine`) |
| Observability & Object Storage | `langfuse-web`, `langfuse-worker`, `postgres` (dedicated), `clickhouse`, `minio` |

## Main Entry Points

- **Stack bootstrap / upgrade / check**: `start_services.py` (`main()` at `start_services.py:514`)
- **HTTP / HTTPS entrypoint**: `caddy` (`Caddyfile`), publishing host ports `80` and `443` (plus `127.0.0.1:${DASHBOARD_PORT:-8090}` in private mode)
- **User landing page**: `dashboard/index.html` + `dashboard/app.js`
- **Open WebUI -> n8n bridge (optional, archived)**: `archive/n8n_pipe.py` (`Pipe.pipe()` at `archive/n8n_pipe.py:76`, git-ignored; not mounted by Compose)

## Primary Data Stores

1. **Supabase Postgres (`db`)**: Stores Supabase schemas, n8n internal DB (`DB_POSTGRESDB_HOST=db` in `docker-compose.yml:22`), chat memory, and RAG tables.
2. **Langfuse Postgres (`postgres`)**: Dedicated `postgres:17` instance (`docker-compose.yml:323-336`) exclusively for Langfuse v3.
3. **ClickHouse (`clickhouse`)**: Langfuse trace/event analytics store (`docker-compose.yml:278-301`).
4. **MinIO (`minio`)**: S3-compatible object storage for Langfuse events, media, and exports (`docker-compose.yml:303-321`).
5. **Qdrant (`qdrant`)**: Vector database (`qdrant_storage` volume).
6. **Neo4j (`neo4j`)**: Graph database (bind-mounted `./neo4j/*`).
7. **Langflow SQLite (`langflow`)**: `sqlite:////app/langflow/langflow.db` inside named volume `langflow` (`docker-compose.yml:68,75`).
8. **Redis / Valkey (`redis`)**: Shared cache/queue for Langfuse and SearXNG (`docker-compose.yml:338-358`, `searxng/settings-base.yml:10-11`).

## Biggest Areas of Complexity

1. **Dual PostgreSQL servers sharing `${POSTGRES_PASSWORD}`** — `db` (Supabase + n8n) vs `postgres` (Langfuse).
2. **Two-phase Compose startup with external sparse-cloned repo** — `start_services.py` clones `supabase/docker` and copies root `.env` into `supabase/docker/.env` before starting Supabase, waiting 10s, then starting the local AI stack.
3. **Private vs Public override semantics** — Caddy handles public hostnames; `docker-compose.override.private.yml` binds `127.0.0.1` ports for local development, while public overrides reset Supabase ports to `null`.
4. **First-run mutation of `docker-compose.yml`** — `start_services.py:362-436` toggles `searxng`'s `cap_drop: - ALL` block based on whether `./searxng/uwsgi.ini` exists.

## If you remember only 5 things

1. **Always start via `start_services.py`** (use `--check` for read-only preflight); raw `docker compose` fails if `./supabase/` hasn't been cloned or if you omit the matching override file.
2. **Two separate Postgres servers exist** (`db` for Supabase/n8n, `postgres` for Langfuse) and **never** put `@`, `%`, `:`, or `/` in `POSTGRES_PASSWORD`.
3. **Container-to-container calls must use internal Docker DNS** (`http://ollama:11434`, `http://n8n:5678`, `http://qdrant:6333`, `db:5432`), never `localhost`.
4. **Open WebUI is on `:8080`, Langfuse is on `:3000`, Supabase Kong is on `:8000`, and the Dashboard is on `:8090`** in private mode.
5. **Redis (`valkey:8-alpine`) is shared by Langfuse and SearXNG** with no auth by default — changing auth requires updating both `REDIS_AUTH` and `searxng/settings-base.yml`.
