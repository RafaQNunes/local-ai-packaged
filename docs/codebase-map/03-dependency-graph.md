# Dependency Graph

Grouped by repository directory. Dashed grey nodes exist locally (gitignored) and are not wired into runtime execution unless noted.

```mermaid
flowchart LR
  classDef unwired stroke-dasharray: 5 5,stroke:#999,color:#999;

  subgraph ROOT["/ (root)"]
    START["start_services.py"]
    MGR["manage_services.py"]
    DC["docker-compose.yml"]
    DC_PRIV["docker-compose.override.private.yml"]
    DC_PUB["docker-compose.override.public.yml"]
    CADDY["Caddyfile"]
    ENV[".env (.env.example)"]
  end

  subgraph BIFROST["bifrost/"]
    BF_BASE["config.base.json (tracked)"]
    BF_CFG["config.json (generated, gitignored)"]
  end

  subgraph CADDY_ADDON["caddy-addon/"]
    PRIV_CTRL["private-control.caddy"]
    CTRL_STUB["dashboard-api/control.conf"]
  end

  subgraph DASH["dashboard/"]
    D_HTML["index.html"]
    D_JS["app.js"]
    D_CSS["styles.css"]
    D_CFG["config.json (generated, gitignored)"]
    D_STATE["state/services-state.json (gitignored)"]
  end

  subgraph LANGFUSE["langfuse/clickhouse/"]
    CH_XML["config.d/*.xml · users.d/low-memory-profile.xml"]
  end

  subgraph SEARX["searxng/"]
    SX_BASE["settings-base.yml"]
    SX_GEN["settings.yml (generated, gitignored)"]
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
    ARC_WF["n8n/backup/workflows/*"]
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
  START --> DC_PRIV
  START --> DC_PUB
  START -.->|"subprocess sync (30s timeout)"| MGR

  DC -->|"include"| SUPA_DC
  DC --> CADDY
  DC --> BF_CFG
  DC --> CH_XML
  DC --> SX_GEN
  DC --> D_HTML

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

- **`docker-compose.yml` is the hub**: includes `supabase/docker/docker-compose.yml`, mounts `Caddyfile`, runtime `bifrost/config.json`, `langfuse/clickhouse/*.xml`, `searxng/`, and `dashboard/`.
- **Clean runtime generation**: `start_services.py` generates `bifrost/config.json` (from `bifrost/config.base.json`), `dashboard/config.json` (JSON-escaped, redacted in public mode), `searxng/settings.yml` (from `searxng/settings-base.yml`), and scoped LF `supabase/docker/.env` without mutating tracked files.
- **State bridge**: `manage_services.py` writes `dashboard/state/services-state.json` atomically with cross-process file lock + `fsync`; `start_services.py` invokes `manage_services.py sync --updated-by start_services` after boot.
- **No circular dependencies**: All Python modules (`start_services.py`, `manage_services.py`) are stdlib-only and independent; `start_services.py` only shells out to `manage_services.py`.
- **Unwired local files**: `archive/` (`n8n_pipe.py`, legacy workflows) is gitignored and never loaded automatically.
