# System Architecture

Follows the five-tier **Layer ordering schema** (Backend key files → Backend applications → Developer applications → Frontend applications → Frontend web apps / edge) grouped by deployment boundary.

```mermaid
flowchart TB
  subgraph T1["1. Backend Key Files (Host Repo)"]
    START["start_services.py"]
    MGR["manage_services.py"]
    COMPOSE["docker-compose.yml + overrides"]
    ENV[".env (STACK_PROFILE, DATA_DIR)"]
    CFG["config/ (caddy · bifrost · searxng · langfuse/clickhouse · comfyui)"]
    DATA["data/ (shared · services/n8n/backup · state · runtime)"]
  end

  subgraph T2["2. Backend Applications (localai Network)"]
    subgraph T2_DATA["Core Data, Storage & Inference (WSL2 ext4 Volumes)"]
      SUPA[("Supabase Stack: db + kong + auth/storage")]
      OLLAMA["ollama (cpu / gpu-nvidia / gpu-amd)"]
      COMFY["comfyui (cpu / gpu-nvidia / gpu-amd · optional)"]
      REDIS[("redis (valkey:8-alpine)")]
      QDRANT[("qdrant (optional)")]
      NEO4J[("neo4j (optional · neo4j_data/logs)")]
      LF_PG[("langfuse-postgres")]
      LF_CH[("langfuse-clickhouse")]
      LF_MINIO[("langfuse-minio")]
    end
    subgraph T2_GW["AI Gateway & Private Control Plane"]
      BIFROST["bifrost (:4000) + SQLite bifrost_data"]
      DSP["docker-socket-proxy (private · control-internal)"]
      CTRL["stack-control (:8095 · private)"]
    end
  end

  subgraph T3["3. Developer Applications"]
    N8N["n8n (:5678)"]
    LANGFLOW["langflow (:7860 · optional)"]
    LF_WEB["langfuse-web (:3000 · optional)"]
    LF_WRK["langfuse-worker (:3030 · optional)"]
  end

  subgraph T4["4. Frontend Applications"]
    WEBUI["open-webui (:8080)"]
    SEARXNG["searxng (:8080)"]
  end

  subgraph T5["5. Frontend Web Apps (Edge)"]
    CADDY["caddy (:80/:443, private :8090)"]
    DASH["dashboard/ (pure static) + /srv/runtime/dashboard/config.json"]
  end

  EXT_LLM(["External LLM Providers & Registries"])
  USER(["Browser / API Client"])

  START --> COMPOSE
  START -->|"scaffolds & generates"| DATA
  CFG -->|"templates & static mounts"| START
  COMPOSE --> SUPA
  COMPOSE --> BIFROST
  COMPOSE --> CADDY
  MGR -.->|"CLI docker or HTTP proxy"| DSP
  CTRL -->|"HTTP :2375 (control-internal)"| DSP
  CTRL -.->|"GET /api/ps (3s)"| OLLAMA
  CTRL -.->|"GET /system_stats (3s when running)"| COMFY
  CTRL -->|"rw /state"| DATA
  ENV -.-> COMPOSE
  DATA -.->|"ro runtime/bifrost/config.json"| BIFROST
  DATA -.->|"rw shared + backup"| N8N
  DATA -.->|"rw media/{input,output,workflows} + ro media/models"| COMFY
  DATA -.->|"rw runtime/searxng"| SEARXNG
  CFG -.->|"ro Caddyfile + addons"| CADDY
  CFG -.->|"ro clickhouse XML"| LF_CH
  CFG -.->|"ro entrypoint/pre-start/extra_model_paths"| COMFY

  BIFROST -->|"http://ollama:11434"| OLLAMA
  BIFROST -.->|"cloud providers"| EXT_LLM
  BIFROST -.->|"OTel opt-in (enabled:false)"| LF_WEB

  N8N -->|"db:5432"| SUPA
  N8N -.->|"optional HTTP"| OLLAMA
  N8N -.->|"optional HTTP"| BIFROST
  N8N -.->|"optional HTTP"| QDRANT
  LANGFLOW -.->|"optional HTTP"| OLLAMA
  LANGFLOW -.->|"optional HTTP"| BIFROST
  LANGFLOW -.->|"opt-in tracing"| LF_WEB
  LF_WEB --> LF_PG
  LF_WEB --> LF_CH
  LF_WEB --> LF_MINIO
  LF_WEB --> REDIS
  LF_WRK --> LF_PG
  LF_WRK --> LF_CH
  LF_WRK --> LF_MINIO
  LF_WRK --> REDIS

  WEBUI -->|"OLLAMA_BASE_URL"| OLLAMA
  WEBUI -.->|"COMFYUI_BASE_URL (no depends_on)"| COMFY
  WEBUI -.->|"manual UI connection"| BIFROST
  SEARXNG -->|"DB /0"| REDIS

  CADDY --> DASH
  CADDY -->|"private-control.caddy"| CTRL
  CADDY --> N8N
  CADDY --> WEBUI
  CADDY --> LANGFLOW
  CADDY --> LF_WEB
  CADDY --> SUPA
  CADDY --> NEO4J
  CADDY -.->|"commented by default"| BIFROST
  CADDY -.->|"commented by default"| COMFY
  CADDY -.->|"commented by default"| OLLAMA
  CADDY -.->|"commented by default"| SEARXNG
  USER --> CADDY
```

