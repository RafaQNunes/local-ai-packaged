# Application & Infrastructure Map (`localai`)

> Authoritative reference for every file, service, port, volume, workflow, known bug, and upgrade/change safety protocol in this repository.  
> Keep this file synchronized whenever `docker-compose*.yml`, `start_services.py`, `Caddyfile`, `.env.example`, or workflow integrations change.

---

## 1. Repository File & Directory Inventory

| Path | Purpose & Behavior |
| :--- | :--- |
| `start_services.py` | Main bootstrapper and orchestrator. Sparse-clones `supabase/supabase` (`master`, `docker/` folder only) into `./supabase`, normalizes CRLF -> LF on `supabase/docker/volumes/pooler/pooler.exs` on Windows, copies `.env` -> `supabase/docker/.env`, generates `searxng/settings.yml` from `searxng/settings-base.yml` with a 32-byte random hex secret replacing `ultrasecretkey`, checks `docker-compose.yml` for SearXNG first-run `cap_drop`, runs `docker compose -p localai ... down`, starts Supabase (`supabase/docker/docker-compose.yml`), sleeps `10s`, and starts the local AI stack with `--profile` (`cpu` \| `gpu-nvidia` \| `gpu-amd` \| `none`) and `--environment` (`private` \| `public`). |
| `docker-compose.yml` | Primary Compose stack under implicit/explicit project `localai`. Uses top-level `include: [./supabase/docker/docker-compose.yml]`, defines 12 named volumes, 4 YAML anchors (`x-n8n`, `x-ollama`, `x-init-ollama`, `&langfuse-depends-on` / `&langfuse-worker-env`), core AI/data/proxy services, Langfuse v3 stack, and profiled Ollama + model-pull services. |
| `docker-compose.override.private.yml` | Applied when `--environment private` (default). Publishes service ports strictly on `127.0.0.1` for local development access. |
| `docker-compose.override.public.yml` | Applied to the main stack when `--environment public`. Resets published host ports (`!reset null`) on Supabase `analytics`, `kong`, and `supavisor` so only Caddy (`80`/`443`) accepts external traffic. |
| `docker-compose.override.public.supabase.yml` | Applied to the Supabase pre-start command (`start_supabase("public")`). Identical `!reset null` port closure for `analytics`, `kong`, and `supavisor`. |
| `Caddyfile` | Reverse proxy rules reading `{$N8N_HOSTNAME}`, `{$WEBUI_HOSTNAME}`, `{$FLOWISE_HOSTNAME}`, `{$LANGFUSE_HOSTNAME}`, `{$SUPABASE_HOSTNAME}`, `{$NEO4J_HOSTNAME}`, and `{$LETSENCRYPT_EMAIL}`. Imports `/etc/caddy/addons/*.conf`. Blocks for `{$OLLAMA_HOSTNAME}` and `{$SEARXNG_HOSTNAME}` exist but are commented out by default. |
| `caddy-addon/` | Mounts read-only to `/etc/caddy/addons` inside `caddy`. Drop extra `*.conf` Caddy virtual host blocks here without editing `Caddyfile`. |
| `.env.example` | Template environment file for all stacks (n8n, Supabase Postgres/JWT/Pooler/Storage S3 stubs, Neo4j, Langfuse/ClickHouse/MinIO, Caddy hostnames, Flowise optional auth, Kong, PostgREST, GoTrue, Studio, Logflare). Must be copied to `.env` before starting. |
| `.gitignore` | Ignores `.env`, `volumes/`, `shared/`, `neo4j/`, `shared-backup/`, `.env.test`, `searxng/settings.yml`, `searxng/uwsgi*`. (**Note:** currently omits `supabase/`.) |
| `.gitattributes` | `* text=auto` — auto-detects text files and normalizes to LF in git index. |
| `AGENTS.md` / `CLAUDE.md` | Agent instructions (`CLAUDE.md` delegates via `@AGENTS.md`). |
| `README.md` | Upstream user documentation and walkthrough links. (Contains legacy port/model references; defer to `AGENTS.md` and this document for exact container ports.) |
| `n8n_pipe.py` | Open WebUI Python `Pipe` function (`n8n_pipe`, v0.1.0) that forwards chat messages (`chatInput`, `sessionId`) via HTTP POST with Bearer auth to an n8n webhook and extracts `output`. |
| `n8n/backup/workflows/` | 4 starter n8n RAG workflows (`Local_RAG_AI_Agent_n8n_Workflow.json`, `V1_Local_RAG_AI_Agent.json`, `V2_Local_Supabase_RAG_AI_Agent.json`, `V3_Local_Agentic_RAG_AI_Agent.json`). Mounted to `/backup` inside the `n8n` container. |
| `flowise/` | 1 Flowise Agent Chatflow (`Web Search + n8n Agent Chatflow.json`) and 4 Flowise Custom Tool definitions (`create_google_doc-CustomTool.json`, `get_postgres_tables-CustomTool.json`, `send_slack_message_through_n8n-CustomTool.json`, `summarize_slack_conversation-CustomTool.json`). |
| `n8n-tool-workflows/` | 4 companion n8n webhook workflows (`Create_Google_Doc.json`, `Get_Postgres_Tables.json`, `Post_Message_to_Slack.json`, `Summarize_Slack_Conversation.json`) designed to be invoked by the Flowise custom tools. |
| `searxng/settings-base.yml` | Base SearXNG configuration (`use_default_settings: true`, `limiter: false`, `image_proxy: true`, `redis://redis:6379/0`, formats `html` and `json`). Copied to `searxng/settings.yml` on first run. |

