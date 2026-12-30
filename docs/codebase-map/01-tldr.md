# TL;DR — MyHub (`localai`)

## What it does

Bootstraps and manages a self-hosted AI and low-code stack under Docker Compose project `localai`: local inference (**Ollama**), centralized AI gateway (**Bifrost**), chat UI (**Open WebUI**), workflow/agent builders (**n8n**, **Langflow**), data/search stores (**Supabase**, **Qdrant**, **Neo4j**, **SearXNG**, shared **Valkey/Redis**), observability (**Langfuse v4**), and edge routing (**Caddy** + static **Dashboard**).

## Detected archetypes (CONFIRMED)

| Archetype | Evidence | Drives |
| :--- | :--- | :--- |
| **Infrastructure as Code** | `docker-compose.yml` (`include: ./supabase/docker/docker-compose.yml`), private/public overrides, `Caddyfile`, `bifrost/config.json`, `langfuse/clickhouse/*.xml` | Flows 2, 5 |
| **CLI tools** | `start_services.py` (`argparse`), `manage_services.py` (`status\|start\|stop\|sync\|serve`) | Flows 1, 3 |
| **Private HTTP API** | `manage_services.py:697-766` (`ThreadingHTTPServer` in `stack-control` via `docker-socket-proxy`) | Flow 3 |
| **Static frontend** | `dashboard/index.html`, `dashboard/app.js`, `dashboard/styles.css` (zero build step, works on `file://`) | Flow 4 |

## Entry points

- **Stack bootstrap**: `python start_services.py [--profile {cpu|gpu-nvidia|gpu-amd|none}] [--environment private|public] [--check] [--upgrade] [--update-supabase]` (`STACK_PROFILE` in `.env` is single source of truth)
- **Optional group CLI**: `python manage_services.py {status|metrics|start|stop|sync|serve}`
- **Web edge**: Caddy `http://localhost:8090` (private) or `https://<DASHBOARD_HOSTNAME>` (public), plus service ports on `127.0.0.1` in private mode.

## Primary data stores

| Store | Engine / Path | Used by |
| :--- | :--- | :--- |
| `db` (Supabase) | Postgres + pgvector (`supabase/docker/`) | Supabase stack, `n8n` (`public` schema) |
| `postgres` (`langfuse-postgres`) | `postgres:17` (`langfuse_postgres_data`) | `langfuse-web`, `langfuse-worker` |
| `clickhouse` (`langfuse-clickhouse`) | `clickhouse:26.8-alpine` (`langfuse_clickhouse_data`) | Langfuse v4 analytics (capped at `1536M`) |
| `minio` (`langfuse-minio`) | `pgsty/minio:latest` (`langfuse_minio_data`) | Langfuse v4 events/media/overflow (`> 2 MiB`) |
| `redis` | `valkey:8-alpine` (`valkey-data`) | Langfuse queues/cache + SearXNG (DB `/0`) |
| `bifrost_data` | SQLite (`config.db`, `logs.db`) | `bifrost` |
| `langflow` | SQLite (`/app/langflow/langflow.db`) | `langflow` |
| `qdrant_storage` / `./neo4j/data` / `open-webui` / `ollama_storage` | Qdrant / Neo4j / Open WebUI / Ollama volumes | Vector DB / Graph DB / Chat UI / Models |

## Default models & external services

- **Default Ollama models** (`docker-compose.yml:60,145-147`, `.env.example:259-260`): `DEFAULT_CHAT_MODEL=gemma4:e2b`, `DEFAULT_EMBEDDING_MODEL=bge-m3`.
- **External**: GitHub (`supabase/supabase.git` sparse clone), container registries (`docker.io`, `ghcr.io`), Ollama model registry, optional cloud LLM providers configured in Bifrost UI, Let's Encrypt / ZeroSSL (public mode).

## Main complexity areas

1. **Unified single-pass Compose startup** (`start_services.py`): writes a scoped `supabase/docker/.env` and starts `docker-compose.yml` (which `include:`s Supabase) with health-based `depends_on` (`db` → Supabase/`n8n`, `redis` → `searxng`/Langfuse, `bifrost` → `open-webui`).
2. **Private vs. public exposure**: private binds every port (including Caddy & Supabase `api-gw`/`supavisor`) strictly to `127.0.0.1` and adds `docker-socket-proxy` + `stack-control` on `control-internal`; public resets `api-gw` & `supavisor` ports and exposes only Caddy `:80/:443`.
3. **Optional-group lifecycle & live metrics**: `manage_services.py` controls 7 groups (`neo4j`, `langflow`, `qdrant`, `langfuse`, `open-webui`, `n8n`, `supabase-extras`) with staged health waits, startup reconciliation (`RECONCILE_ON_START=true`), and a read-only cached `GET /api/control/metrics` endpoint (status, CPU/RAM, detected Ollama profile, VRAM).

## If you remember only 5 things

1. **Always boot via `start_services.py`**; manual `docker compose` needs `-p localai -f docker-compose.yml -f docker-compose.override.{private|public}.yml`.
2. **Two separate Postgres instances + two SQLite stores**: `db` serves Supabase + n8n; `postgres` serves Langfuse v4 only; `bifrost` (`config.db`/`logs.db`) and `langflow` (`langflow.db`) use local SQLite volumes.
3. **Bifrost (`http://bifrost:4000/v1`) is the AI gateway**, pre-wired to Ollama (`http://ollama:11434`, wildcard `*`) with opt-in Langfuse v4 OTel (`bifrost/config.json:32-49`); Open WebUI defaults directly to Ollama (`gemma4:e2b`, `bge-m3`).
4. **Never expose the control plane publicly**: `docker-socket-proxy`, `stack-control`, and `private-control.caddy` exist solely in `docker-compose.override.private.yml`.
5. **Use internal container DNS inside containers** (`ollama:11434`, `bifrost:4000/v1`, `db:5432`, `kong:8000`, `qdrant:6333`, `langfuse-web:3000`) — never `localhost`.
