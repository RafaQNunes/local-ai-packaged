# Dependency Graph

Grouped by the 3-bucket repository structure (`config/`, `dashboard/`, `data/`). Dashed grey nodes exist locally (gitignored) and are not wired into runtime execution.

```mermaid
flowchart LR
  classDef unwired stroke-dasharray: 5 5,stroke:#999,color:#999;

  subgraph ROOT["/ (root)"]
    START["start_services.py"]
    MGR["manage_services.py"]
    DC["docker-compose.yml"]
    DC_PRIV["docker-compose.override.private.yml"]
    DC_PUB["docker-compose.override.public.yml"]
    ENV[".env (.env.example)"]
  end

  subgraph CONFIG["config/ (100% tracked)"]
    CADDY["caddy/Caddyfile"]
    PRIV_CTRL["caddy/addons/private-control.caddy"]
    CTRL_STUB["caddy/addons/dashboard-api/control.conf"]
    BF_BASE["bifrost/config.base.json"]
    SX_BASE["searxng/settings-base.yml"]
    CH_XML["langfuse/clickhouse/*.xml"]
    COMFY_CFG["comfyui/{entrypoint-wrapper.sh,pre-start.sh,extra_model_paths.yaml}"]
  end

  subgraph DASH["dashboard/ (100% tracked static UI)"]
    D_HTML["index.html"]
    D_JS["app.js"]
    D_CSS["styles.css"]
  end

  subgraph DATA["data/ (100% gitignored · DATA_DIR=./data)"]
    BF_CFG["runtime/bifrost/config.json"]
    D_CFG["runtime/dashboard/config.json"]
    SX_GEN["runtime/searxng/settings.yml"]
    D_STATE["state/services-state.json"]
    SHARED["shared/{inbox,media,projects,vault}"]
    N8N_BKP["services/n8n/backup/"]
  end

  subgraph SUPA["supabase/docker/ (gitignored clone)"]
    SUPA_DC["docker-compose.yml"]
    SUPA_ENV[".env (scoped LF, generated)"]
  end

  subgraph TESTS["tests/"]
    T_CFG["test_stack_config.py"]
    T_MGR["test_manage_services.py"]
  end

  subgraph ARCHIVE["archive/ (gitignored)"]
    ARC_WF["n8n/backup/workflows/* · bifrost/* · neo4j-pre-volume-backup/"]
    ARC_PIPE["n8n_pipe.py"]
  end

  START --> ENV
  START -->|"writes scoped LF .env"| SUPA_ENV
  START -->|"sparse-clones (protects DB)"| SUPA_DC
  START -->|"copies & toggles otel.enabled"| BF_BASE
  START --> BF_CFG
  START -->|"writes escaped JSON"| D_CFG
  START -->|"copies & replaces secret"| SX_BASE
  START --> SX_GEN
  START -->|"ensures subdirs"| SHARED
  START -->|"ensures subdirs"| N8N_BKP
  START --> DC_PRIV
  START --> DC_PUB
  START -.->|"subprocess sync (30s timeout)"| MGR

  DC -->|"include"| SUPA_DC
  DC --> CADDY
  DC --> CTRL_STUB
  DC --> BF_CFG
  DC --> CH_XML
  DC --> COMFY_CFG
  DC --> SX_GEN
  DC --> D_CFG
  DC --> D_HTML
  DC --> SHARED
  DC --> N8N_BKP

  DC_PRIV --> MGR
  DC_PRIV --> PRIV_CTRL
  DC_PRIV --> D_STATE

  CADDY --> CTRL_STUB
  CADDY --> D_HTML
  CADDY --> D_CFG
  PRIV_CTRL -.->|"bind-mounts over stub in private mode"| CTRL_STUB

  MGR --> D_STATE
  D_HTML --> D_JS
  D_HTML --> D_CSS
  D_JS -.->|"GET /config.json · /api/control/*"| CADDY

  T_MGR --> MGR
  T_CFG --> START

  class ARC_WF,ARC_PIPE unwired;
```

## Key couplings (CONFIRMED)

- **`docker-compose.yml` is the hub**: includes `supabase/docker/docker-compose.yml`, mounts tracked configs from `config/` (`caddy/`, `langfuse/clickhouse/`), pure static UI from `dashboard/`, and runtime/host data from `${DATA_DIR:-./data}/`.
- **Clean runtime generation**: `start_services.py` reads tracked templates in `config/` and writes generated runtime files strictly under `data/runtime/` (`bifrost/config.json`, `dashboard/config.json`, `searxng/settings.yml`) plus scoped LF `supabase/docker/.env`.
- **State bridge**: `manage_services.py` resolves its host-CLI default state path from `DATA_DIR` (`data/state/services-state.json`) and writes atomically with cross-process file lock + `fsync`; `start_services.py` invokes `manage_services.py sync --updated-by start_services` after boot (adding `--apply-desired` in `public` mode).
- **Strict Caddy isolation**: `caddy` mounts `./dashboard:/srv/dashboard:ro` and `${DATA_DIR:-./data}/runtime/dashboard:/srv/runtime/dashboard:ro`, never touching `data/state/`.
- **No circular dependencies**: All Python modules (`start_services.py`, `manage_services.py`) are stdlib-only and independent; `start_services.py` only shells out to `manage_services.py`.
- **Unwired local files**: `archive/` (`n8n_pipe.py`, legacy workflows, unmounted Bifrost JSON exports, pre-volume Neo4j backup) is gitignored and never loaded automatically.
