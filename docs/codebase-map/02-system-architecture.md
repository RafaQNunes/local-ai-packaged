# System Architecture

MyHub runs as a single Docker Compose project (`localai`) combining the root `docker-compose.yml` with the included `./supabase/docker/docker-compose.yml`. All containers share the default Compose network and resolve each other by service name.

```mermaid
flowchart TB
    User["User / Browser"] --> Caddy["caddy (Caddy 2)\n:80, :443, :8090"]

    subgraph Portal["Static Portal"]
        Dashboard["dashboard/\n(/srv/dashboard + /config.json)"]
    end

    Caddy --> Dashboard
    Caddy -->|":8001 / N8N_HOSTNAME"| N8N["n8n (:5678)"]
    Caddy -->|":8002 / WEBUI_HOSTNAME"| OpenWebUI["open-webui (:8080)"]
    Caddy -->|":8003 / LANGFLOW_HOSTNAME"| Langflow["langflow (:7860)"]
    Caddy -->|":8005 / SUPABASE_HOSTNAME"| Kong["kong / Supabase (:8000)"]
    Caddy -->|":8007 / LANGFUSE_HOSTNAME"| LangfuseWeb["langfuse-web (:3000)"]
    Caddy -->|":8008 / NEO4J_HOSTNAME"| Neo4j["neo4j (:7474 / :7687)"]

    subgraph AI["AI & Agent Layer"]
        OpenWebUI -.->|"optional: archive/n8n_pipe.py (HTTP POST)"| N8N
        OpenWebUI -->|"OLLAMA_BASE_URL"| Ollama["ollama (:11434)\ncpu / gpu-nvidia / gpu-amd"]
        N8N --> Ollama
        N8N --> Qdrant["qdrant (:6333)"]
        N8N --> SearXNG["searxng (:8080)"]
        Langflow --> Ollama
        Langflow --> N8N
        OllamaInit["ollama-pull-llama\n(gemma4:e2b, bge-m3)"] -.->|"pulls models"| Ollama
    end

    subgraph Data["Data & Cache Layer"]
        N8N -->|"DB_POSTGRESDB_HOST=db"| SupabaseDB["db (Supabase Postgres\n+ pgvector)"]
        Kong --> SupabaseDB
        SearXNG -->|"redis://redis:6379/0"| Redis["redis (valkey:8-alpine)"]
    end

    subgraph Observability["Langfuse v3 Stack"]
        LangfuseWeb --> LangfusePG["postgres:17\n(dedicated)"]
        LangfuseWeb --> ClickHouse["clickhouse (:8123/:9000)"]
        LangfuseWeb --> MinIO["minio (:9000/:9001)"]
        LangfuseWeb --> Redis
        LangfuseWorker["langfuse-worker (:3030)"] --> LangfusePG
        LangfuseWorker --> ClickHouse
        LangfuseWorker --> MinIO
        LangfuseWorker --> Redis
    end
```

## Architectural Layers

1. **Ingress & Portal (`Caddyfile`, `dashboard/`)**: Caddy terminates TLS for public domains (`LETSENCRYPT_EMAIL`) and falls back to `:8001`–`:8008` internally (plus `:${DASHBOARD_PORT:-8090}` for the dashboard). `OLLAMA_HOSTNAME` and `SEARXNG_HOSTNAME` blocks are commented out in `Caddyfile:40-44,58-115` because neither service has built-in authentication.
2. **AI & Orchestration**: `open-webui` provides the chat UI connected directly to `ollama` (`OLLAMA_BASE_URL=http://ollama:11434`); it can optionally delegate turns to `n8n` if the archived `archive/n8n_pipe.py` function is manually pasted into Open WebUI. `langflow` provides a visual flow builder backed by SQLite in volume `langflow`. `ollama` is selected by Compose profile (`cpu`, `gpu-nvidia`, `gpu-amd`, or omitted with `none`). On startup, `ollama-pull-llama-*` waits for `ollama:11434` and pulls `gemma4:e2b` and `bge-m3` (`docker-compose.yml:50-56`).
3. **Dual-Database Split**:
   - `db` (from included Supabase Compose) backs Supabase and `n8n` (`docker-compose.yml:21-25`).
   - `postgres` (`postgres:17`) backs only `langfuse-web` and `langfuse-worker` (`docker-compose.yml:200,256,323-336`).
4. **Shared Cache**: `redis` (`valkey:8-alpine`) serves both Langfuse and SearXNG without auth by default (`docker-compose.yml:236-242,338-358`, `searxng/settings-base.yml:10-11`).
5. **External Inclusion**: `./supabase/docker/docker-compose.yml` is included at the top of `docker-compose.yml:1-2` and is ignored by `.gitignore` (managed by `start_services.py`).