## Private vs. Public deployment boundaries (CONFIRMED)

| Dimension | `--environment private` (`docker-compose.override.private.yml`) | `--environment public` (`docker-compose.override.public.yml`) |
| :--- | :--- | :--- |
| **Exposed host ports** | Loopback `127.0.0.1` for all services including Caddy (`80`/`443`/`8090`), `api-gw` (`8000`), and `supavisor` (`5432`/`6543`) via `!override` | Caddy `:80` and `:443` only; `analytics`, `kong`, and `supavisor` ports reset via `!reset null` |
| **Control plane** | `docker-socket-proxy` (`control-internal`) + `stack-control` (`RECONCILE_ON_START=true`) + `config/caddy/addons/private-control.caddy` | Not deployed (`config/caddy/addons/dashboard-api/control.conf` remains empty placeholder) |
| **Private relaxations** | `NODES_EXCLUDE=[]` (`n8n`), `LANGFLOW_AUTO_LOGIN=true` | Omitted (`LANGFLOW_AUTO_LOGIN=false` in base Compose) |
| **State isolation** | `${DATA_DIR:-./data}/state:/state:rw` mounted only in `stack-control` | Caddy has zero access to `data/state/` |

## Resource limits & healthchecks (CONFIRMED from `docker-compose.yml` & private override)

| Service | CPU | Memory | Healthcheck |
| :--- | :--- | :--- | :--- |
| `open-webui` | — | `3G` | — |
| `langflow` | `2.0` | `2G` | — |
| `clickhouse` | `1.0` | `1536M` | `wget --spider -q http://127.0.0.1:8123/ping` (`5s` / `10` retries) |
| `langfuse-web` / `worker` | `1.0` ea | `1G` ea | — (depends on healthy `postgres`, `minio`, `redis`, `clickhouse`) |
| `neo4j` | — | `1G` (heap `256M–512M`, pagecache `256M`) | — |
| `bifrost` | `1.0` | `512M` (`memswap_limit: 512M`, `GOMEMLIMIT: 450MiB`) | `http://127.0.0.1:4000/health` (`30s` / `5` retries / `15s` start) |
| `postgres` (Langfuse) | `0.50` | `512M` | `pg_isready -U postgres` (`3s` / `10` retries) |
| `minio` | `0.50` | `256M` | `mc ready local` (`1s` / `5` retries) |
| `redis` | — | `256M` (`--maxmemory 192mb noeviction`) | `redis-cli ping` (`3s` / `10` retries) |
| `searxng` | — | — | Python `http://127.0.0.1:8080/healthz` (`30s` / `3` retries / `15s` start) |
| `stack-control` / `docker-socket-proxy` | `0.25` ea | `128M` / `64M` | — |
| `comfyui` (`comfyui-*`, optional) | — | — (`shm_size: 4g`) | `http://127.0.0.1:8188/system_stats` (`30s` / `5` retries / `60s` start) |

Total Langfuse v4 stack RAM ceiling: `1G + 1G + 1536M + 512M + 256M = 4.25 GiB`.

- **Profile sync**: `STACK_PROFILE` in `.env` is exposed via Caddy `/config.json` (`stack_profile`); `stack-control` detects the active Ollama service label (`ollama-gpu`/`ollama-cpu`/`ollama-gpu-amd`), falling back to ComfyUI labels (`comfyui-gpu`/`comfyui-cpu`/`comfyui-gpu-amd`), and returns `detected_profile` in `GET /api/control/metrics`.
- **Folders & Volumes**: See [`docs/folders-and-volumes.md`](../folders-and-volumes.md) for the complete 3-bucket tree, host bind mounts, Docker named volumes, and future container storage conventions.
