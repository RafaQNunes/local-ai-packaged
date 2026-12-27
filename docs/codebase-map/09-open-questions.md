# Open Questions & Map Edges

## Confirmed unknowns

- **Bifrost runtime image version & schema**: `docker-compose.yml:158` uses mutable tag `maximhq/bifrost:latest`, so exact binary version, SQLite schema inside `bifrost_data/config.db` & `logs.db`, and whether `BIFROST_ENCRYPTION_KEY` / `BIFROST_SETUP_TOKEN` are enforced on boot depend on the pulled image.
- **Bifrost custom pricing/model files**: `docker-compose.yml:177` mounts `./bifrost:/app/bifrost:ro` alongside gitignored `bifrost/datasheet.json` and `bifrost/model-parameters.json`, but `bifrost/config.json` does not reference `/app/bifrost/datasheet.json` or `/app/bifrost/model-parameters.json`. Whether Bifrost loads them via CLI/UI or ignores them is not verifiable from repository code alone.
- **Upstream Supabase services**: `./supabase/` is gitignored and cloned at runtime from `supabase/supabase` `master`; exact image tags and internal services vary with when `--update-supabase` was last run.

## Questions for the developer

1. Should `maximhq/bifrost:latest` be pinned to a release tag/digest (similar to the previous gateway policy), or stay floating on `:latest`?
2. Are `bifrost/datasheet.json` and `bifrost/model-parameters.json` meant to be wired in `bifrost/config.json` (or Bifrost UI custom model catalog), or are they local reference exports?
3. Should `open-webui` remain wired directly to `OLLAMA_BASE_URL` (`http://ollama:11434`), or also default to `bifrost:4000/v1`?
4. Should `bifrost` be added to `LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST` in `docker-compose.yml` for Langfuse Playground / LLM-as-a-Judge calls?
5. Should `tests/test_manage_services.py` be updated to assert `"bifrost"` in `test_redis_and_core_services_are_excluded` and add config tests for `bifrost/config.json` and `langfuse/clickhouse/*.xml`?

## What was not explored

- `supabase/docker/` — gitignored upstream clone; only its include path (`docker-compose.yml:2`), `.env` copy target, and `pooler.exs` LF fix were verified.
- `archive/` (`archive/n8n/backup/workflows/`, `archive/n8n-tool-workflows/`, `archive/n8n_pipe.py`) — gitignored legacy starter workflows and Open WebUI pipe script; not wired into the running stack.
- `bifrost/datasheet.json` (lines 41–609) and `bifrost/model-parameters.json` (lines 41–1362) — gitignored local JSON catalogs; inspected only headers to identify purpose.
- `dashboard/styles.css` — styling only; no functional routing or state logic.
- Container internals for third-party images (`maximhq/bifrost`, `langfuse/langfuse:4`, `n8nio/n8n`, `open-webui`, `langflow`, `caddy`, `valkey`, `searxng`, `qdrant`, `neo4j`, `ollama`).
