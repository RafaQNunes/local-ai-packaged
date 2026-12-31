# Local Ai Packaged Folders and Volumes Inventory

The stack uses two storage types:

- **Bind mount (host folder)**: a repository folder (`./...`) appears directly inside the container. You can browse and edit it from the host filesystem.
- **Named volume (Docker volume)**: stored inside the Docker Engine virtual disk (on Windows, under `docker-data/DockerDesktopWSL/disk`). Inspect via `docker exec` or `docker run -v`.

> **Note**: "Shared" means **mounted into more than one container**. Almost every volume in the stack is dedicated to a single container; there are **2** active persistent multi-container shares (`storage`, `functions`), plus `ollama_storage` (shared with the one-shot init container). Separately, `dashboard/state/` is currently also mounted inside `caddy` implicitly via `./dashboard:/srv/dashboard:ro` (see Section 1 & 4), and `./shared` is currently mounted only in `n8n`.

---

## 1. Host Folders (Bind Mounts)

### User Data, Databases, and Integrations

| Host folder | Container → internal path | Mode | Shared? | Observed contents | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| [`shared/`](../shared) | `n8n` → `/data/shared` | `rw` | No (`n8n` only) | **Empty** (0 files) | Intended for file exchange (`LocalFileTrigger` / `Read/Write File` nodes in n8n private mode). Gitignored. |
| [`n8n/backup/`](../n8n/backup) | `n8n` → `/backup` | `rw` | No | **Empty** | Target for workflow export/import (`n8n export:workflow --output=/backup`). `*.json` files are gitignored. |
| `neo4j/data/` | `localai-neo4j-1` → `/data` | `rw` | No | `databases/`, `transactions/`, `dbms/`, `server_id` (**~516 MB**) | Neo4j graph database. Nearly all of the ~516 MB is preallocated transaction logs under `transactions/{neo4j,system}/neostore.transaction.db.0` (2 × 256 MB + two 1 MB checkpoints). Do not edit while running. |
| `neo4j/logs/` | `localai-neo4j-1` → `/logs` | `rw` | No | `debug.log` (~4.1 MB), `neo4j.log` (~61 KB), `query.log`, `http.log`, `security.log` (0 B each) | Neo4j text logs (**~4.1 MB** total). |
| `neo4j/config/` / `neo4j/plugins/` | `localai-neo4j-1` → `/config`, `/plugins` | `rw` | No | Empty | Drop-in folders for custom `neo4j.conf` and plugins (APOC, GDS). |
| `supabase/docker/volumes/db/data/` | `supabase-db` → `/var/lib/postgresql/data` | `rw` (`:Z`) | No | Postgres 17 PGDATA (~96 MB) | **Primary database** (Supabase + n8n). Never edit manually. |
| `supabase/docker/volumes/storage/` | `supabase-storage`, `supabase-imgproxy` → `/var/lib/storage` | `rw` (`:z`) | **Yes** | `stub/` (empty) + `.gitkeep` | Supabase Storage binaries (buckets). `stub` = `GLOBAL_S3_BUCKET`. `imgproxy` reads the same files for thumbnails. |
| `supabase/docker/volumes/functions/` | `supabase-edge-functions` → `/home/deno/functions` (`rw,z`); `supabase-studio` → `/app/edge-functions` (`ro,z`) | `rw`/`ro` | **Yes** | `main/` (router), `hello/` (sample), `deno.jsonc` | Edge Functions source (Deno). Studio mounts it read-only for display. |
| `supabase/docker/volumes/snippets/` | `supabase-studio` → `/app/snippets` | `rw` (`:z`) | No | Empty (`.gitkeep` only) | SQL snippets saved in the Studio SQL Editor. |

### Configuration, Code, and Host Socket Mounted into Containers