---

## 2. Complete Service, Port, Image & Storage Matrix

### A. Main Stack (`docker-compose.yml` + `docker-compose.override.private.yml`)

| Service | Container Name | Image | Internal Port(s) | Private Host Port (`127.0.0.1`) | Caddy Env Var & Target | Persistent Storage / Mounts | Dependencies / Key Config |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `n8n` | `n8n` | `n8nio/n8n:latest` | `5678` | `127.0.0.1:5678` | `N8N_HOSTNAME` (`:8001`) -> `n8n:5678` | `n8n_storage:/home/node/.n8n`, `./n8n/backup:/backup`, `./shared:/data/shared` | Connects to Supabase Postgres `db:5432` (`DB_TYPE=postgresdb`). Uses `N8N_ENCRYPTION_KEY`, `N8N_USER_MANAGEMENT_JWT_SECRET`. |
| `open-webui` | `open-webui` | `ghcr.io/open-webui/open-webui:main` | `8080` | **`127.0.0.1:8080`** *(NOT 3000)* | `WEBUI_HOSTNAME` (`:8002`) -> `open-webui:8080` | `open-webui:/app/backend/data` | `extra_hosts: host.docker.internal:host-gateway`. |
| `flowise` | `flowise` | `flowiseai/flowise` | `3001` | `127.0.0.1:3001` | `FLOWISE_HOSTNAME` (`:8003`) -> `flowise:3001` | `~/.flowise:/root/.flowise` *(named volume `flowise` unused)* | Optional `FLOWISE_USERNAME` / `FLOWISE_PASSWORD`. `extra_hosts: host.docker.internal:host-gateway`. |
| `ollama-cpu` / `ollama-gpu` / `ollama-gpu-amd` | `ollama` | `ollama/ollama:latest` (`:rocm` for AMD) | `11434` | `127.0.0.1:11434` | `OLLAMA_HOSTNAME` (`:8004`, commented out) -> `ollama:11434` | `ollama_storage:/root/.ollama` | Profiled (`cpu`, `gpu-nvidia`, `gpu-amd`). `OLLAMA_CONTEXT_LENGTH=8192`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=2`. |
| `ollama-pull-llama-*` | `ollama-pull-llama` | `ollama/ollama:latest` (`:rocm` for AMD) | — | — | — | `ollama_storage:/root/.ollama` | One-shot init container (`OLLAMA_HOST=ollama:11434`) pulling `qwen2.5:7b-instruct-q4_K_M` and `nomic-embed-text`. |
| `qdrant` | `qdrant` | `qdrant/qdrant` | `6333` (HTTP), `6334` (gRPC) | `127.0.0.1:6333`, `127.0.0.1:6334` | — | `qdrant_storage:/qdrant/storage` | Vector database for RAG workflows. |
| `neo4j` | `neo4j` | `neo4j:latest` | `7474` (HTTP), `7473` (HTTPS), `7687` (Bolt) | `127.0.0.1:7474`, `7473`, `7687` | `NEO4J_HOSTNAME` (`:8008`) -> `neo4j:7474` | `./neo4j/{logs,config,data,plugins}` | `NEO4J_AUTH` (`user/password`). |
| `searxng` | `searxng` | `docker.io/searxng/searxng:latest` | `8080` | `127.0.0.1:8081` | `SEARXNG_HOSTNAME` (`:8006`, commented out) -> `searxng:8080` | `./searxng:/etc/searxng:rw` | Uses `redis://redis:6379/0` (`valkey`). Drops all caps except `CHOWN`, `SETGID`, `SETUID`. |
| `caddy` | `caddy` | `docker.io/library/caddy:2-alpine` | `80`, `443`, `2019` (admin) | `0.0.0.0:80`, `0.0.0.0:443` *(8001–8008 NOT published on host)* | Terminates TLS & routes by hostname | `./Caddyfile:ro`, `./caddy-addon:ro`, `caddy-data`, `caddy-config` | Only host-exposed container in `--environment public`. Drops all caps except `NET_BIND_SERVICE`. |
| `langfuse-web` | *(compose auto)* | `langfuse/langfuse:3` | `3000` | **`127.0.0.1:3000`** | `LANGFUSE_HOSTNAME` (`:8007`) -> `langfuse-web:3000` | — | Depends on healthy `postgres`, `minio`, `redis`, `clickhouse`. Uses `NEXTAUTH_SECRET`, `NEXTAUTH_URL`, `SALT`, `ENCRYPTION_KEY`. |
| `langfuse-worker` | *(compose auto)* | `langfuse/langfuse-worker:3` | `3030` | `127.0.0.1:3030` | — | — | Depends on healthy `postgres`, `minio`, `redis`, `clickhouse`. Shares `&langfuse-worker-env`. |
| `postgres` | *(compose auto)* | `postgres:${POSTGRES_VERSION:-17}` | `5432` | `127.0.0.1:5433` | — | `langfuse_postgres_data:/var/lib/postgresql/data` | **Dedicated to Langfuse only** (separate from Supabase `db`). Uses `POSTGRES_PASSWORD`. |
| `clickhouse` | *(compose auto)* | `clickhouse/clickhouse-server` | `8123` (HTTP), `9000` (Native), `9009` | `127.0.0.1:8123`, `9000`, `9009` | — | `langfuse_clickhouse_data`, `langfuse_clickhouse_logs` | Runs as UID/GID `101:101`. Uses `CLICKHOUSE_USER=clickhouse`, `CLICKHOUSE_PASSWORD`. |
| `minio` | *(compose auto)* | `minio/minio` | `9000` (S3 API), `9001` (Console) | `127.0.0.1:9010` -> `9000`, `127.0.0.1:9011` -> `9001` | — | `langfuse_minio_data:/data` | Creates `/data/langfuse` directory on boot. Uses `MINIO_ROOT_USER=minio`, `MINIO_ROOT_PASSWORD`. |
| `redis` | `redis` | `docker.io/valkey/valkey:8-alpine` | `6379` | `127.0.0.1:6379` | — | `valkey-data:/data` | Valkey 8 (`--save 30 1`). **Shared** by `langfuse-web`, `langfuse-worker`, and `searxng`. |

