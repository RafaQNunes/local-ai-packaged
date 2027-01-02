# Flow 1 — Stack Bootstrap (`start_services.py`)

Archetype strategy: **CLI tool** (command parsing → validation/prep → side effects). Diagram embedded below.

```mermaid
sequenceDiagram
  participant User
  participant Script as start_services.py
  participant FS as Host FS (.env, config/, data/, supabase/)
  participant Docker as Docker Compose (-p localai)
  participant Mgr as manage_services.py

  User->>Script: python start_services.py --profile P --environment E [flags]
  Script->>FS: validate_env_file() (.env, ENCRYPTION_KEY, POSTGRES_PASSWORD)
  Script->>FS: resolve_data_dir() + ensure_data_directories(check_only)
  alt --check
    Script->>FS: check_supabase_env_sync(), bifrost/searxng check_only, CLI/daemon checks
    Script-->>User: exit 0 or 1 (no mutations)
  else normal start
    Script->>FS: ensure_data_directories() + apply_bifrost_langfuse_config()
    Script->>FS: clone_supabase_repo() + fix_windows_line_endings() + scoped supabase/docker/.env
    Script->>FS: generate_dashboard_config() + generate_searxng_secret_key()
    opt --upgrade
      Script->>Docker: docker compose pull
    end
    Script->>Docker: docker compose down
    Script->>Docker: up -d --remove-orphans (unified docker-compose.yml + override.{private|public})
    Script->>Mgr: subprocess sync --updated-by start_services (timeout 30s)
    Script-->>User: print Dashboard URL
  end
```

## Trigger

Manual host invocation (`start_services.py`) with optional `--profile {cpu|gpu-nvidia|gpu-amd|none}` (defaults to `STACK_PROFILE` in `.env`), `--environment {private|public}` (default `private`), `--init-env`, `--check`, `--apply-langfuse` (plus `--dry-run`), `--upgrade`, `--update-supabase`.

## Path — CONFIRMED unless labelled

