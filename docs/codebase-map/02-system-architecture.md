# System Architecture

MyHub (`localai`) runs as a single Docker Compose project (`-p localai`) merging `docker-compose.yml` with `./supabase/docker/docker-compose.yml` (`docker-compose.yml:1-2`).

```mermaid
flowchart TD
    User["User / Browser"]
    GH(["GitHub: supabase/supabase"])
    ACME(["Let's Encrypt / ZeroSSL"])
    SearchExt(["Upstream Search Engines"])

    subgraph Host["Host / Operator Boundary"]
        CLI["start_services.py"]
        ManageCLI["manage_services.py (CLI)"]
        StateFile[("dashboard/state/services-state.json")]
        EnvFile[(".env / supabase/docker/.env")]
        SharedDir[("./shared -> /data/shared")]
        CLI -.->|"validates & copies"| EnvFile
        CLI -.->|"sparse-clone on first boot"| GH
        CLI -.->|"read-only sync post-boot"| ManageCLI
        ManageCLI <-->|"atomic rw"| StateFile
    end

    subgraph Ingress["Reverse Proxy & Static UI Boundary"]
        Caddy["Caddy (:80, :443, :8090 private)"]
        Dash["dashboard/ (/srv/dashboard)"]
        Addons["caddy-addon/*.conf"]
        PrivCtrl["caddy-addon/private-control.caddy (private only)"]
        StackCtrl["stack-control:8095 (private only)"]
        SockProxy["docker-socket-proxy (control-internal)"]
        Caddy --> Dash
        Addons -.->|"import (empty .gitkeep)"| Caddy
        PrivCtrl -->|"mounted in private override"| Caddy
        Caddy -->|"/api/control/* (private only)"| StackCtrl
        StackCtrl -->|"CONTAINERS/START/STOP"| SockProxy
        StackCtrl <-->|"rw /state"| StateFile
        Caddy -.->|"public TLS"| ACME
    end

    subgraph Net["Docker Network: localai"]
        direction TB

        subgraph AI["AI & Agent Runtimes"]
            WebUI["Open WebUI :8080"]
            LiteLLM["LiteLLM Proxy :4000"]
            LiteLLMInit["litellm-db-init (oneshot)"]
            N8N["n8n :5678 (NODES_EXCLUDE=[])"]
            Langflow["Langflow :7860"]
            LFSQLite[("SQLite langflow.db")]
            Ollama["Ollama :11434 (cpu/gpu/rocm)"]
            OllamaInit["ollama-pull-llama (init)"]
            Langflow --> LFSQLite
            OllamaInit -->|"polls & pulls gemma4:e2b, bge-m3"| Ollama
            LiteLLMInit -->|"creates role litellm_app & schema"| SupaDB
            LiteLLM -->|"wildcard ollama_chat/* & ollama/*"| Ollama
            WebUI -->|"OPENAI_API_BASE_URL (Virtual Key)"| LiteLLM
            WebUI --> Ollama
            N8N --> Ollama
            Langflow --> Ollama
            N8N -.->|"bind mount"| SharedDir
        end

        subgraph Data["Data & Search"]
            Qdrant[("Qdrant :6333/:6334")]
            Neo4j[("Neo4j :7474/:7687")]
            SearXNG["SearXNG :8080"]
            SearXNG --> SearchExt
        end

        subgraph Supa["Supabase Stack (included)"]
            Kong["Kong API Gateway :8000"]
            SupaDB[("Supabase Postgres (db:5432)")]
            Kong --> SupaDB
        end

        subgraph Obs["Observability & Storage (Langfuse v4)"]
            LFWeb["langfuse-web :3000"]
            LFWorker["langfuse-worker :3030"]
            LFPG[("Langfuse Postgres (postgres:5432)")]
            ClickHouse[("ClickHouse 26.8 :8123/:9000")]
            MinIO[("MinIO :9000/:9001")]
            Redis[("Redis / Valkey :6379")]
            LFWeb --> LFPG
            LFWeb --> ClickHouse
            LFWeb --> MinIO
            LFWeb --> Redis
            LFWorker --> LFPG
            LFWorker --> ClickHouse
            LFWorker --> MinIO
            LFWorker --> Redis
        end
    end

    classDef unwired stroke-dasharray: 5 5,stroke:#999,color:#999;

    User -->|"HTTP/HTTPS"| Caddy
    User -.->|"127.0.0.1 ports (private mode)"| AI
    User -.->|"127.0.0.1 ports (private mode)"| Data
    User -.->|"127.0.0.1 ports (private mode)"| Obs

    Caddy --> WebUI
    Caddy --> N8N
    Caddy --> Langflow
    Caddy --> Kong
    Caddy --> Neo4j
    Caddy --> LFWeb
    Caddy -.->|"commented in Caddyfile"| Ollama
    Caddy -.->|"commented in Caddyfile"| LiteLLM
    Caddy -.->|"commented in Caddyfile"| SearXNG
    class Addons unwired;

    N8N --> SupaDB
    LiteLLM -->|"litellm_app (?schema=litellm)"| SupaDB
    LiteLLM -->|"exact cache (db=1)"| Redis
    SearXNG --> Redis
```