> **Important Note on Caddy Ports `:8001`–`:8008`:**  
> When `*_HOSTNAME` env vars are unset, `docker-compose.yml` defaults them to `:8001`..`:8008` so `Caddyfile` compiles validly. However, the `caddy` service in `docker-compose.yml` only publishes host ports `80` and `443` — it does **not** publish `8001`–`8008` on the host. In `--environment private`, access services via their `127.0.0.1:<port>` bindings above (or publish `8001-8008` in Caddy if you specifically want Caddy routing locally).

### B. Included Supabase Stack (`./supabase/docker/docker-compose.yml`)

Cloned at runtime via sparse checkout of `https://github.com/supabase/supabase.git` (`master`, `docker/`). All services run inside project `localai` and share the Docker network:

- `kong`: API Gateway & Studio reverse proxy (`8000` HTTP, `8443` HTTPS — reset to null in `public` override).
- `studio`: Supabase Dashboard (`3000` internal, accessed via Kong at `http://localhost:8000` or Caddy `$SUPABASE_HOSTNAME`).
- `db`: Supabase PostgreSQL with `pgvector` (`5432` internal; stores data under `supabase/docker/volumes/db/data`). Also stores n8n metadata, `n8n` Postgres Chat Memory, and `V2`/`V3` RAG tables (`documents`, `documents_pg`, `document_metadata`, `document_rows`).
- `supavisor`: Connection pooler (`5432` session / `6543` transaction — reset to null in `public` override). Requires `POOLER_TENANT_ID`, `POOLER_DB_POOL_SIZE`, `SECRET_KEY_BASE`, `VAULT_ENC_KEY`, and LF line endings in `supabase/docker/volumes/pooler/pooler.exs` on Windows.
- `auth` (GoTrue), `rest` (PostgREST), `realtime`, `imgproxy`, `meta`, `functions` (Edge Functions), `analytics` (Logflare, `4000` — reset to null in `public` override), `vector` (log collector reading `DOCKER_SOCKET_LOCATION`).
- `storage` (`storage-api`): File storage API. Requires `GLOBAL_S3_BUCKET`, `REGION`, `STORAGE_TENANT_ID`, `S3_PROTOCOL_ACCESS_KEY_ID`, and `S3_PROTOCOL_ACCESS_KEY_SECRET` (even when using local stub storage).

