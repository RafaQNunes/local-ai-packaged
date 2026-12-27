# Open Questions & Map Edges

## Confirmed unknowns

- **Bifrost runtime image version & schema**: `docker-compose.yml` uses mutable tag `maximhq/bifrost:latest` (observed live as `v2.9.2` on `2026-12-27`), so exact binary version and SQLite schema inside `bifrost_data/config.db` & `logs.db` depend on the pulled image.
- **Bifrost custom pricing/model files**: `docker-compose.yml` mounts `./bifrost:/app/bifrost:ro` alongside gitignored `bifrost/datasheet.json` (20 KB) and `bifrost/model-parameters.json` (41 KB), whereas Bifrost maintains its own auto-synced `/app/data/datasheet.json` (6.5 MB) and `17546` model parameter records. Whether the `/app/bifrost/*.json` files are loaded or kept solely for reference is not wired in `bifrost/config.json`.
- **Upstream Supabase services**: `./supabase/` is gitignored and cloned at runtime from `supabase/supabase` `master`; exact image tags and internal services vary with when `--update-supabase` was last run.

## Questions for the developer

1. Should `maximhq/bifrost:latest` (and other `:latest`/`:main` images) be pinned to release tags/digests?
2. Are `bifrost/datasheet.json` and `bifrost/model-parameters.json` meant to be wired in `bifrost/config.json` or kept only as local reference exports?
3. Should `open-webui` remain wired directly to `OLLAMA_BASE_URL` (`http://ollama:11434`), or also default to `bifrost:4000/v1`? (Note: live `open-webui` already connects to `bifrost:4000` via its DB config and now waits on `bifrost` healthy.)
4. Should `n8n` migrate to external task runner mode (`N8N_RUNNERS_MODE=external`) to clear the n8n 3.7.6 deprecation warning?
5. *(Resolved 2026-12-27)* `bifrost` is now included in `LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST`, `tests/test_manage_services.py` asserts `"bifrost"` exclusion, and `tests/test_stack_config.py` covers `bifrost/config.json`, `langfuse/clickhouse/*.xml`, Compose modes, and `.env.example`.

## What was not explored

- `supabase/docker/` — gitignored upstream clone; only its include path (`docker-compose.yml:2`), `.env` copy target, and `pooler.exs` LF fix were verified.
- `archive/` (`archive/n8n/backup/workflows/`, `archive/n8n-tool-workflows/`, `archive/n8n_pipe.py`) — gitignored legacy starter workflows and Open WebUI pipe script; not wired into the running stack.
- `bifrost/datasheet.json` (lines 41–609) and `bifrost/model-parameters.json` (lines 41–1362) — gitignored local JSON catalogs; inspected only headers to identify purpose.
- `dashboard/styles.css` — styling only; no functional routing or state logic.
- Container internals for third-party images (`maximhq/bifrost`, `langfuse/langfuse:4`, `n8nio/n8n`, `open-webui`, `langflow`, `caddy`, `valkey`, `searxng`, `qdrant`, `neo4j`, `ollama`).
