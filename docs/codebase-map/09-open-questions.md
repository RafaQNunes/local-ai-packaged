# Open Questions & Map Edges

## Confirmed unknowns

- **Upstream Supabase services**: `./supabase/` is gitignored and cloned at runtime from `supabase/supabase` `master`; exact image tags and internal services vary with when `--update-supabase` was last run.

## Questions for the developer

1. Should `open-webui` remain wired directly to `OLLAMA_BASE_URL` (`http://ollama:11434`), or also default to `bifrost:4000/v1`?
2. Should `n8n` migrate to external task runner mode (`N8N_RUNNERS_MODE=external`) to clear the n8n task-runner deprecation warning?
3. When adding **ComfyUI**, **OpenCode**, **T3 Code**, and **Obsidian**, confirm whether each should use the default `${DATA_DIR}/shared/*` subfolders or external `.env` overrides (`COMFYUI_DATA_DIR`, `PROJECTS_DIR`, `OBSIDIAN_VAULT_DIR`).
4. *(Resolved 2026-12-31)* `bifrost` is pinned to `BIFROST_VERSION:-v2.9.2`, `./bifrost:/app/bifrost:ro` was removed, unmounted `datasheet.json` and `model-parameters.json` moved to `archive/bifrost/`, Caddy no longer serves `/state/*` (`404`), and runtime configs/state live cleanly under `data/`.

## What was not explored

- `supabase/docker/` — gitignored upstream clone; only its include path (`docker-compose.yml`), `.env` copy target, and `pooler.exs` LF fix were verified.
- `archive/` (`archive/n8n/backup/workflows/`, `archive/n8n-tool-workflows/`, `archive/n8n_pipe.py`, `archive/bifrost/`, `archive/neo4j-pre-volume-backup/`) — gitignored local archives; not wired into the running stack.
- `dashboard/styles.css` — styling only; no functional routing or state logic.
- Container internals for third-party images (`maximhq/bifrost`, `langfuse/langfuse:4`, `n8nio/n8n`, `open-webui`, `langflow`, `caddy`, `valkey`, `searxng`, `qdrant`, `neo4j`, `ollama`).
