# Open Questions

## Confirmed Unknowns

- **Supabase internal service list**: `supabase/docker/docker-compose.yml` is gitignored and managed externally by `start_services.py`, so its exact service definitions depend on whichever upstream commit is checked out locally.
- **Active n8n workflows at runtime**: Only exported backup JSONs in `n8n/backup/workflows/` and standalone tool workflows in `n8n-tool-workflows/` are visible in the repo; the live DB state inside `n8n_storage` / `db` is not inspected.
- **Duplicate public override files**: `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` are byte-for-byte identical (9 lines each).

## Questions for the Developer

- Are `n8n-tool-workflows/*.json` actively used with Langflow or only kept as reference templates?
- Are all unpinned `:latest` / `:main` image tags (`n8n`, `open-webui`, `langflow`, `neo4j`, `qdrant`, `minio`, `clickhouse`, `searxng`) intentionally left floating, or should they be pinned for stability?

## What Was Not Explored

- `supabase/` (externally sparse-cloned upstream repository, ignored by `.gitignore`).
- `n8n/backup/workflows/*.json` and `n8n-tool-workflows/*.json` (workflow node internals were not individually traced).
- `dashboard/styles.css` (visual styling only).
- `docker-data/` and `neo4j/` (runtime persistent data directories).
- `docs/APPLICATION_MAP.md` (existing reference documentation; implementation files were used as the source of truth).
