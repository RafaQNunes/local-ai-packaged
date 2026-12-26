# AGENTS.md

Guidance for any agent harness working in this repository (`CLAUDE.md` delegates here via `@AGENTS.md`).  
Architecture map & runbook notes: [`docs/codebase-map/INDEX.md`](docs/codebase-map/INDEX.md) (secrets & backup/upgrade commands in [`08-key-concepts.md`](docs/codebase-map/08-key-concepts.md)).

## Project Overview

Docker Compose (`-p localai`) self-hosted AI stack combining **Supabase** (`./supabase/docker/docker-compose.yml`), **Ollama**, **LiteLLM Proxy**, **n8n**, **Open WebUI**, **Langflow**, **Qdrant**, **Neo4j**, **SearXNG**, **Langfuse v4** (`langfuse-web`, `langfuse-worker`, `postgres`, `clickhouse:26.8-alpine`, `minio`), shared **Redis/Valkey**, and **Caddy** (reverse proxy + static `dashboard/`).

## Commands

```bash
python start_services.py --profile gpu-nvidia --check                     # Read-only preflight check
python start_services.py --profile gpu-nvidia                             # Start (cpu | gpu-nvidia | gpu-amd | none)
python start_services.py --profile gpu-nvidia --environment public        # Caddy :80/:443 only
python start_services.py --profile gpu-nvidia --upgrade                   # Pull images and restart
python start_services.py --profile gpu-nvidia --upgrade --update-supabase # Also pull upstream supabase/docker
python manage_services.py status                                          # Optional groups status + state snapshot
python manage_services.py stop langfuse                                  # Stop optional group (neo4j|langflow|qdrant|langfuse|all)
python manage_services.py start langfuse                                 # Start optional group (staged health wait for langfuse)
python manage_services.py sync --apply-desired                           # Reconcile Docker to saved dashboard/state/services-state.json
python manage_litellm.py backup                                           # Dump Supabase schema 'litellm' to litellm/backups/
python manage_litellm.py restore --input <dump.sql> --confirm             # Restore 'litellm' schema dump into supabase-db
python manage_litellm.py export-keys                                      # Export masked models, credentials & virtual key metadata
python manage_litellm.py export-keys --include-secrets --format yaml      # Export decrypted provider API keys (gitignored)
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <profile> down
```

- Always use `start_services.py` for first boot (clones `./supabase/`). Manual `docker compose` requires `-f docker-compose.override.private.yml` or `-f docker-compose.override.public.yml`.

## Ports & Internal DNS

| Service | Internal DNS | Private Host Port |
| :--- | :--- | :--- |
| `dashboard` (`caddy`) | `http://caddy:8090` | `127.0.0.1:8090` |
| `stack-control` (private only) | `http://stack-control:8095` | internal via `/api/control/*` |
| `n8n` | `http://n8n:5678` | `127.0.0.1:5678` |
| `open-webui` | `http://open-webui:8080` | `127.0.0.1:8080` |
| `litellm` | `http://litellm:4000` | `127.0.0.1:4000` |
| `langflow` | `http://langflow:7860` | `127.0.0.1:7860` |
| `ollama` (`ollama-*`) | `http://ollama:11434` | `127.0.0.1:11434` |
| `kong` (Supabase) | `http://kong:8000` | `0.0.0.0:8000` / `8443` |
| `searxng` | `http://searxng:8080` | `127.0.0.1:8081` |
| `langfuse-web` / `worker` | `http://langfuse-web:3000` / `:3030` | `127.0.0.1:3000` / `:3030` |
| `neo4j` | `neo4j:7474` / `7687` | `127.0.0.1:7474` / `7473` / `7687` |
| `qdrant` | `http://qdrant:6333` | `127.0.0.1:6333` / `6334` |
| `db` (Supabase) / `postgres` (Langfuse) | `db:5432` / `postgres:5432` | `0.0.0.0:6543,5432` / `127.0.0.1:5433` |
| `clickhouse` / `minio` / `redis` | `clickhouse:8123` / `minio:9000` / `redis:6379` | `127.0.0.1:8123,9000,9009` / `:9010,9011` / `:6379` |

## Critical Guardrails

