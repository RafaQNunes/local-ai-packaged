# Flow 1 — Stack Bootstrap (`start_services.py`)

Archetype strategy: **CLI tool** (command parsing → validation/prep → side effects). Diagram embedded below.

```mermaid
sequenceDiagram
  participant User
  participant Script as start_services.py
  participant FS as Host FS (.env, supabase/, searxng/, compose)
  participant Docker as Docker Compose (-p localai)
  participant Mgr as manage_services.py

  User->>Script: python start_services.py --profile P --environment E [flags]
  Script->>FS: validate_env_file() (.env, ENCRYPTION_KEY, POSTGRES_PASSWORD)
  alt --check
    Script->>FS: check_supabase_env_sync(), SearXNG check_only, CLI/daemon checks
    Script-->>User: exit 0 or 1 (no mutations)
  else normal start
    Script->>FS: clone_supabase_repo() + fix_windows_line_endings() + scoped supabase/docker/.env
    Script->>FS: generate_searxng_secret_key()
    opt --upgrade
      Script->>Docker: docker compose pull
    end
    Script->>Docker: docker compose down
    Script->>Docker: up -d (unified docker-compose.yml + override.{private|public})
    Script->>Mgr: subprocess sync --updated-by start_services (timeout 30s)
    Script-->>User: print Dashboard URL
  end
```

## Trigger

Manual host invocation (`start_services.py`) with optional `--profile {cpu|gpu-nvidia|gpu-amd|none}` (defaults to `STACK_PROFILE` in `.env`), `--environment {private|public}` (default `private`), `--init-env`, `--check`, `--apply-langfuse` (plus `--dry-run`), `--upgrade`, `--update-supabase`.

## Path — CONFIRMED unless labelled

1. `main()` (`start_services.py:542-575`) parses CLI args. If `--check`, delegates to `run_preflight_checks()` (`450-512`) and returns without mutating files or containers.
2. `validate_env_file()` requires `.env`, enforces `ENCRYPTION_KEY` matches `^[0-9a-fA-F]{64}$`, rejects `@%:/` in `POSTGRES_PASSWORD` and empty `CUDA_VISIBLE_DEVICES=""`, warns on default secrets / legacy `BIFROST_LANGFUSE_AUTH` / invalid raw `BIFROST_LANGFUSE_*` or `LANGFLOW_LANGFUSE_*` key pairs / short `BIFROST_ENCRYPTION_KEY` / localhost `LANGFUSE_BASE_URL` (never printing secret values), and checks public-mode hardening (`LANGFLOW_AUTO_LOGIN`, `NEXTAUTH_URL`, `LETSENCRYPT_EMAIL`). During `--check`, also warns if `bifrost/config.json` `otel.enabled` is out of sync with `.env`.
2b. `resolve_and_sync_stack_profile()` treats `.env` `STACK_PROFILE` as the single source of truth:
   - Missing/empty + `--profile X`: saves `STACK_PROFILE=X` automatically without prompting (read-only in `--check`).
   - Missing/empty + no `--profile`: prompts interactively to choose one of `cpu|gpu-nvidia|gpu-amd|none` and saves it (exits `1` if non-TTY; warns in `--check`).
   - Existing `A` + conflicting `--profile B`: asks confirmation `[y/N]`; declining (or non-TTY) cancels the entire run (exit `1`) without editing `.env`; confirming updates `.env` atomically via `set_env_value()`.
