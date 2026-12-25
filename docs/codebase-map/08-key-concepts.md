# Key Concepts

## 1. Dual Postgres + Embedded SQLite
- **`db`**: Supabase Postgres, also used as `n8n`'s database (`DB_TYPE=postgresdb`, `DB_POSTGRESDB_HOST=db`, `DB_POSTGRESDB_DATABASE=postgres`, `docker-compose.yml:21-25`).
- **`postgres`**: Dedicated `postgres:${POSTGRES_VERSION:-17}` container for Langfuse v3 only (`docker-compose.yml:334-350`), mapped to `127.0.0.1:5433` in private mode (`docker-compose.override.private.yml:47-49`).
- **Langflow SQLite**: `langflow` stores state in `/app/langflow/langflow.db` (`docker-compose.yml:72`), not in either Postgres container.

## 2. Immutable Secrets & URI-Safe `POSTGRES_PASSWORD`
- `ENCRYPTION_KEY` must match `^[0-9a-fA-F]{64}$` (`start_services.py:87-94`).
- `POSTGRES_PASSWORD` must not contain `@`, `%`, `:`, or `/` because it is interpolated raw into `DATABASE_URL` URIs (`docker-compose.yml:203`, `start_services.py:96-102`).
- Secrets (`POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `ENCRYPTION_KEY`, `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `JWT_SECRET`, `ANON_KEY`, `SERVICE_ROLE_KEY`, `VAULT_ENC_KEY`, `SECRET_KEY_BASE`) must not be rotated after first boot (`AGENTS.md`).

## 3. Shared Redis / Valkey (Unauthenticated)
- `redis` (`docker.io/valkey/valkey:8-alpine`, `docker-compose.yml:352-376`) serves both Langfuse v3 (`REDIS_AUTH` empty by default, line `242`) and SearXNG (`redis://redis:6379/0`, `searxng/settings-base.yml:10-11`). Enabling `--requirepass` requires updating both. `manage_services.py` explicitly excludes `redis` (along with `caddy` and `db`) from optional group stop/start control.

## 4. Internal Docker DNS
- Services communicate inside the `localai` network using Compose service names (`http://ollama:11434`, `http://kong:8000`, `http://n8n:5678`, `http://qdrant:6333`, `http://langfuse-web:3000`, `db:5432`), never `localhost`.

## 5. Private vs. Public Environments
- `private` (default): `docker-compose.override.private.yml` exposes service ports on `127.0.0.1` (`DASHBOARD_PORT` defaults to `8090`), adds `docker-socket-proxy` and `stack-control` on internal network `control-internal`, and mounts `caddy-addon/private-control.caddy` for `/api/control/*`.
- `public`: `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` apply `ports: !reset null` to `analytics`, `kong`, and `supavisor`; no control-plane containers or `/api/control/*` route exist. `start_services.py` warns (does not fail) on unsafe `LANGFLOW_AUTO_LOGIN`, `NEXTAUTH_URL`, or `LETSENCRYPT_EMAIL`.

## 6. Independent Optional Service Control
- `manage_services.py` manages four memory-intensive optional groups (`neo4j`, `langflow`, `qdrant`, `langfuse`) plus `all` without modifying `docker-compose.yml` or `.env`.
- `langfuse` uses staged startup (stage 1: `langfuse-postgres`, `langfuse-clickhouse`, `langfuse-minio` -> wait up to `90` s for `healthy` -> stage 2: `langfuse-web`, `langfuse-worker`) and reverse-order shutdown (`15` s timeout).
- State is persisted atomically in `dashboard/state/services-state.json` (gitignored) with both `desired` and live Docker `status`. In private mode, `docker-compose.override.private.yml` overrides `restart: unless-stopped` on `neo4j`, `langfuse-web`, `langfuse-worker`, `clickhouse`, and `minio`, and `stack-control` enables `RECONCILE_ON_START=true` to guarantee Docker restarts match the saved configuration.

## 7. `NODES_EXCLUDE=[]` Security Trade-off
- `docker-compose.yml:32` sets `NODES_EXCLUDE=[]` in `x-n8n` to re-enable `LocalFileTrigger` and `ExecuteCommand` nodes (disabled by default in n8n v2+) so workflows can interact with `/data/shared` (`docker-compose.yml:113`).

## 8. Known Doc-vs-Code Conflicts
| Topic | Documentation claim | Actual implementation |
| :--- | :--- | :--- |
| Default Ollama models | `README.md:332-334`: `qwen2.5:7b-instruct-q4_K_M`, `nomic-embed-text` | `docker-compose.yml:59`: `gemma4:e2b`, `bge-m3` |
| Default Dashboard port | `.env.example:19`: `http://localhost` (port `80`) | `docker-compose.override.private.yml:4`, `docker-compose.yml:159,167`, `README.md:53`: `8090` |
| Caddy ports `:8001`–`:8008` | `.env.example:20,100`: Caddy listens locally on `:8001`–`:8008` | Default site labels exist (`docker-compose.yml:168-175`), but host ports `8001`–`8008` are not published |
| `public` mode "all ports closed" | `README.md:273,296`: only `80` and `443` exposed | Override resets only `analytics`, `kong`, `supavisor`; other services rely on base `expose:` (upstream Supabase compose unverified) |

## Follow one real request

**Operator checks stack health from the browser (private mode):**

```text
Browser opens http://localhost:8090/
-> docker-compose.override.private.yml (127.0.0.1:8090 -> caddy:8090)
-> Caddyfile:7-17 ({$DASHBOARD_HOSTNAME} -> /srv/dashboard/index.html)
-> dashboard/index.html loads styles.css & app.js
-> dashboard/app.js:681 init() -> loadConfig() -> GET /config.json (1500 ms timeout)
-> Caddyfile:8-12 returns 9 interpolated .env hostnames (no-store)
-> dashboard/app.js:700-701 selects "local" mode (no public hostnames)
-> renderServices() renders 10 cards from SERVICE_GROUPS
-> User clicks "Check Status" -> checkAllStatuses()
-> Promise.all(probeUrl(target.probeUrl, 2200)) with mode: "no-cors"
-> Status chips update to "Reachable" or "Unreachable"
```