---

## 3. Dual-PostgreSQL & Inter-Service Architecture

```mermaid
flowchart LR
    subgraph Host["Host / External"]
        Browser["Browser / API Client"]
        Caddy["caddy (:80 / :443)"]
    end

    subgraph AI["AI & Automation Services"]
        OpenWebUI["open-webui (:8080)"]
        n8n["n8n (:5678)"]
        Flowise["flowise (:3001)"]
        Ollama["ollama (:11434)"]
        Qdrant["qdrant (:6333/:6334)"]
        Neo4j["neo4j (:7474/:7687)"]
        SearXNG["searxng (:8080)"]
    end

    subgraph Supabase["Supabase Stack (./supabase/docker)"]
        Kong["kong (:8000)"]
        SupaDB[("db:5432\n(Supabase + pgvector + n8n)")]
        SupaRest["auth / rest / storage / studio"]
    end

    subgraph Langfuse["Langfuse v3 Stack"]
        LFWeb["langfuse-web (:3000)"]
        LFWorker["langfuse-worker (:3030)"]
        LFPG[("postgres:5432\n(Langfuse only)")]
        ClickHouse[("clickhouse (:8123/:9000)")]
        MinIO[("minio (:9000/:9001)")]
    end

    Redis[("redis / valkey (:6379)")]

    Browser --> Caddy
    Caddy --> n8n & OpenWebUI & Flowise & LFWeb & Kong & Neo4j
    OpenWebUI -- "n8n_pipe.py\nhttp://n8n:5678/webhook/..." --> n8n
    Flowise -- "Custom Tools\nhttp://n8n:5678/webhook/..." --> n8n
    n8n -- "Postgres + Chat Memory + pgvector" --> SupaDB
    n8n -- "Supabase Vector Store" --> Kong
    n8n -- "Vector Store" --> Qdrant
    n8n -- "LLM & Embeddings" --> Ollama
    Flowise -- "host.docker.internal:11434\n(or ollama:11434)" --> Ollama
    SearXNG -- "Cache / Rate Limit" --> Redis
    LFWeb & LFWorker --> LFPG & ClickHouse & MinIO & Redis
    Kong --> SupaRest --> SupaDB
```

### Critical Architectural Rules
1. **Two Separate PostgreSQL Instances**:
   - **`db`** (from `supabase/docker/docker-compose.yml`): Hosts Supabase schemas, `pgvector` embeddings, n8n internal tables, n8n `Postgres Chat Memory`, and V3 tabular RAG tables.
   - **`postgres`** (from root `docker-compose.yml`): Dedicated strictly to **Langfuse v3**.
   - **Shared Password**: Both Postgres services consume `${POSTGRES_PASSWORD}` from `.env`.