| Folder / file | Container → internal path | Mode | Purpose |
| :--- | :--- | :--- | :--- |
| [`dashboard/`](../dashboard) | `caddy` → `/srv/dashboard` | `ro` | Static Dashboard site (`index.html`, `app.js`, `styles.css`), generated gitignored `config.json` served at `/config.json`, **and the `state/` subdirectory** (see row below). |
| [`dashboard/state/`](../dashboard/state) | `stack-control` → `/state` (`rw`); implicitly in `caddy` → `/srv/dashboard/state` (`ro`) | `rw`/`ro` | `services-state.json` (gitignored), advisory lock `.services-state.json.lock` (**currently tracked in Git**), and timestamped `services-state.json.corrupt.<timestamp>` backups if ever needed. **Warning**: `Caddyfile` has no `/state/*` block/deny rule, so Caddy's catch-all `file_server` still serves `/state/*` over HTTP. |
| [`manage_services.py`](../manage_services.py) | `stack-control` → `/app/manage_services.py` | `ro` | CLI and private authenticated HTTP control + metrics API. |
| [`Caddyfile`](../Caddyfile), [`caddy-addon/`](../caddy-addon) | `caddy` → `/etc/caddy/Caddyfile`, `/etc/caddy/addons` | `ro` | Reverse proxy routes and security headers; in `private` mode, `private-control.caddy` is bind-mounted over the inert `caddy-addon/dashboard-api/control.conf` placeholder (injecting `X-Control-Token`). |
| `bifrost/config.json` (from [`bifrost/config.base.json`](../bifrost/config.base.json)) | `bifrost` → `/app/data/config.json` | `ro` | Runtime config generated from tracked `bifrost/config.base.json` (`otel.enabled: false` by default). Listed in `.gitignore`, **but currently still tracked in Git** (needs `git rm --cached bifrost/config.json` so boots keep Git clean). Unmounted local files `datasheet.json` (~20 KB) and `model-parameters.json` (~41 KB) also sit in `bifrost/` (gitignored). |
| [`searxng/`](../searxng) | `searxng` → `/etc/searxng` | `rw` | `settings-base.yml` (tracked template) → `settings.yml` (generated with random secret, gitignored). |
| [`langfuse/clickhouse/`](../langfuse/clickhouse) | `langfuse-clickhouse` → `/etc/clickhouse-server/...` | `ro` | 3 XML files (`config.d/low-memory.xml`, `config.d/disable-logs.xml`, `users.d/low-memory-profile.xml`) for low-memory tuning and disabling noisy system logs. |
| `/var/run/docker.sock` (host socket) | `docker-socket-proxy` → `/var/run/docker.sock` | `ro` | **Private mode only** (`docker-compose.override.private.yml`). Isolated on internal network `control-internal` with only `CONTAINERS=1`, `POST=1`, `ALLOW_START=1`, `ALLOW_STOP=1` enabled. |
| `supabase/docker/volumes/db/*.sql` | `supabase-db` → `/docker-entrypoint-initdb.d/{init-scripts,migrations}/...` | `rw` (`:Z`) | **First-boot init scripts** (run only when PGDATA is empty): `init-scripts/` (`webhooks.sql`, `roles.sql`, `jwt.sql`) and `migrations/` (`_supabase.sql`, `realtime.sql`, `logs.sql`, `pooler.sql`, `privileges.sql`). |
| `supabase/docker/volumes/pooler/pooler.exs` | `supabase-pooler` → `/etc/pooler/pooler.exs` | `ro` (`:z`) | Creates the Supavisor tenant. |
| `supabase/docker/volumes/realtime/docker-entrypoint.sh` | `realtime-dev.supabase-realtime` → `/docker-entrypoint.sh` | `ro` (`:z`) | Custom Realtime entrypoint. |
| `supabase/docker/volumes/api/envoy/*` | `supabase-envoy` → `/etc/envoy/{envoy.yaml,cds.yaml,lds.template.yaml}`, `/docker-entrypoint.sh` | `ro` | 4 individual files mounted for Envoy gateway (aliases `kong` / `envoy`). `kong.yml` and `kong-entrypoint.sh` exist upstream but are unused by default. |
| `supabase/docker/volumes/logs/vector.yml`, `db/init/data.sql`, `proxy/*` | none | — | **Not mounted** in the current Compose setup (belong to optional upstream Supabase overrides). |

