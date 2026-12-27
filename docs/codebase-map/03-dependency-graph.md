# Dependency Graph

Grouped by repository directory. Dashed grey nodes exist locally (gitignored) but are not wired into runtime execution.

```mermaid
flowchart LR
  classDef unwired stroke-dasharray: 5 5,stroke:#999,color:#999;

  subgraph ROOT["/ (root)"]
    START["start_services.py"]
    MGR["manage_services.py"]
    DC["docker-compose.yml"]
    DC_PRIV["docker-compose.override.private.yml"]
    DC_PUB["docker-compose.override.public.yml"]
    DC_SUPA["docker-compose.override.public.supabase.yml"]
    CADDY["Caddyfile"]
    ENV[".env (.env.example)"]
  end

  subgraph BIFROST["bifrost/"]
    BF_CFG["config.json"]
    BF_DATA["datasheet.json · model-parameters.json (gitignored)"]
  end

  subgraph CADDY_ADDON["caddy-addon/"]
    PRIV_CTRL["private-control.caddy"]
    CTRL_STUB["dashboard-api/control.conf"]
  end

  subgraph DASH["dashboard/"]
    D_HTML["index.html"]
    D_JS["app.js"]
    D_CSS["styles.css"]
    D_STATE["state/services-state.json (gitignored)"]
  end

  subgraph LANGFUSE["langfuse/clickhouse/"]
    CH_XML["config.d/*.xml · users.d/low-memory-profile.xml"]
  end

  subgraph SEARX["searxng/"]
    SX_BASE["settings-base.yml"]
    SX_GEN["settings.yml (generated)"]
  end

  subgraph SUPA["supabase/docker/ (gitignored clone)"]
    SUPA_DC["docker-compose.yml"]
    SUPA_ENV[".env (copied from root)"]
  end

  subgraph TESTS["tests/"]
    T_MGR["test_manage_services.py"]
  end

  subgraph ARCHIVE["archive/ (gitignored)"]
    ARC_WF["n8n/backup/workflows/* · n8n-tool-workflows/*"]
    ARC_PIPE["n8n_pipe.py"]
  end

  START --> ENV
  START -->|"copies .env"| SUPA_ENV
  START -->|"sparse-clones"| SUPA_DC
  START -->|"copies & replaces secret"| SX_BASE
  START --> SX_GEN
  START -->|"mutates cap_drop on first run"| DC
  START --> DC_PRIV
  START --> DC_PUB
  START --> DC_SUPA
  START -.->|"subprocess sync (30s timeout)"| MGR

  DC -->|"include"| SUPA_DC
  DC --> CADDY
  DC --> BF_CFG
  DC -.->|"mounts ./bifrost:/app/bifrost:ro"| BF_DATA
  DC --> CH_XML
  DC --> SX_GEN
  DC --> D_HTML

  DC_PRIV --> MGR
  DC_PRIV --> PRIV_CTRL
  DC_PRIV --> D_STATE

  CADDY --> CTRL_STUB
  CADDY --> D_HTML
  PRIV_CTRL -.->|"bind-mounts over stub in private mode"| CTRL_STUB

  MGR --> D_STATE
  D_HTML --> D_JS
  D_HTML --> D_CSS
  D_JS -.->|"GET /config.json · /api/control/*"| CADDY

  T_MGR --> MGR
  T_MGR --> START

  class ARC_WF,ARC_PIPE unwired;
```

## Key couplings (CONFIRMED)

- **`docker-compose.yml` is the hub**: includes `supabase/docker/docker-compose.yml`, mounts `Caddyfile`, `bifrost/config.json`, `bifrost/`, `langfuse/clickhouse/*.xml`, `searxng/`, and `dashboard/`.
- **State bridge**: `manage_services.py` writes `dashboard/state/services-state.json` atomically (`manage_services.py:423-436`); `start_services.py:515-539` invokes `manage_services.py sync --updated-by start_services` after boot.
- **Self-mutating config**: `start_services.py:369-447` edits `docker-compose.yml` in place to comment/uncomment SearXNG's `cap_drop: - ALL` depending on `searxng/uwsgi.ini`.
- **No circular dependencies**: All Python modules (`start_services.py`, `manage_services.py`) are stdlib-only and independent; `start_services.py` only shells out to `manage_services.py`.
- **Unwired local files**: `archive/` (`n8n_pipe.py`, legacy workflows) is gitignored and never loaded automatically.
