# Flow 5 — LiteLLM Gateway & Key Management

Archetype strategy: Infrastructure as Code (resource/secret dependencies and blast radius) combined with CLI tool (`manage_litellm.py` command execution -> Docker exec -> gitignored artifacts). Diagram embedded below.

```mermaid
sequenceDiagram
    participant Op as Operator
    participant Start as start_services.py
    participant Init as litellm-db-init
    participant DB as supabase-db (postgres)
    participant LLM as litellm (:4000)
    participant Redis as redis (Valkey db=1)
    participant Ollama as ollama (:11434)
    participant CLI as manage_litellm.py

    Op->>Start: python start_services.py --profile gpu-nvidia
    Start->>Start: validate_env_file() + fix_windows_line_endings()
    Start->>DB: start Supabase stack (stage 1)
    Start->>Init: start litellm-db-init (depends_on db healthy)
    Init->>DB: CREATE/ALTER ROLE litellm_app + SCHEMA litellm + REVOKE cross-access
    DB-->>Init: exit 0
    Start->>LLM: start litellm (depends_on init completed + redis healthy)
    LLM->>DB: Prisma migrate on ?schema=litellm (STORE_MODEL_IN_DB=True)
    Op->>LLM: Register provider keys & issue Virtual Keys via /ui
    LLM->>DB: Encrypt provider secrets with LITELLM_SALT_KEY
    Op->>LLM: Request via Open WebUI / n8n / Langflow (Virtual Key)
    LLM->>Redis: Exact cache lookup/store (db=1)
    LLM->>Ollama: Wildcard route ollama_chat/* or ollama/*
    Op->>CLI: backup / restore / export-keys
    CLI->>DB: pg_dump or SELECT JSON (PGPASSWORD via env)
    opt --include-secrets
        CLI->>LLM: docker exec decrypt_value_helper
    end
```

## Trigger

1. **Stack boot**: `python start_services.py --profile <profile>` validates `.env`, normalizes LF endings on `litellm/init-db.sh`, starts `supabase-db`, runs `litellm-db-init` once, and boots `litellm`.
2. **Runtime requests**: `open-webui` (via `OPENAI_API_BASE_URL=http://litellm:4000/v1` + `OPEN_WEBUI_LITELLM_KEY`), `n8n`, `langflow`, or the operator accessing `http://localhost:4000/ui` in private mode.
3. **Backup, restore, or export**: operator runs `python manage_litellm.py {backup,restore,export-keys}`.

## Path — CONFIRMED

1. `validate_env_file()` in `start_services.py:105-162` enforces non-placeholder `LITELLM_MASTER_KEY` (`sk-` prefix), `LITELLM_SALT_KEY` (`>= 32` chars), and URI-safe `LITELLM_DB_PASSWORD` (rejecting `@`, `%`, `:`, `/`). In `--environment public`, it warns when `LITELLM_HOSTNAME` is set with an empty or placeholder `LITELLM_UI_PASSWORD` and includes `LITELLM_HOSTNAME` in the `LETSENCRYPT_EMAIL` check.
2. `fix_windows_line_endings()` in `start_services.py` converts CRLF to LF for both `supabase/docker/volumes/pooler/pooler.exs` and `litellm/init-db.sh` on Windows before bind-mounting.
3. `litellm-db-init` (`docker-compose.yml:105-120`) executes `litellm/init-db.sh` using `psql -v litellm_pass=...` and `SELECT CASE ... format(...) \gexec` to idempotently create or update `litellm_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT LOGIN`), create schema `litellm` owned by `litellm_app`, set `search_path TO litellm`, revoke `litellm` from `PUBLIC`/`anon`/`authenticated`/`service_role`, and revoke `public`/`auth`/`storage`/`realtime`/`_realtime`/`vault` from `litellm_app`.
4. `litellm` (`docker-compose.yml:122-164`) starts pinned to `ghcr.io/berriai/litellm:v1.115.1` (`nonroot` UID `65532`, `cap_drop: [ALL]`, `no-new-privileges:true`, `1.0` CPU / `1G` RAM limit) after `litellm-db-init` succeeds and `redis` reports `healthy`. It runs with `DATABASE_URL=postgresql://litellm_app:...@db:5432/postgres?schema=litellm`, `STORE_MODEL_IN_DB=True`, and `litellm/config.yaml` mounted read-only.
5. `litellm/config.yaml` configures wildcard routes `ollama_chat/*` and `ollama/*` against `http://ollama:11434`, `store_model_in_db: true`, `allow_requests_on_db_unavailable: false`, `router_settings` (`num_retries: 2`, `cooldown_time: 60`), and exact Redis caching on `redis:6379`, `db: 1` (leaving `db: 0` for SearXNG).
6. `docker-compose.override.private.yml` binds `127.0.0.1:4000:4000` without attaching `litellm` to `control-internal`. `Caddyfile:11` exposes `"litellm":"{$LITELLM_HOSTNAME}"` in `/config.json`, while the `{$LITELLM_HOSTNAME}` reverse-proxy block (`Caddyfile:50-54`) stays commented out by default.
7. `manage_services.py:115-117` includes `litellm` and `litellm-db-init` in `EXCLUDED_SHARED_CONTAINERS` so optional-group actions can never stop the gateway.
8. `manage_litellm.py` executes:
   - `backup`: `docker exec -e PGPASSWORD supabase-db pg_dump --schema=litellm --no-owner --no-privileges --clean --if-exists` -> `litellm/backups/litellm-schema-<UTC>.sql`.
   - `restore`: validates resolved input file, requires `--confirm` (unless `--dry-run`), and pipes SQL into `docker exec -i -e PGPASSWORD supabase-db psql -v ON_ERROR_STOP=1`.
   - `export-keys`: queries `LiteLLM_ProxyModelTable`, `LiteLLM_CredentialsTable`, and `LiteLLM_VerificationToken` as JSON; masks secret-like fields by default (`***REDACTED***`) or invokes `decrypt_value_helper` inside `litellm` when `--include-secrets` is passed; writes JSON or stdlib-serialized YAML to `litellm/exports/litellm-keys-<UTC>.<ext>`.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| Provider API keys & model configs (encrypted) | `supabase-db` (`litellm."LiteLLM_ProxyModelTable"`, `litellm."LiteLLM_CredentialsTable"`) | LiteLLM Admin UI / API |