2. **Shared Redis (`valkey:8-alpine`)**:
   - Container `redis` (`redis:6379`) is shared by **SearXNG** and **Langfuse** (`langfuse-web` + `langfuse-worker`).
3. **Internal Docker DNS Addresses** (used inside n8n credentials, Flowise tools, and `n8n_pipe.py`):
   - Ollama: `http://ollama:11434`
   - Qdrant: `http://qdrant:6333`
   - n8n: `http://n8n:5678`
   - Supabase Postgres: host `db`, port `5432`, db `postgres`, user `postgres`
   - Supabase API / Kong: `http://kong:8000`
   - SearXNG: `http://searxng:8080`
   - Langfuse: `http://langfuse-web:3000`

---

## 4. Workflows, Custom Tools & Model Requirements

### A. Starter n8n RAG Workflows (`n8n/backup/workflows/`)

| Workflow File | Trigger & Webhook | Vector / Data Store | Models Referenced | Special Requirements & Notes |
| :--- | :--- | :--- | :--- | :--- |
| `Local_RAG_AI_Agent_n8n_Workflow.json` | Google Drive Trigger (`File Created` / `File Updated`) + Chat Trigger + Webhook `invoke_n8n_agent` | Qdrant + Supabase Postgres (`db`) Chat Memory | `llama3.1:latest`, `nomic-embed-text:latest` | Requires Google Drive OAuth2 credentials (`googleDriveOAuth2Api`) and manual `ollama pull llama3.1:latest`. |
| `V1_Local_RAG_AI_Agent.json` | Same as above (`invoke_n8n_agent`) | Qdrant + Supabase Postgres (`db`) Chat Memory | `llama3.1:latest`, `nomic-embed-text:latest` | Versioned copy of V1 agent. |
| `V2_Local_Supabase_RAG_AI_Agent.json` | `LocalFileTrigger` watching `/data/shared` + Chat Trigger + Webhook `invoke_n8n_agent` | Supabase Vector Store (`documents` table) + Supabase Postgres (`db`) Chat Memory | `qwen2.5:7b-instruct-q4_K_M`, `nomic-embed-text:latest` | **Requires `NODES_EXCLUDE=[]`** in `docker-compose.yml` on n8n v2+ for `LocalFileTrigger`. Models match `ollama-pull-llama-*` init container. |
| `V3_Local_Agentic_RAG_AI_Agent.json` | `LocalFileTrigger` watching `/data/shared` + Chat Trigger + Webhook `bf4dd093-bb02-472c-9454-7ab9af97bd1d` | Postgres `PGVector` (`documents_pg`) + SQL tables `document_metadata`, `document_rows` + Chat Memory | `qwen2.5:14b-8k` (via OpenAI-compatible Ollama node `Ollama (Change Base URL)`), `nomic-embed-text:latest` | **Requires `NODES_EXCLUDE=[]`** on n8n v2+. Supports PDF, Excel, CSV, and text extraction. Requires manual `qwen2.5:14b-8k` model or updating node model name to `qwen2.5:7b-instruct-q4_K_M`. |

### B. Flowise Chatflow & n8n Tool Pairings (`flowise/` & `n8n-tool-workflows/`)

