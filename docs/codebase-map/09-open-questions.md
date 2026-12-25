# Open Questions

## Confirmed Unknowns

- **Supabase internal service list**: `supabase/docker/docker-compose.yml` is gitignored and managed externally by `start_services.py`, so its exact service definitions depend on whichever upstream commit is checked out locally.
- **Active n8n workflows at runtime**: Sample starter workflows and standalone tool workflows were moved to the git-ignored `archive/` folder (`archive/n8n/backup/workflows/`, `archive/n8n-tool-workflows/`). The live DB state inside `n8n_storage` / `db` is not inspected.
- **Duplicate public override files**: `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` are byte-for-byte identical (9 lines each).

## Questions for the Developer

- Are any of the archived `archive/n8n-tool-workflows/*.json` templates actively imported into n8n or Langflow?
- Are all unpinned `:latest` / `:main` image tags (`n8n`, `open-webui`, `langflow`, `neo4j`, `qdrant`, `minio`, `clickhouse`, `searxng`) intentionally left floating, or should they be pinned for stability?

## What Was Not Explored

- `supabase/` (externally sparse-cloned upstream repository, ignored by `.gitignore`).
- `archive/n8n/backup/workflows/*.json`, `archive/n8n-tool-workflows/*.json`, `archive/assets/n8n-demo.gif`, and `archive/.github/ISSUE_TEMPLATE/` (git-ignored upstream extras; `V3_Local_Agentic_RAG_AI_Agent.json` webhook trigger was spot-checked only).
- `dashboard/index.html:83` still mentions `n8n_pipe.py` in its internal-DNS tooltip text (left unchanged as application markup).
- `dashboard/styles.css` (visual styling only).
- `docker-data/` and `neo4j/` (runtime persistent data directories).
- `docs/APPLICATION_MAP.md` (existing reference documentation; implementation files were used as the source of truth).
