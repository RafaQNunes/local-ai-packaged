# Open Questions & What Was Not Explored

## Confirmed unknowns

The repository alone does not establish these facts:

1. **Upstream `supabase/docker/docker-compose.yml` port exposure**: Whether any Supabase service *besides* `analytics`, `kong`, and `supavisor` publishes host ports (which would not be reset by `docker-compose.override.public.yml`).
2. **SearXNG `uwsgi.ini` creation state**: `searxng/` currently holds only `settings-base.yml` and `settings.yml` (no `uwsgi.ini`), so `docker-compose.yml:393-394` keeps `cap_drop: - ALL` commented out. Whether SearXNG has ever completed a first boot in this workspace is unknown.
3. **Active root `.env` values**: `.env` was intentionally not read (contains secrets), so the exact active hostnames, `POSTGRES_VERSION`, `OLLAMA_GPU_COUNT`, and `LANGFLOW_AUTO_LOGIN` values are unknown.
4. **Upstream container internals**: Behavior inside third-party images (`n8nio/n8n:latest`, `langfuse/langfuse*:3`, `ghcr.io/open-webui/open-webui:main`, `langflowai/langflow:latest`, `ollama/ollama:latest`, `pgsty/minio:latest`, `clickhouse/clickhouse-server`).

## Questions for the developer

1. Should `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` remain duplicated, or can `start_services.py` converge on a single public override file given `docker-compose.yml:1-2` already uses `include:`?
2. Should `README.md:332-334` be updated to match `docker-compose.yml:59` (`gemma4:e2b` and `bge-m3`), or should `x-init-ollama` be changed back?
3. Are the legacy files in `archive/` (`archive/n8n/backup/workflows/`, `archive/n8n-tool-workflows/`, `archive/n8n_pipe.py`) still meant to be kept locally for reference, and should `n8n/backup/` remain mounted as an empty folder?
4. Is `NODES_EXCLUDE=[]` (`docker-compose.yml:32`) intentionally kept on even in `--environment public` deployments?
5. Should `dashboard/app.js` keep `mode: "no-cors"` probes (accepting false-positive `"Reachable"` on HTTP 4xx/5xx) or switch to a server-side/Caddy health proxy?

## What was not explored

- `supabase/docker/docker-compose.yml` and `supabase/docker/volumes/` — sparse-cloned upstream code, not inspected line-by-line.
- `.env` and `searxng/settings.yml` — skipped to avoid reading live secrets.
- `dashboard/styles.css` (656 lines) — line count checked only; CSS styling rules not traced.
- `archive/n8n/backup/workflows/*.json`, `archive/n8n-tool-workflows/*.json`, `archive/.github/` — legacy archived files, not traced.
- `neo4j/data/`, `neo4j/logs/` — runtime database state and logs, not inspected.
- `docker-data/` — Docker Desktop WSL2 VHDX disk files (`docker_data.vhdx`, `ext4.vhdx`), binary runtime storage.
- `assets/n8n-demo.gif` — static media asset.
- `docs/.wslconfig.example` — read in full (`24` lines); standalone Windows WSL2 tuning reference (`memory=20GB`, `swap=20GB`, `autoMemoryReclaim=gradual`, `sparseVhd=true`), not wired into Docker Compose.
- `n8n/backup/`, `shared/` — verified empty. `caddy-addon/` holds `.gitkeep`, `dashboard-api/` (`.gitkeep` + inert placeholder `control.conf` so private mode can bind-mount onto the `:ro` parent directory), and `private-control.caddy` (mounted only in private override). `dashboard/state/` holds `.gitkeep` (runtime `*.json` snapshots gitignored).