## Deployment & Exposure Boundaries

| Boundary | Private Mode (`--environment private`, default) | Public Mode (`--environment public`) |
| :--- | :--- | :--- |
| **Main compose override** | `docker-compose.override.private.yml` binds 13 services (+ 3 Ollama profiles) to `127.0.0.1` and adds `docker-socket-proxy`, `stack-control`, and internal network `control-internal` | `docker-compose.override.public.yml` applies `ports: !reset null` to `analytics`, `kong`, `supavisor` (no control plane) |
| **Supabase override** | None passed by `start_services.py` | `docker-compose.override.public.supabase.yml` (identical 9 lines) passed to `supabase/docker/docker-compose.yml` |
| **Caddy host ports** | `80:80`, `443:443` (from base `docker-compose.yml:152-153`) + `127.0.0.1:${DASHBOARD_PORT:-8090}` | `80:80`, `443:443` only (no `8090` host binding) |
| **Qdrant & MinIO** | Exposed on `127.0.0.1:6333,6334` and `127.0.0.1:9010,9011` | Local-only; never routed in `Caddyfile` (`dashboard/app.js:88-90,137-139`) |
| **Ollama & SearXNG** | Exposed on `127.0.0.1:11434` and `127.0.0.1:8081` | Blocks commented out in `Caddyfile:41-44,58-115` because neither has built-in auth |

## Resource Limits & Startup Dependencies

- **Explicit memory/CPU limits (`docker-compose.yml`)**: `langflow` (`2.0` CPUs, `2G`), `open-webui` (`3G`), `litellm` (`1.0` CPU, `1G`), `neo4j` (`1G`, heap `256M–512M`, pagecache `256M`), `langfuse-worker` (`1.0` CPU, `1G`), `langfuse-web` (`1.0` CPU, `1G`), `clickhouse` (`1.0` CPU, `1536M` with `langfuse/clickhouse/` XML overrides), `postgres` (`0.50` CPU, `512M`), `minio` (`0.50` CPU, `256M`).
- **Healthcheck-gated startup (`depends_on: condition: service_healthy`)**:
  - `litellm-db-init` waits for `db`; `litellm` waits for `litellm-db-init` (`service_completed_successfully`) and `redis` (`service_healthy`, `docker-compose.yml:109-135`).
  - `langfuse-web` and `langfuse-worker` wait for `postgres`, `minio`, `redis`, and `clickhouse`.
  - `searxng` waits for `redis`.
  - `ollama-pull-llama-*` only uses plain `depends_on` (not `service_healthy`) and polls `OLLAMA_HOST=ollama:11434 ollama list` every 2 s (`docker-compose.yml:59,432-445`).
- **Capability hardening (`cap_drop: ALL`)**: Active on `caddy` (`+NET_BIND_SERVICE`, `docker-compose.yml:177-180`) and `redis` (`+SETGID, SETUID, DAC_OVERRIDE`, `docker-compose.yml:362-367`). On `searxng`, `cap_drop: ALL` is **currently commented out** (`docker-compose.yml:393-398`) pending creation of `searxng/uwsgi.ini`.