1. `main()` parses CLI args. If `--init-env`, creates `.env` (25 secrets + paired JWTs) and calls `ensure_data_directories(resolve_data_dir(...))`. If `--check`, delegates to `run_preflight_checks()` and returns without mutating files or containers.
2. `validate_env_file()` requires `.env`, enforces `ENCRYPTION_KEY` matches `^[0-9a-fA-F]{64}$`, rejects `@%:/` in `POSTGRES_PASSWORD` and empty `CUDA_VISIBLE_DEVICES=""`, warns on default secrets / legacy `BIFROST_LANGFUSE_AUTH` / invalid raw `BIFROST_LANGFUSE_*` or `LANGFLOW_LANGFUSE_*` key pairs / short `BIFROST_ENCRYPTION_KEY` / localhost `LANGFUSE_BASE_URL` (never printing secret values), and checks public-mode hardening (`LANGFLOW_AUTO_LOGIN`, `NEXTAUTH_URL`, `LETSENCRYPT_EMAIL`).
3. `resolve_data_dir()` reads `DATA_DIR` with Docker Compose precedence (**environment > `.env` > `./data`**), rejecting `~` tilde paths, enforcing `repo_root` containment for relative paths, and rejecting symlinks/junctions for all paths (including external absolute drives). `ensure_data_directories()` creates or checks `DATA_SUBDIRS` (`shared/{inbox,media,projects,vault}`, `shared/media/{input,output,workflows}`, 8 `shared/media/models/*` subfolders, `services/n8n/backup`, `state`, `runtime/{bifrost,searxng,dashboard}`).
4. `resolve_and_sync_stack_profile()` treats `.env` `STACK_PROFILE` as the single source of truth (auto-writes explicit `--profile` on empty `.env`, prompts interactively if omitted, confirms on conflict or cancels with exit `1`).
5. `apply_bifrost_langfuse_config()` validates raw Langfuse v4 keys, copies `config/bifrost/config.base.json` → `data/runtime/bifrost/config.json` if missing, toggles `plugins[name="otel"].enabled` (respecting `--dry-run`), and recreates only `bifrost` when `--apply-langfuse` is passed.
6. `clone_supabase_repo()` sparse-clones `supabase/supabase.git` (`docker/` cone, `master`) if `supabase/docker/docker-compose.yml` is absent (refusing to delete initialized PG data). Only runs `git pull` when `--update-supabase` is passed.
7. `fix_windows_line_endings()` converts CRLF→LF on `supabase/docker/volumes/pooler/pooler.exs` when `platform.system() == "Windows"`.
8. `check_supabase_env_sync()` warns on missing active Supabase keys; `prepare_supabase_env()` writes a **scoped** LF `supabase/docker/.env`.
9. `generate_dashboard_config()` atomically writes escaped JSON to `data/runtime/dashboard/config.json` (omitting `stack_profile` and commented/unset services in public mode).
10. `generate_searxng_secret_key()` copies `config/searxng/settings-base.yml` → `data/runtime/searxng/settings.yml` if missing, replaces `ultrasecretkey` with `secrets.token_hex(32)`, and warns if deprecated `redis:` appears.
11. If `--upgrade`, `pull_images()` pulls images; then `stop_existing_containers()` runs `down` and `start_local_ai()` runs unified `up -d --remove-orphans`.
12. `refresh_optional_services_state(environment=args.environment)` runs `manage_services.py sync --updated-by start_services` in `private` mode (and adds `--apply-desired` in `public` mode where `stack-control` does not run) with a `30s` timeout, then `main()` prints the Dashboard URL.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| Root env config | `.env` → scoped keys written to `supabase/docker/.env` | User / `prepare_supabase_env()` |
| Unified `data/` tree | `${DATA_DIR:-./data}/{shared,services,state,runtime}` | `ensure_data_directories()` |
| Supabase sparse clone | `./supabase/` | `clone_supabase_repo()` |
| Bifrost runtime config | `data/runtime/bifrost/config.json` (from `config/bifrost/config.base.json`) | `ensure_bifrost_config()` / `apply_bifrost_langfuse_config()` |
| Dashboard runtime config | `data/runtime/dashboard/config.json` | `generate_dashboard_config()` |
| SearXNG config & secret | `data/runtime/searxng/settings.yml` (from `config/searxng/settings-base.yml`) | `generate_searxng_secret_key()` |
| Optional services state | `data/state/services-state.json` | `manage_services.py sync` |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Missing `.env`, bad `ENCRYPTION_KEY`, or `@%:/` in `POSTGRES_PASSWORD` | `sys.exit(1)` in `validate_env_file()` (`81-103`) | Error message + exit 1 before any container changes |
| `git` or `docker` / compose command fails (`check=True`) | `subprocess.CalledProcessError` raised by `run_command()` (`29`) | Stack trace & non-zero exit |
| `pooler.exs` LF conversion error | Caught (`except Exception`, `201`) | Warning printed; boot continues |
| `config/searxng/settings-base.yml` missing or I/O error | Prints warning/error and returns | Warning; SearXNG may fail on boot |
| `manage_services.py sync` fails or exceeds `30s` | Caught (`OSError`, `TimeoutExpired`) or non-zero check (`531-539`) | Warning printed; boot still succeeds |
| Docker daemon stopped during `--check` | Prints warning only (`491-502`, does not set `hard_error`) | Preflight exits 0 with daemon warning |

## What is NOT in this flow

- In `private` mode, does **not** stop optional groups during boot (`refresh_optional_services_state(environment="private")` omits `--apply-desired`); `stack-control` reconciles them asynchronously via `RECONCILE_ON_START=true`. In `public` mode, `refresh_optional_services_state(environment="public")` passes `--apply-desired` directly so desired-off groups (such as `comfyui`) stay stopped.
- Does **not** validate external Bifrost cloud provider keys or pull external Bifrost models.

## Observations — CONFIRMED

- Single-pass Compose startup eliminates the previous `sleep(10)` race against `supabase-db` and prevents brief `0.0.0.0` exposure on `api-gw`/`supavisor` during private-mode boots.
- `start_services.py` no longer mutates `docker-compose.yml` in place (`searxng` runs Granian with permanent `cap_drop: [ALL]`).

## Where the trace stops

Stops at `docker compose up -d` handoff to Docker Engine and inside the `ollama-pull-llama-*` shell loop (`docker-compose.yml:60`).
