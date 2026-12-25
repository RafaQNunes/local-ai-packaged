# Dependency Graph

This graph shows dependencies between repository files, configuration templates, runtime services, and the included Supabase repository.

```mermaid
flowchart LR
    Start["start_services.py"] --> Env[".env"]
    Start --> SupaClone["supabase/docker/\n(sparse clone)"]
    Start --> SupaEnv["supabase/docker/.env\n(copied from .env)"]
    Start --> SearxBase["searxng/settings-base.yml"]
    Start --> SearxYml["searxng/settings.yml\n(generated)"]
    Start --> Compose["docker-compose.yml"]
    Start --> PrivOvr["docker-compose.override.private.yml"]
    Start --> PubOvr["docker-compose.override.public.yml"]
    Start --> PubSupaOvr["docker-compose.override.public.supabase.yml"]

    Compose -->|include| SupaCompose["supabase/docker/docker-compose.yml"]
    Compose --> Caddyfile["Caddyfile"]
    Compose --> CaddyAddon["caddy-addon/*.conf"]
    Compose --> Dashboard["dashboard/\n(index.html, app.js, styles.css)"]
    Compose --> N8nBackup["n8n/backup/ (empty mount target)"]
    Compose --> Shared["shared/"]
    Compose --> SearxYml

    Dashboard -->|fetch| ConfigJson["Caddy /config.json"]
    OpenWebUI["open-webui"] -.->|optional manual import| Pipe["archive/n8n_pipe.py\n(git-ignored)"]
    Pipe -.->|HTTP POST| N8N["n8n webhooks"]
    N8nTools["archive/n8n-tool-workflows/*.json\n(git-ignored)"] -.->|optional import| N8N
```

## Key Coupling Observations

- **Root `.env` is the single secret source**: `start_services.py:216-227` copies root `.env` verbatim to `supabase/docker/.env`. Changing `POSTGRES_PASSWORD` or `ENCRYPTION_KEY` affects multiple services simultaneously.
- **`start_services.py` mutates `docker-compose.yml`**: `check_and_fix_docker_compose_for_searxng()` (`start_services.py:362-436`) edits the `searxng` service block in place to comment/uncomment `cap_drop: - ALL`.
- **Caddy `/config.json` couples `Caddyfile` and `dashboard/app.js`**: Both share the exact 9 keys: `dashboard`, `n8n`, `webui`, `langflow`, `langfuse`, `supabase`, `neo4j`, `ollama`, `searxng` (`Caddyfile:11`, `dashboard/app.js:186-196`).
- **Two identical public override files**: `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` have identical 9-line contents resetting ports for `analytics`, `kong`, and `supavisor`.
- **Optional archived extras**: `n8n_pipe.py`, `n8n/backup/workflows/`, `n8n-tool-workflows/`, `assets/n8n-demo.gif`, and `.github/ISSUE_TEMPLATE/` were moved to the git-ignored `archive/` directory. Only the empty `./n8n/backup/` bind-mount directory stays in the stack layout (`docker-compose.yml:109`).
- **No circular dependencies**: Startup dependencies are strictly layered (`redis`/`postgres`/`clickhouse`/`minio` healthchecks -> `langfuse-*`; `redis` healthcheck -> `searxng`; `ollama-*` -> `ollama-pull-llama-*`; Supabase stack -> 10s sleep -> local AI stack).