| Flowise Asset | Paired n8n Tool Workflow | Auth / Model / Config Details |
| :--- | :--- | :--- |
| `Web Search + n8n Agent Chatflow.json` | Uses the 4 Custom Tools below | Configured with `chatOllama` -> `http://host.docker.internal:11434` (`qwen2.5-coder:32b`), `braveSearchAPI`, `bufferMemory`, `inMemoryCache`. Inside Docker, update `baseUrl` to `http://ollama:11434` unless Ollama is exposed on the host. |
| `get_postgres_tables-CustomTool.json` | `Get_Postgres_Tables.json` | Calls `GET http://n8n:5678/webhook/d8db9fa3-04fe-43c8-9acf-e1912463477f` with `Authorization: Bearer ${$vars.headerauth}`. |
| `create_google_doc-CustomTool.json` | `Create_Google_Doc.json` | **Placeholder URL** (`'Your n8n Webhook URL'`). Note: `Create_Google_Doc.json` uses the **same webhook UUID** `d8db9fa3-04fe-43c8-9acf-e1912463477f` as `Get_Postgres_Tables.json` (`POST` vs `GET`). Requires Google Drive OAuth2 in n8n. |
| `send_slack_message_through_n8n-CustomTool.json` | `Post_Message_to_Slack.json` | **Placeholder URL** (`'Your n8n Webhook URL'`). Target workflow webhook is `POST /webhook/f17f77e5-51dc-4589-8b51-4c8adc23c3c0`. Requires Slack OAuth2 in n8n. |
| `summarize_slack_conversation-CustomTool.json` | `Summarize_Slack_Conversation.json` | **Placeholder URL** (`'Your n8n Webhook URL'`). Target workflow webhook is `GET /webhook/66a5755c-5030-4a6b-9b5e-2e09a21456d6`. Uses **OpenAI `gpt-4o-mini`** (`openAiApi` credential) + Slack OAuth2. |

### C. Open WebUI Integration (`n8n_pipe.py`)
- Install in Open WebUI (`http://localhost:8080`) under **Workspace -> Functions -> Add Function**.
- Set Valve `n8n_url` to `http://n8n:5678/webhook/<webhook-id>` (internal Docker DNS — do **not** use `localhost`, because Open WebUI runs inside its own container) and `n8n_bearer_token` if header auth is enabled on the n8n Webhook node.

---

## 5. Known Configuration Bugs & Technical Debt

Track these existing repo issues before starting or modifying services:

1. **Langfuse `REDIS_AUTH` vs Unauthenticated Valkey (`docker-compose.yml` lines 211, 298–301)**:
   - `langfuse-worker` and `langfuse-web` default to `REDIS_AUTH: ${REDIS_AUTH:-LOCALONLYREDIS}`, while `redis` (`valkey:8-alpine`) runs `valkey-server --save 30 1 --loglevel warning` **with no `--requirepass`** (and `searxng` connects unauthenticated via `redis://redis:6379/0`). Unless `REDIS_AUTH=` (empty) is explicitly set in `.env` or Valkey + SearXNG share a password, Langfuse fails Redis authentication on startup.
2. **Langfuse `NEXTAUTH_URL` & MinIO External Endpoint Mismatches (`docker-compose.yml` lines 195, 203, 225 vs `docker-compose.override.private.yml` lines 31, 41)**:
   - `langfuse-web` sets `NEXTAUTH_URL: http://localhost:3002`, but `docker-compose.override.private.yml` maps `langfuse-web` to `127.0.0.1:3000:3000`.
   - `LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT` and `LANGFUSE_S3_BATCH_EXPORT_EXTERNAL_ENDPOINT` default to `http://localhost:9090`, but `minio` is mapped to `127.0.0.1:9010:9000`.
3. **n8n v2+ `LocalFileTrigger` Disabled by Default (`docker-compose.yml` lines 31–32)**:
   - `NODES_EXCLUDE=[]` is commented out in `x-n8n`. Workflows `V2` and `V3` (which watch `/data/shared`) will fail to activate/run unless `NODES_EXCLUDE=[]` is uncommented.
