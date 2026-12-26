# Dependency Graph

This diagram groups files by repository directory and shows configuration, bootstrap, and runtime couplings. Dashed grey nodes are present on disk but not wired into the running stack.

```mermaid
flowchart LR
    subgraph Root["Root Configuration & Entrypoints"]
        EnvEx[".env.example"]
        Env[".env"]
        StartPy["start_services.py"]
        ManagePy["manage_services.py"]
        ManageLitellmPy["manage_litellm.py"]
        Compose["docker-compose.yml"]
        PrivOv["docker-compose.override.private.yml"]
        PubOv["docker-compose.override.public.yml"]
        PubSupaOv["docker-compose.override.public.supabase.yml"]
        Caddyfile["Caddyfile"]
    end

    subgraph SupaDir["supabase/ (sparse-cloned)"]
        SupaEnv["supabase/docker/.env"]
        SupaCompose["supabase/docker/docker-compose.yml"]
        SupaEnvEx["supabase/docker/.env.example"]
        Pooler["supabase/docker/volumes/pooler/pooler.exs"]
    end

    subgraph SearxDir["searxng/"]
        SearxBase["searxng/settings-base.yml"]
        SearxLive["searxng/settings.yml"]
        SearxUwsgi["searxng/uwsgi.ini (absent)"]
    end

    subgraph DashDir["dashboard/"]
        DashHTML["dashboard/index.html"]
        DashJS["dashboard/app.js"]
        DashCSS["dashboard/styles.css"]
        DashState["dashboard/state/services-state.json (gitignored)"]
    end

    subgraph AddonDir["caddy-addon/"]
        AddonKeep["caddy-addon/.gitkeep"]
        DashApiKeep["caddy-addon/dashboard-api/.gitkeep"]
        PrivCtrlCaddy["caddy-addon/private-control.caddy"]
    end

    subgraph LitellmDir["litellm/"]
        LitellmCfg["litellm/config.yaml"]
        LitellmInit["litellm/init-db.sh"]
        LitellmBackups["litellm/backups/ (gitignored)"]
        LitellmExports["litellm/exports/ (gitignored)"]
    end

    subgraph LangfuseDir["langfuse/clickhouse/"]
        CHLowMem["config.d/low-memory.xml"]
        CHDisableLogs["config.d/disable-logs.xml"]
        CHUserProfile["users.d/low-memory-profile.xml"]
    end

    subgraph TestsDir["tests/"]
        ManageTests["tests/test_manage_services.py"]
        LitellmTests["tests/test_litellm_integration.py"]
        LangfuseV4Tests["tests/test_langfuse_v4_config.py"]
    end

    subgraph ArchiveDir["archive/ (unwired)"]
        ArchPipe["archive/n8n_pipe.py"]
        ArchWF["archive/n8n/backup/workflows/*.json"]
        ArchTools["archive/n8n-tool-workflows/*.json"]
    end

    classDef unwired stroke-dasharray: 5 5,stroke:#999,color:#999;
    class ArchPipe,ArchWF,ArchTools,AddonKeep,SearxUwsgi unwired;

    EnvEx -.->|"manual copy"| Env
    Env -->|"validated by"| StartPy
    Env -->|"copied to"| SupaEnv
    SupaEnvEx -.->|"diff warning only"| StartPy
    Pooler -.->|"CRLF->LF on Windows"| StartPy

    StartPy -->|"include / compose -f"| Compose
    StartPy -->|"compose -f (stage 1)"| SupaCompose
    StartPy -->|"--environment private"| PrivOv
    StartPy -->|"--environment public"| PubOv
    StartPy -->|"--environment public"| PubSupaOv
    StartPy -->|"toggles cap_drop via regex"| Compose
    StartPy -->|"generates / replaces secret"| SearxLive

    Compose -->|"include: (line 1-2)"| SupaCompose
    PrivOv --> Compose
    PubOv --> Compose
    PubSupaOv --> SupaCompose

    SearxBase -->|"copied if missing"| SearxLive
    SearxUwsgi -.->|"gates cap_drop toggle"| StartPy

    Caddyfile -->|"serves /srv/dashboard"| DashHTML
    DashHTML --> DashCSS
    DashHTML --> DashJS
    Caddyfile -->|"GET /config.json & /state/*"| DashJS
    AddonKeep -.->|"glob import /etc/caddy/addons/*.conf"| Caddyfile
    DashApiKeep -.->|"glob import /etc/caddy/addons/dashboard-api/*.conf"| Caddyfile
    PrivCtrlCaddy -->|"mounted in private override only"| Caddyfile
    PrivCtrlCaddy -->|"reverse_proxy /api/control/*"| ManagePy
    StartPy -.->|"read-only sync post-boot"| ManagePy
    ManagePy <-->|"atomic rw"| DashState
    PrivOv -->|"adds docker-socket-proxy & stack-control"| ManagePy
    ManageTests --> ManagePy
    ManageTests --> StartPy
    LitellmInit -.->|"CRLF->LF on Windows"| StartPy
    LitellmCfg -->|"mounted ro"| Compose
    LitellmInit -->|"mounted ro"| Compose
    ManageLitellmPy -->|"pg_dump / restore"| LitellmBackups
    ManageLitellmPy -->|"export-keys"| LitellmExports
    LitellmTests --> ManageLitellmPy
    LitellmTests --> ManagePy
    LitellmTests --> StartPy
    CHLowMem -->|"mounted ro"| Compose
    CHDisableLogs -->|"mounted ro"| Compose
    CHUserProfile -->|"mounted ro"| Compose
    LangfuseV4Tests --> Compose
    LangfuseV4Tests --> ManagePy
```