| Virtual Keys (SHA-256 hash) & budgets/spend | `supabase-db` (`litellm."LiteLLM_VerificationToken"`, spend tables) | LiteLLM Admin UI / API & request path |
| Exact response cache entries | `redis` (Valkey DB `/1`) | `litellm` |
| Static wildcard & router config | `litellm/config.yaml` (ro mount) | Operator / repo |
| Schema SQL dumps | `litellm/backups/*.sql` (gitignored) | `manage_litellm.py backup` |
| Key/metadata exports | `litellm/exports/*.{json,yaml}` (gitignored) | `manage_litellm.py export-keys` |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Missing/placeholder/invalid LiteLLM secrets in `.env` | `validate_env_file()` exits with code `1` | Clear error message and generation hint before containers start |
| `LITELLM_HOSTNAME` set in `public` mode with weak/empty `LITELLM_UI_PASSWORD` | Prints warning (does not abort) | Console warning during bootstrap/preflight |
| `litellm-db-init` missing `POSTGRES_PASSWORD` or `LITELLM_DB_PASSWORD` | Exits `1` (`set -eu`); `litellm` never starts (`service_completed_successfully`) | `litellm-db-init` exited `1`, `litellm` blocked |
| `manage_litellm.py restore` without `--confirm` | Raises `LiteLLMToolError` and returns exit `1` | Prompt to pass `--confirm` or `--dry-run` |
| `decrypt_value_helper` cannot locate function or fails on a field | Raises `RuntimeError` if function missing; per-field failures keep the original value unchanged | Error exit on missing helper; unencrypted/undecryptable strings remain as-is |
| Attempt to stop `litellm` via `manage_services.py` or `/api/control/*` | Rejected by `EXCLUDED_SHARED_CONTAINERS` whitelist | `ControlError` / HTTP `400` |

## What is NOT in this flow

- **Optional Langfuse v4 callback (`langfuse_otel`)**: `docker-compose.yml` wires `LANGFUSE_OTEL_HOST=http://langfuse-web:3000`, `LITELLM_OTEL_V2=true`, `LITELLM_OTEL_LANGFUSE_SPAN_SCOPE=llm_only`, and optional `LITELLM_LANGFUSE_PUBLIC_KEY` / `LITELLM_LANGFUSE_SECRET_KEY`. `callbacks: ["langfuse_otel"]` stays commented in `litellm/config.yaml` until Langfuse v4 project keys are created (see `docs/langfuse-v4-observability.md`).
- **Automatic digest pinning**: `docker-compose.yml:125` pins tag `v1.115.1` with a comment instructing the operator to append `@sha256:...` after pulling and verifying `cosign`.
- **Automatic Virtual Key provisioning**: `OPEN_WEBUI_LITELLM_KEY` starts blank in `.env.example`; the operator creates a Virtual Key in `http://localhost:4000/ui` and pastes it into `.env`.

## Observations — INFERRED, not verified at runtime

- `n8n` still connects to `supabase-db` as superuser `postgres` (`docker-compose.yml:21-25`). While `LITELLM_SALT_KEY` protects confidentiality of provider API keys stored in `litellm`, a compromised superuser workflow in `n8n` could still modify or drop tables in the `litellm` schema.
- `docker-compose.override.public.yml` currently references an `analytics` service absent from the upstream sparse-cloned `supabase/docker/docker-compose.yml` (pre-existing repo issue outside this integration, surfaced by `docker compose config`).

## Where the trace stops

Runtime verification against a live `supabase-db` / `litellm` container was not executed during this session because `.env` does not yet contain the new LiteLLM secrets and the operator must pull/verify the image first.