4. **Flowise Storage Path & Unused Named Volume (`docker-compose.yml` lines 9, 71–72)**:
   - `flowise` defines named volume `flowise:` at top level, but the service bind-mounts `~/.flowise:/root/.flowise` (which on Windows writes to `%USERPROFILE%\.flowise` on `C:\` rather than the Docker volume or repo directory).
5. **`ollama-gpu` Single-GPU Reservation (`docker-compose.yml` line 359)**:
   - `count: 1` limits Docker to 1 NVIDIA GPU even on multi-GPU workstations.
6. **`start_services.py` Reliability Hazards**:
   - Missing `.env` pre-check (raises `FileNotFoundError` in `prepare_supabase_env()`).
   - `clone_supabase_repo()` runs `git pull` on `supabase` (`master`) on every run, which can fail offline, pull breaking unpinned Supabase Compose/env changes, or conflict on Windows after `fix_windows_line_endings()` modifies `supabase/docker/volumes/pooler/pooler.exs`.
   - `check_and_fix_docker_compose_for_searxng()` searches for single-line `"cap_drop: - ALL"`, which never matches the multiline YAML block (`cap_drop:\n      - ALL`) in `docker-compose.yml`.
7. **`.gitignore` Missing `supabase/`**:
   - `./supabase/` is cloned at runtime by `start_services.py` but is not listed in `.gitignore`.

---

## 6. Upgrade & Change Safety Protocol

### A. Immutable Secrets (Do NOT Rotate After First Boot Without Migration)

| Variable(s) | Bound Persistent Store | Consequence of Unmigrated Change |
| :--- | :--- | :--- |
| `POSTGRES_PASSWORD` | Both `db` (`supabase/docker/volumes/db/data`) and `postgres` (`langfuse_postgres_data`) | Postgres ignores env var after initial `initdb`; all services fail password auth. Also **never use `@`, `%`, `:`, or `/`**, which break `DATABASE_URL` URI parsing in Langfuse/Supavisor/n8n. |
| `N8N_ENCRYPTION_KEY` | `n8n_storage` | n8n can no longer decrypt saved credentials inside Postgres. |
| `ENCRYPTION_KEY` | `langfuse_postgres_data` / `clickhouse` | Must be 64 hex chars (`openssl rand -hex 32`); changing it breaks encrypted Langfuse API/provider keys. |
| `LANGFUSE_SALT`, `NEXTAUTH_SECRET` | `langfuse_postgres_data` | Invalidates Langfuse sessions and salted hashes. |
| `JWT_SECRET`, `ANON_KEY`, `SERVICE_ROLE_KEY` | Supabase Auth / PostgREST / Kong | Must be cryptographically signed together; changing `JWT_SECRET` invalidates `ANON_KEY` and `SERVICE_ROLE_KEY`. |
| `VAULT_ENC_KEY`, `SECRET_KEY_BASE` | Supabase `supavisor` & Vault | Breaks Supavisor/Vault decryption on existing DBs. |

### B. Pre-Upgrade Backup Checklist

Before running `docker compose ... pull`, changing image tags, or pulling `supabase/`:

1. **Export n8n workflows & credentials** (if `n8n` is running):
   ```bash
   docker exec n8n n8n export:workflow --all --output=/backup/pre_upgrade_workflows.json
   docker exec n8n n8n export:credentials --all --decrypted --output=/backup/pre_upgrade_credentials.json
   ```
2. **Dump both PostgreSQL databases**:
   ```bash
   docker exec supabase-db pg_dumpall -U postgres > supabase_db_backup.sql
   docker compose -p localai exec -T postgres pg_dumpall -U postgres > langfuse_postgres_backup.sql
   ```
   *(Verify exact Supabase DB container name with `docker compose -p localai ps` before running `docker exec`.)*
3. **Check `supabase/docker/.env.example` diff** if `supabase/` was updated:
   - New Supabase releases periodically require new `.env` keys (e.g., `POOLER_DB_POOL_SIZE`, `GLOBAL_S3_BUCKET`, `REGION`, `STORAGE_TENANT_ID`, `S3_PROTOCOL_ACCESS_KEY_*`). Always merge missing keys into root `.env` before restarting.
4. **Watch unpinned `:latest` / `:main` images**:
   - `n8nio/n8n:latest`, `ghcr.io/open-webui/open-webui:main`, `flowiseai/flowise`, `neo4j:latest`, `qdrant/qdrant`, `minio/minio`, `clickhouse/clickhouse-server`, and `searxng/searxng:latest` have no major-version pins. Inspect release notes before pulling.

### C. Safe Upgrade & Restart Commands

Always include the matching environment override file when running manual `docker compose` commands (remember `./supabase/docker/docker-compose.yml` must exist first because `docker-compose.yml` includes it):

```bash
# 1. Stop stack cleanly (replace <profile> with cpu | gpu-nvidia | gpu-amd | none)
docker compose -p localai -f docker-compose.yml --profile <profile> down

# 2. Pull updated images
docker compose -p localai -f docker-compose.yml --profile <profile> pull

# 3. Start via orchestrator (or manually pass both override files)
python start_services.py --profile <profile> --environment private
```