## Important Couplings & Suspicious Relationships

1. **Duplicate public override files (`docker-compose.override.public.yml:1-9`, `docker-compose.override.public.supabase.yml:1-9`)**: Byte-for-byte identical, resetting `ports: !reset null` on `analytics`, `kong`, and `supavisor`. Because `docker-compose.yml:1-2` already uses `include: - ./supabase/docker/docker-compose.yml`, any edit to one override must be mirrored in the other.
2. **Self-mutating YAML coupling (`start_services.py:364-442`)**: `start_services.py` edits `docker-compose.yml` in place with indentation-sensitive regexes (`^    cap_drop:\r?\n      - ALL`). Reformatting `docker-compose.yml` around `searxng:` silently breaks the toggle.
3. **Shared `.env` broadcast (`start_services.py:228-241`)**: Root `.env` is unconditionally copied over `supabase/docker/.env` on every non-`--check` run, overwriting any manual edits made inside `supabase/docker/.env`.
4. **Shared Redis (`searxng/settings-base.yml:10-11`, `docker-compose.yml:240-242`)**: Both Langfuse and SearXNG use `redis://redis:6379/0` with empty `REDIS_AUTH`; enabling Redis auth requires updating both `.env` and `searxng/settings-base.yml` / `settings.yml`.
5. **Hardcoded service DNS strings**: `Caddyfile`, `docker-compose.yml`, `searxng/settings-base.yml`, and `dashboard/app.js` all hardcode Docker Compose service names (`n8n`, `open-webui`, `langflow`, `langfuse-web`, `kong`, `neo4j`, `ollama`, `qdrant`, `minio`, `redis`, `db`, `postgres`).
6. **Runtime config contract (`Caddyfile:11` <-> `dashboard/app.js`)**: Both files enumerate the exact same 10 keys (`dashboard`, `n8n`, `webui`, `langflow`, `langfuse`, `supabase`, `neo4j`, `ollama`, `searxng`, `litellm`). Adding a proxied service requires updating both plus `docker-compose.yml` and `.env.example`.
7. **Unwired archive (`archive/`)**: `archive/n8n_pipe.py` and workflow JSONs are not mounted or referenced by `docker-compose.yml` or `start_services.py` (only mentioned in `README.md` as manual imports).
8. **Private-only control coupling**: `caddy-addon/private-control.caddy` uses the `.caddy` extension so the global `import /etc/caddy/addons/*.conf` never loads it; it is bind-mounted as `control.conf` solely by `docker-compose.override.private.yml`.
