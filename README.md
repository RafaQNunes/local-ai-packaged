# Self-Hosted AI Stack

Docker Compose (`-p localai`) stack bundling local LLM inference (**Ollama**), a Go AI gateway (**Bifrost**), chat UI (**Open WebUI**), workflow/agent builders (**n8n**, **Langflow**), data/search stores (**Supabase**, **Qdrant**, **Neo4j**, **SearXNG**, **Valkey/Redis**), observability (**Langfuse v4**), and **Caddy** reverse proxy + static landing dashboard.

Based on [coleam00/local-ai-packaged](https://github.com/coleam00/local-ai-packaged/) and [n8n-io/self-hosted-ai-starter-kit](https://github.com/n8n-io/self-hosted-ai-starter-kit).

- **Step-by-step setup tutorial**: [docs/setup-tutorial.md](docs/setup-tutorial.md)
- **Folders & Docker volumes inventory**: [docs/folders-and-volumes.md](docs/folders-and-volumes.md)
- **Architecture & runbook**: [docs/codebase-map/INDEX.md](docs/codebase-map/INDEX.md)
- **Windows WSL 2 memory example**: [docs/.wslconfig.example](docs/.wslconfig.example)

## Services

| Service | Purpose | Local URL (`private`) | Internal Docker DNS |
| :--- | :--- | :--- | :--- |
| **Dashboard (`caddy`)** | Landing page, mode detection & private controls | `http://localhost:8090` | `http://caddy:8090` |
| **Bifrost AI Gateway** | Go AI gateway, virtual keys, routing, OTel tracing | `http://localhost:4000` | `http://bifrost:4000/v1` |
| **Ollama** | Local LLM & embedding inference | `http://localhost:11434` | `http://ollama:11434` |
| **Open WebUI** | Chat UI for local models and agents | `http://localhost:8080` | `http://open-webui:8080` |
| **n8n** | Workflow automation & AI agents | `http://localhost:5678` | `http://n8n:5678` |
| **Langflow** *(optional)* | Visual low-code RAG & agent builder | `http://localhost:7860` | `http://langflow:7860` |
| **Supabase** | Postgres + pgvector, Auth, Storage, Studio | `http://localhost:8000` | `http://kong:8000` / `db:5432` |
| **Qdrant** *(optional)* | High-performance vector database | `http://localhost:6333/dashboard` | `http://qdrant:6333` |
| **Neo4j** *(optional)* | Knowledge graph engine (GraphRAG / LightRAG) | `http://localhost:7474` | `neo4j:7474` / `7687` |
| **SearXNG** | Privacy-respecting metasearch (Redis DB `/0`) | `http://localhost:8081` | `http://searxng:8080` |
| **Langfuse v4** *(optional)* | LLM tracing, prompt mgmt, ClickHouse + MinIO | `http://localhost:3000` | `http://langfuse-web:3000` |
| **MinIO** *(optional)* | S3 storage console for Langfuse | `http://localhost:9011` | `http://minio:9000` |

## Prerequisites

- **Python 3**
- **Git**
- **Docker / Docker Desktop** (WSL 2 on Windows; keep "Expose daemon on tcp://localhost:2375 without TLS" disabled).

## Installation

1. Copy `.env.example` to `.env` and replace all example secrets (generate 64-hex keys with `python -c "import secrets; print(secrets.token_hex(32))"`):
   - **n8n**: `N8N_ENCRYPTION_KEY`, `N8N_USER_MANAGEMENT_JWT_SECRET`
   - **Supabase**: `POSTGRES_PASSWORD` (no `@`, `%`, `:`, or `/`), `JWT_SECRET`, `ANON_KEY`, `SERVICE_ROLE_KEY`, `DASHBOARD_USERNAME`, `DASHBOARD_PASSWORD`, `POOLER_TENANT_ID`, `PG_META_CRYPTO_KEY`, `REALTIME_DB_ENC_KEY`, plus storage defaults (`GLOBAL_S3_BUCKET`, `REGION`, `STORAGE_TENANT_ID`, `S3_PROTOCOL_ACCESS_KEY_*`)
   - **Neo4j**: `NEO4J_AUTH` (`neo4j/<password>`)
   - **Langfuse v4**: `CLICKHOUSE_PASSWORD`, `MINIO_ROOT_PASSWORD`, `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `ENCRYPTION_KEY` (must be 64 hex chars)
   - **Bifrost** *(optional)*: `BIFROST_ENCRYPTION_KEY`, `BIFROST_SETUP_TOKEN`, plus post-boot `BIFROST_LANGFUSE_PUBLIC_KEY` / `BIFROST_LANGFUSE_SECRET_KEY` (raw Langfuse v4 keys, no Base64 needed)
   - **Default Ollama models** *(optional)*: `DEFAULT_CHAT_MODEL=gemma4:e2b`, `DEFAULT_EMBEDDING_MODEL=bge-m3`
   - **Stack profile (`STACK_PROFILE`)**: Leave empty in `.env.example` — `start_services.py` saves your chosen profile (`gpu-nvidia`, `gpu-amd`, `cpu`, or `none`) automatically on first run (or prompts you to pick one when omitted). Passing a different `--profile` later prompts for confirmation before updating `.env` (declining cancels the run).
2. Validate `.env` and prerequisites without starting containers:
   ```bash
   python start_services.py --check
   ```
3. Start the stack (`--profile` is only needed on first run or when switching hardware profiles):
   ```bash
   python start_services.py --profile gpu-nvidia
   ```
   - **Apple Silicon (Mac)**: use `--profile cpu` or run native Ollama on macOS with `--profile none` and set `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env` (and in n8n Ollama credentials).
   - **Environments**: `--environment private` (default, strict loopback `127.0.0.1` ports including Caddy/Supabase + Dashboard control panel) or `--environment public` (exposes only Caddy `:80/:443`).

## Core Features

### Dashboard (`dashboard/`)

Zero-dependency static UI served by Caddy at `http://localhost:8090` (`DASHBOARD_PORT`, private) or `https://<DASHBOARD_HOSTNAME>` (public), and usable offline via `file://`. Reads `/config.json` to auto-detect Local vs. Online mode and configured `STACK_PROFILE`, includes a light/dark theme toggle, and presents a **unified single-card-per-service** layout combining live status, CPU/RAM usage, Ollama VRAM, detected profile badge (warning on mismatch), auto-refresh selector (`15s / 30s / 60s / Off`, paused when tab hidden), and inline Start/Stop controls in private mode.

### Bifrost AI Gateway (`bifrost/`)

- **UI & API**: `http://localhost:4000` (private) and `http://bifrost:4000/v1` (internal OpenAI-compatible DNS).
- **Persistence**: Local SQLite databases (`config.db`, `logs.db`) stored in Docker volume `bifrost_data` (`512M` RAM limit, `GOMEMLIMIT=450MiB`).
- **Pre-wired Ollama**: `bifrost/config.json` automatically exposes `http://ollama:11434` (`models: ["*"]`). Add cloud provider keys, virtual keys, and dashboard security in the Bifrost UI.
- **Opt-in Langfuse v4 OTel**: Paste raw `BIFROST_LANGFUSE_PUBLIC_KEY` (v4 Project ID or legacy `pk-lf-...`) and `BIFROST_LANGFUSE_SECRET_KEY` (`sk-lf-...`) into `.env`, then run `python start_services.py --apply-langfuse` (enables `otel` in `bifrost/config.json` and recreates only `bifrost`; clear both keys and re-run to disable).
- **Public access**: `{$BIFROST_HOSTNAME}` is commented out in `Caddyfile` by default; uncomment only after enabling Bifrost dashboard auth.

### Default Models & Open WebUI

On startup, `ollama-pull-llama-*` automatically pulls `DEFAULT_CHAT_MODEL` (`gemma4:e2b`) and `DEFAULT_EMBEDDING_MODEL` (`bge-m3`), which are wired as Open WebUI's defaults (`DEFAULT_MODELS` and `EMBEDDING_MODEL` via direct `OLLAMA_BASE_URL`). To route Open WebUI, n8n, or Langflow through Bifrost instead, configure an OpenAI-compatible connection to `http://bifrost:4000/v1` using a Bifrost Virtual Key.

### Optional Services Control & Metrics (`manage_services.py`)

Stop or start seven optional groups (`neo4j`, `langflow`, `qdrant`, `langfuse`, `open-webui`, `n8n`, `supabase-extras`) independently without editing Compose or `.env`. Shared `redis`, `caddy`, `bifrost`, `stack-control`, `docker-socket-proxy`, and core Supabase services (`supabase-db`, `supabase-pooler`, `supabase-envoy`, `supabase-rest`, `supabase-auth`) remain protected:

```bash
python manage_services.py status
python manage_services.py metrics                # Live read-only CPU/RAM, detected profile, Ollama VRAM
python manage_services.py stop langfuse          # Stops web/worker, then postgres/clickhouse/minio
python manage_services.py start langfuse         # Starts stores, waits healthy, then web/worker
python manage_services.py stop supabase-extras   # Stops Studio/Storage/Realtime/Functions; DB/REST/Auth stay up
python manage_services.py stop open-webui n8n
python manage_services.py stop all
python manage_services.py sync --apply-desired   # Reconcile Docker to dashboard/state/services-state.json
```

In `--environment private`, `docker-compose.override.private.yml` adds `docker-socket-proxy` + `stack-control` on an internal network (`control-internal`), exposes inline Start/Stop controls, batch actions, and read-only cached `GET /api/control/metrics` (15s TTL) in the Dashboard, sets `restart: unless-stopped` on optional containers, and reconciles saved state on boot (`RECONCILE_ON_START=true`).

### Langfuse v4 Low-RAM Tuning

Langfuse v4 (`langfuse:4`, `langfuse-worker:4`, `clickhouse:26.8-alpine`, `postgres:17`, `minio`) is capped at **`4.25G` total RAM** via `langfuse/clickhouse/*.xml` overrides (15 system log tables disabled, bounded caches/threads) and MinIO payload offloading for fields `> 2 MiB`. Optional Langflow tracing uses `LANGFLOW_LANGFUSE_PUBLIC_KEY` / `LANGFLOW_LANGFUSE_SECRET_KEY` in `.env`.

## Cloud Deployment (`--environment public`)

1. Point DNS A records for your subdomains to your server IP and allow ports `80` and `443` (note: Docker iptables rules bypass UFW, so `--environment public` resets non-Caddy host ports).
2. In `.env`, uncomment public hostnames (`DASHBOARD_HOSTNAME`, `N8N_HOSTNAME`, `WEBUI_HOSTNAME`, `LANGFLOW_HOSTNAME`, `SUPABASE_HOSTNAME`, `LANGFUSE_HOSTNAME`, `NEO4J_HOSTNAME`), set `LETSENCRYPT_EMAIL`, set `NEXTAUTH_URL=https://langfuse.yourdomain.com`, and lock down Langflow (`LANGFLOW_AUTO_LOGIN=false`, `LANGFLOW_SUPERUSER`, `LANGFLOW_SUPERUSER_PASSWORD`, `LANGFLOW_SECRET_KEY`).
3. Start in public mode:
   ```bash
   python3 start_services.py --profile gpu-nvidia --environment public
   ```

## First-Run App Setup

- **n8n** (`http://localhost:5678`): Create local owner account; configure credentials using internal DNS (`http://ollama:11434`, `http://bifrost:4000/v1`, Postgres host `db:5432`, `http://qdrant:6333`). Local files are mounted at `/data/shared` (`NODES_EXCLUDE=[]` keeps `LocalFileTrigger` and `ExecuteCommand` enabled in n8n v2+). Webhook URL uses `N8N_WEBHOOK_URL`. Optional archived starter workflows (if present locally in gitignored `archive/n8n/backup/workflows/`) can be imported via **Import from File**.
- **Open WebUI** (`http://localhost:8080`): Create local admin account; default chat (`gemma4:e2b`) and embedding (`bge-m3`) models load once `ollama-pull-llama-*` finishes.
- **Bifrost** (`http://localhost:4000`): Verify local Ollama provider, add cloud provider keys, and create virtual keys for client apps.
- **Langfuse** (`http://localhost:3000`): Create a project and copy API keys if enabling tracing for Bifrost or Langflow.

## Upgrading & Stopping

```bash
python start_services.py --profile <profile> --upgrade                   # Pull latest images & restart
python start_services.py --profile <profile> --upgrade --update-supabase # Also pull upstream supabase/docker
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <profile> down
```

## Troubleshooting

- **Supabase unavailable / DB URI errors**: Ensure `POSTGRES_PASSWORD` contains no `@`, `%`, `:`, or `/`.
- **Supabase analytics fails after password change**: Delete `supabase/docker/volumes/db/data` and restart.
- **Missing files in `supabase/`**: Delete `./supabase/` and re-run `start_services.py` to re-clone cleanly.
- **SearXNG restart loop on Linux**: Run `chmod 755 searxng` so it can write `settings.yml`. Modern `searxng` runs Granian (`SEARXNG_GRANIAN_WORKERS` / `SEARXNG_GRANIAN_BLOCKING_THREADS`) with `valkey.url` and `cap_drop: [ALL]`.
- **Windows / Linux GPU**: Enable WSL 2 backend in Docker Desktop (see [docs/.wslconfig.example](docs/.wslconfig.example)) or install NVIDIA Container Toolkit; never set `CUDA_VISIBLE_DEVICES=""`.

## License

Apache License 2.0 — see [LICENSE](LICENSE).