- **Dual Postgres + LiteLLM Schema**: `db` = Supabase + n8n (`public`) + **LiteLLM** (isolated schema `litellm`, non-superuser role `litellm_app` initialized by `litellm-db-init`); `postgres` (`postgres:17`) = Langfuse v4 only. Never confuse them during migrations/backups. Use `python manage_litellm.py backup` for the `litellm` schema.
- **Immutable Secrets**: Do not rotate `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `ENCRYPTION_KEY` (64 hex chars), `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `JWT_SECRET`/`ANON_KEY`/`SERVICE_ROLE_KEY`, `VAULT_ENC_KEY`/`SECRET_KEY_BASE`, `LITELLM_SALT_KEY` (encrypts provider keys in DB), `LITELLM_MASTER_KEY` (`sk-...`), or `LITELLM_DB_PASSWORD` after first boot. Never use `@`, `%`, `:`, or `/` in `POSTGRES_PASSWORD` or `LITELLM_DB_PASSWORD`. Never pass `LITELLM_MASTER_KEY` to `open-webui`, `n8n`, or `langflow` (use Virtual Keys instead).
- **Shared Redis**: `redis` (`valkey:8-alpine`) serves Langfuse, SearXNG (DB `/0`), and LiteLLM exact cache (DB `/1`) with empty auth (`REDIS_AUTH`). Update `REDIS_AUTH` and `searxng/settings-base.yml` together if enabling `--requirepass`. `manage_services.py` explicitly excludes `redis`, `caddy`, `db`, `litellm`, and `litellm-db-init`.
- **LiteLLM Supply-Chain Pinning**: Pin `ghcr.io/berriai/litellm` to an explicit release tag (and `@sha256:...` digest after pull/`cosign` verification) — never `:latest`. Keep `litellm` off `control-internal`.
- **Private-Only Control Plane**: `docker-socket-proxy` and `stack-control` live exclusively in `docker-compose.override.private.yml` on internal network `control-internal` and mount `caddy-addon/private-control.caddy` only in private mode. Never add them to `docker-compose.yml` or public overrides.
- **Container DNS**: Inside n8n, Open WebUI, and Langflow, use internal DNS names, never `localhost`.
- **Do Not Rename Services**: `Caddyfile`, `searxng/settings-base.yml`, `start_services.py`, and workflows hardcode service names.
- **Ollama GPU**: Never set `CUDA_VISIBLE_DEVICES=""` (hides all GPUs). Leave unset or pass indices.
- **Langflow Public Mode**: Set `LANGFLOW_AUTO_LOGIN=false`, `LANGFLOW_SUPERUSER`, `LANGFLOW_SUPERUSER_PASSWORD`, and `LANGFLOW_SECRET_KEY`.

## Codebase Map

Use the [`codebase-map`](.agents/skills/codebase-map/SKILL.md) skill to read, understand, and update this repository's persistent architecture map inside `docs/codebase-map/`.

### Reading the Repository

- When onboarding, answering architectural questions, or planning changes, start by reading `docs/codebase-map/INDEX.md` and the relevant documents (`01-tldr.md`, `02-system-architecture.md`, `03-dependency-graph.md`, `04-data-flows/`, `05-the-spine.md`, etc.) instead of rescanning the entire repository from scratch.
- If `docs/codebase-map/` does not exist yet, run `codebase-map init` before relying on it.
- Verify any critical assumption against the actual source implementation (implementation is the source of truth over docs).

### Updating the Repository Map

- After meaningful architectural, structural, or data-flow changes, update `docs/codebase-map/` using the `codebase-map` skill (`codebase-map update`).
- Follow the skill's rules:
  - `codebase-map init` — Build the complete map from scratch when `docs/codebase-map/` does not exist.
  - `codebase-map update` — Diff against the recorded commit in `docs/codebase-map/INDEX.md`, re-inspect only affected areas, preserve accurate content, and refresh `INDEX.md`.
  - `codebase-map explain <topic>` — Document a specific feature, domain, or module.
  - `codebase-map trace <flow>` — Trace a single user-facing flow end to end.
  - `codebase-map check` — Read-only check to report drift against the repository.
- Only create or modify files inside `docs/codebase-map/` when running `codebase-map`; do not modify application code.
