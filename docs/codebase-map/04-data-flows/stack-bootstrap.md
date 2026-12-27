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
    Script->>FS: clone_supabase_repo() + fix_windows_line_endings() + copy .env
    Script->>FS: generate_searxng_secret_key() + toggle cap_drop if first run
    opt --upgrade
      Script->>Docker: docker compose pull
    end
    Script->>Docker: docker compose down
    Script->>Docker: up -d (supabase/docker/docker-compose.yml [+ public.supabase])
    Script->>Script: sleep 10s
    Script->>Docker: up -d (docker-compose.yml + override.{private|public})
    Script->>Mgr: subprocess sync --updated-by start_services (timeout 30s)
    Script-->>User: print Dashboard URL
  end
```

## Trigger

Manual host invocation (`start_services.py:542-616`) with `--profile {cpu|gpu-nvidia|gpu-amd|none}` (default `cpu`), `--environment {private|public}` (default `private`), `--check`, `--upgrade`, `--update-supabase`.

## Path — CONFIRMED unless labelled

1. `main()` (`start_services.py:542-575`) parses CLI args. If `--check`, delegates to `run_preflight_checks()` (`450-512`) and returns without mutating files or containers.
2. `validate_env_file()` (`75-135`) requires `.env`, enforces `ENCRYPTION_KEY` matches `^[0-9a-fA-F]{64}$` (`88-94`), rejects `@%:/` in `POSTGRES_PASSWORD` (`96-103`), and prints warnings in `public` mode if `LANGFLOW_AUTO_LOGIN != false`, `NEXTAUTH_URL` starts with `http://localhost`, or `LETSENCRYPT_EMAIL` is missing/`internal` when hostnames are set (`105-135`).
3. `clone_supabase_repo()` (`138-172`) sparse-clones `supabase/supabase.git` (`docker/` cone, `master`) if `supabase/docker/docker-compose.yml` is absent (deleting incomplete `supabase/` dirs first). Only runs `git pull` when `--update-supabase` is passed.
4. `fix_windows_line_endings()` (`175-202`) converts CRLF→LF on `supabase/docker/volumes/pooler/pooler.exs` when `platform.system() == "Windows"`.
5. `check_supabase_env_sync()` (`205-230`) warns on keys present in `supabase/docker/.env.example` but missing in root `.env`; `prepare_supabase_env()` (`233-246`) copies `.env` → `supabase/docker/.env`.
6. `generate_searxng_secret_key()` (`316-366`) copies `searxng/settings-base.yml` → `searxng/settings.yml` if missing and replaces `ultrasecretkey` with `secrets.token_hex(32)`.
7. `check_and_fix_docker_compose_for_searxng()` (`369-447`) checks `searxng/uwsgi.ini`. If absent, comments out `cap_drop: - ALL` inside the `searxng:` block of `docker-compose.yml`; once present, uncomments it.
8. If `--upgrade`, `pull_images()` (`249-264`) runs `docker compose -p localai [--profile P] -f docker-compose.yml -f override.{private|public}.yml pull`.
9. `stop_existing_containers()` (`267-282`) runs `down` on the unified `localai` project.
10. `start_supabase()` (`285-295`) runs `up -d` on `supabase/docker/docker-compose.yml` (adding `docker-compose.override.public.supabase.yml` in `public` mode), then `main()` sleeps `10` seconds (`597`).
11. `start_local_ai()` (`298-313`) runs `up -d` on `docker-compose.yml` + private/public override. When profile is not `none`, `ollama-pull-llama-*` (`docker-compose.yml:52-60`) waits for `ollama:11434` and pulls `DEFAULT_CHAT_MODEL` (`gemma4:e2b`) and `DEFAULT_EMBEDDING_MODEL` (`bge-m3`).
12. `refresh_optional_services_state()` (`515-539`) runs `manage_services.py sync --updated-by start_services` with a `30s` timeout (`531`), then `main()` prints the Dashboard URL (`604-616`).

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| Root env config | `.env` → copied to `supabase/docker/.env` | User / `prepare_supabase_env()` |
| Supabase sparse clone | `./supabase/` | `clone_supabase_repo()` |
| SearXNG config & secret | `searxng/settings.yml` | `generate_searxng_secret_key()` |
| SearXNG `cap_drop` lines | `docker-compose.yml` (in-place edit) | `check_and_fix_docker_compose_for_searxng()` |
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
- Does **not** validate Bifrost env vars (`BIFROST_ENCRYPTION_KEY`, `BIFROST_LANGFUSE_AUTH`) or pull external Bifrost models.

## Observations — INFERRED, not verified at runtime

- Fixed `time.sleep(10)` (`start_services.py:597`) assumes Supabase Postgres is ready within 10s; cold starts may race `n8n` DB connection until Docker restart policy recovers it.
- In-place regex mutation of `docker-compose.yml` (`369-447`) dirties `git status` on first run until a second run restores `cap_drop`.

## Where the trace stops

Stops at `docker compose up -d` handoff to Docker Engine and inside the `ollama-pull-llama-*` shell loop (`docker-compose.yml:60`).