> **Ephemeral `tmpfs` mounts (private mode only)**: `docker-socket-proxy` mounts `/run` and `/tmp` as `tmpfs`; `stack-control` mounts `/tmp` as `tmpfs` (both run with `read_only: true` root filesystems).

---

## 2. Docker Volumes (Named Volumes)

All prefixed with `localai_`. Observed sizes from `docker system df -v` on `2026-12-30`.

| Volume | Container → internal path | Size | Shared? | Observed contents | Purpose |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `ollama_storage` | `ollama`, `ollama-pull-llama` → `/root/.ollama` | **83.8 GB** | **Yes** (server + init) | `models/` (6 models: `bge-m3` 1.2 GB, `gemma4:e2b` 4.6 GB, `gemma-4-12b Q8` 12 GB, `muse-glimmer-1.5:30b` 19 GB, `Qwen4-35B-A3B Q4` 36 GB, `gemma-4-E4B Q8` 9 GB); `id_ed25519` | Model weights. The init container only pulls the 2 defaults (`DEFAULT_CHAT_MODEL`, `DEFAULT_EMBEDDING_MODEL`). |
| `open-webui` | `open-webui` → `/app/backend/data` | 1.12 GB | No | `cache/` **1.1 GB** (embedding/whisper/tokenizer caches), `webui.db` 3.8 MB (users, chats, config), `vector_db/` 2.5 MB (internal Chroma), `uploads/` 728 KB, `workspace/` | Full Open WebUI state. |
| `langfuse_clickhouse_logs` | `langfuse-clickhouse` → `/var/log/clickhouse-server` | 133 MB | No | ClickHouse text logs | Safe to prune; does not affect traces. |
| `langfuse_postgres_data` | `langfuse-postgres` → `/var/lib/postgresql/data` | 68 MB | No | Langfuse Postgres 17 PGDATA | Langfuse projects, users, prompts, and API keys. |
| `bifrost_data` | `bifrost` → `/app/data` | 61 MB | No | `config.db` 39 MB (+WAL), `logs.db` 6 MB (+WAL), `logs/` | Gateway config (provider keys, virtual keys) and request logs. |
| `langflow` | `langflow` → `/app/langflow` | 13 MB | No | `langflow.db` (SQLite) + cache | Langflow flows, components, and variables. |
| `langfuse_minio_data` | `langfuse-minio` → `/data` | 1.7 MB | No | Bucket `langfuse/` (`events/`, `media/`, `exports/`) | Langfuse event payloads and media (overflow `> 2 MiB`). |
| `langfuse_clickhouse_data` | `langfuse-clickhouse` → `/var/lib/clickhouse` | 1.1 MB | No | Trace/observation tables | Nearly empty until Langfuse receives higher trace volume. |
| `deno-cache` | `supabase-edge-functions` → `/root/.cache/deno` | 527 KB | No | Deno module cache | Disposable. |
| `valkey-data` | `redis` → `/data` | 312 KB | No (volume), **service** shared by Langfuse & SearXNG | `dump.rdb` (snapshot every 30 s) | Langfuse queues and SearXNG cache (DB `/0`). |
| `db-config` | `supabase-db` → `/etc/postgresql-custom` | 18 KB | No | `pgsodium` root key | **Critical.** Without it, Supabase Vault secrets become unreadable. |
| `n8n_storage` | `n8n` → `/home/node/.n8n` | 2 KB | No | `config` (copy of encryption key), event logs, `nodes/` (community nodes), `storage/` | Workflows are **not** stored here; they live in Supabase Postgres (`db`). |
| `caddy-data` / `caddy-config` | `caddy` → `/data`, `/config` | ~2 KB | No | TLS certs (empty in `private` mode) and autosave | Relevant mainly in `public` mode. |
| `qdrant_storage` | `qdrant` → `/qdrant/storage` | 354 B | No | Empty (no collections yet) | Vector database storage. |
| 17 anonymous volumes (hash) | 1 used by `searxng` → `/var/cache/searxng`; 16 unused | 0 B | — | Empty | Leftovers from container recreations. |