3. When `--apply-langfuse` is passed, `apply_bifrost_langfuse_config()` validates raw Langfuse v4 keys (`BIFROST_LANGFUSE_PUBLIC_KEY` / `BIFROST_LANGFUSE_SECRET_KEY`), toggles `plugins[name="otel"].enabled` in `bifrost/config.json` (respecting `--dry-run`), and recreates only `bifrost` (`up -d --no-deps --force-recreate bifrost`) when Docker and the container exist. Normal startup also calls `apply_bifrost_langfuse_config(..., recreate_container=False)` before `start_local_ai()`.
3. `clone_supabase_repo()` sparse-clones `supabase/supabase.git` (`docker/` cone, `master`) if `supabase/docker/docker-compose.yml` is absent (deleting incomplete `supabase/` dirs first). Only runs `git pull` when `--update-supabase` is passed.
4. `fix_windows_line_endings()` converts CRLF→LF on `supabase/docker/volumes/pooler/pooler.exs` when `platform.system() == "Windows"`.
5. `check_supabase_env_sync()` warns on active keys in `supabase/docker/.env.example` missing from root `.env` (ignoring optional-override-only keys `CERTBOT_EMAIL`, `COMPOSE_FILE`, `MINIO_ROOT_USER`, `PROXY_DOMAIN`); `prepare_supabase_env()` writes a **scoped** `supabase/docker/.env` containing only Supabase-referenced keys (no comments or non-Supabase secrets).
6. `generate_searxng_secret_key()` copies `searxng/settings-base.yml` → `searxng/settings.yml` if missing, replaces `ultrasecretkey` with `secrets.token_hex(32)`, and warns if `settings.yml` still uses deprecated `redis:` instead of `valkey:`.
7. If `--upgrade`, `pull_images()` runs `docker compose -p localai [--profile P] -f docker-compose.yml -f override.{private|public}.yml pull`.
8. `stop_existing_containers()` runs `down` on the unified `localai` project.
9. `start_local_ai()` runs a single unified `up -d` on `docker-compose.yml` + private/public override; Compose enforces `depends_on: service_healthy` (`db` → Supabase/`n8n`, `redis` → `searxng`/Langfuse, `bifrost` → `open-webui`) and applies loopback/public port overrides from first bind.
10. `refresh_optional_services_state()` runs `manage_services.py sync --updated-by start_services` with a `30s` timeout, then `main()` prints the Dashboard URL.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| Root env config | `.env` → scoped keys written to `supabase/docker/.env` | User / `prepare_supabase_env()` |
| Supabase sparse clone | `./supabase/` | `clone_supabase_repo()` |
| SearXNG config & secret | `searxng/settings.yml` (`valkey.url`) | `generate_searxng_secret_key()` |
| Optional services state | `dashboard/state/services-state.json` | `manage_services.py sync` |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Missing `.env`, bad `ENCRYPTION_KEY`, or `@%:/` in `POSTGRES_PASSWORD` | `sys.exit(1)` in `validate_env_file()` (`81-103`) | Error message + exit 1 before any container changes |
| `git` or `docker` / compose command fails (`check=True`) | `subprocess.CalledProcessError` raised by `run_command()` (`29`) | Stack trace & non-zero exit |
| `pooler.exs` LF conversion error | Caught (`except Exception`, `201`) | Warning printed; boot continues |
| `searxng/settings-base.yml` missing or I/O error | Prints warning/error and returns (`329,343,365`) | Warning; SearXNG may fail on boot |
| `manage_services.py sync` fails or exceeds `30s` | Caught (`OSError`, `TimeoutExpired`) or non-zero check (`531-539`) | Warning printed; boot still succeeds |
| Docker daemon stopped during `--check` | Prints warning only (`491-502`, does not set `hard_error`) | Preflight exits 0 with daemon warning |

## What is NOT in this flow

- Does **not** stop optional groups during boot (`refresh_optional_services_state()` is read-only `sync`, without `--apply-desired`); in private mode, `stack-control` reconciles them asynchronously via `RECONCILE_ON_START=true`.
- Does **not** validate external Bifrost cloud provider keys or pull external Bifrost models.

## Observations — CONFIRMED

- Single-pass Compose startup eliminates the previous `sleep(10)` race against `supabase-db` and prevents brief `0.0.0.0` exposure on `api-gw`/`supavisor` during private-mode boots.
- `start_services.py` no longer mutates `docker-compose.yml` in place (`searxng` runs Granian with permanent `cap_drop: [ALL]`).

## Where the trace stops

Stops at `docker compose up -d` handoff to Docker Engine and inside the `ollama-pull-llama-*` shell loop (`docker-compose.yml:60`).