---

## 3. Databases Inside Supabase Postgres (`supabase-db`)

| Database | Size | Purpose |
| :--- | ---: | :--- |
| `postgres` | 40 MB | Primary database: application tables, n8n, Auth, Storage, Realtime |
| `_supabase` | 7.8 MB | Internal: Supavisor (pooler) metadata |

Schemas inside `postgres` by table count:

| Schema | Tables | Owner / purpose |
| :--- | ---: | :--- |
| `public` | 212 | **n8n** (workflows, executions, credentials) + Studio/PostgREST tables (`PGRST_DB_SCHEMAS=public,graphql_public`). |
| `auth` | 27 | GoTrue (users, sessions, MFA). |
| `storage` | 12 | Bucket and object metadata (binaries live in `supabase/docker/volumes/storage`). |
| `realtime` / `_realtime` | 9 / 4 | Realtime channels and tenants. |
| `net`, `supabase_functions` | 2 / 2 | Database webhooks (`pg_net`). |
| `vault` | 1 | Encrypted secrets (key lives in `db-config`). |

---

## 4. Summary of Shared Mounts

```mermaid
flowchart LR
  shared["./shared"] --> n8n
  st["supabase/docker/volumes/storage"] --> storage[supabase-storage]
  st --> imgproxy[supabase-imgproxy]
  fn["supabase/docker/volumes/functions"] --> edge[supabase-edge-functions]
  fn -. ro .-> studio[supabase-studio]
  state["dashboard/state"] --> sc[stack-control]
  state -. "ro (via ./dashboard)" .-> caddy
  ol[("ollama_storage")] --> ollama
  ol --> pull[ollama-pull-llama]
```

1. `supabase/docker/volumes/storage`: `supabase-storage` + `supabase-imgproxy`
2. `supabase/docker/volumes/functions`: `supabase-edge-functions` (`rw`) + `supabase-studio` (`ro`)
3. `ollama_storage`: `ollama` + `ollama-pull-llama` (server + one-shot init)
4. `dashboard/state`: `stack-control` (`rw`) — currently also mounted `ro` inside `caddy` via `./dashboard:/srv/dashboard:ro` (no `/state/*` deny rule in `Caddyfile`)
5. `./shared`: currently **`n8n` only**, not shared in practice yet.

---

## 5. Observations & Cleanup Notes

- **Caddy still exposes `/state/*`**: `./dashboard:/srv/dashboard:ro` includes `dashboard/state/`, and `Caddyfile` has no `handle /state/*` block/deny rule. Block `/state/*` in `Caddyfile` (or mount only static assets) so `services-state.json` and lock/backup files are not served over HTTP.
- **Tracked runtime files**: `bifrost/config.json` (listed in `.gitignore`) and `dashboard/state/.services-state.json.lock` are still tracked in Git. Untrack both (`git rm --cached ...`) and ignore `.lock` files so normal boots keep `git status` clean.
- **Neo4j transaction logs**: ~514 MB of Neo4j's ~520 MB host footprint comes from two 256 MB preallocated transaction logs under `neo4j/data/transactions/` (whereas `neo4j/logs/` is only ~4.1 MB).
- **Orphaned `litellm` schema** (131 tables) inside Supabase Postgres (`db`). Plan removal (`DROP SCHEMA litellm CASCADE`) only after taking an explicit backup.
- **`public` has 212 tables**, which is larger than n8n typically creates; worth auditing for legacy tables.
- **`./shared` and `n8n/backup`** are empty: there are no exported n8n workflow backups outside Postgres yet.
- **`ollama_storage` uses ~83.8 GB**, with ~36 GB from a single model (`Qwen4-35B-A3B`).
- **16 unused anonymous volumes** (`0 B`) remain from earlier recreations (safe to inspect/prune when Docker is idle).
