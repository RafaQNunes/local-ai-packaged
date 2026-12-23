# Flow 1 — Stack Bootstrap & Upgrade (`start_services.py`)

Archetype strategy: CLI tool + Infrastructure as Code (command parsing → validation/mutation → Docker Compose orchestration). Diagram: embedded below.

```mermaid
sequenceDiagram
    participant User
    participant CLI as start_services.py
    participant FS as Local Files (.env, searxng/, docker-compose.yml)
    participant Git as GitHub (supabase/supabase)
    participant Docker as Docker Compose (-p localai)

    User->>CLI: python start_services.py --profile gpu-nvidia [--check|--upgrade|--update-supabase]
    CLI->>FS: validate_env_file() (.env exists, ENCRYPTION_KEY=64 hex, POSTGRES_PASSWORD)
    alt --check
        CLI->>FS: check_supabase_env_sync(), generate_searxng_secret_key(check_only=True)
        CLI->>Docker: docker compose version / docker info
        CLI-->>User: Print report & exit
    else normal / --upgrade
        CLI->>Git: clone_supabase_repo() (sparse checkout docker/ if missing; pull only with --update-supabase)
        CLI->>FS: fix_windows_line_endings() (pooler.exs CRLF -> LF)
        CLI->>FS: check_supabase_env_sync() & prepare_supabase_env() (.env -> supabase/docker/.env)
        CLI->>FS: generate_searxng_secret_key() & check_and_fix_docker_compose_for_searxng()
        opt --upgrade
            CLI->>Docker: compose pull
        end
        CLI->>Docker: compose down
        CLI->>Docker: start_supabase() (up -d)
        Note over CLI: time.sleep(10)
        CLI->>Docker: start_local_ai() (up -d with --profile and override file)
        CLI-->>User: Print Dashboard URL
    end
```

## Trigger
Invoked directly by the operator from the repository root (`python start_services.py ...`). Default arguments are `--profile cpu` and `--environment private` (`start_services.py:515-525`).

## Path — [CONFIRMED unless labelled]
1. `main()` parses `--profile` (`cpu`, `gpu-nvidia`, `gpu-amd`, `none`), `--environment` (`private`, `public`), `--update-supabase`, `--upgrade`, and `--check` (`start_services.py:514-542`).
2. If `--check` is set, `run_preflight_checks()` runs read-only checks and returns without modifying files or starting containers (`start_services.py:544-546`, `439-511`).
3. `validate_env_file()` verifies root `.env` exists, `ENCRYPTION_KEY` matches `^[0-9a-fA-F]{64}$`, and `POSTGRES_PASSWORD` contains none of `@`, `%`, `:`, `/` (`start_services.py:72-99`). In `public` mode it also warns on `LANGFLOW_AUTO_LOGIN != false`, localhost `NEXTAUTH_URL`, and missing `LETSENCRYPT_EMAIL` (`start_services.py:101-130`).
4. `clone_supabase_repo()` sparse-clones `docker/` from `https://github.com/supabase/supabase.git` if `supabase/docker/docker-compose.yml` is missing; if it exists, pulls only when `--update-supabase` is passed (`start_services.py:133-166`).
5. `fix_windows_line_endings()` converts CRLF to LF in `supabase/docker/volumes/pooler/pooler.exs` on Windows (`start_services.py:169-192`).
6. `check_supabase_env_sync()` diffs active keys in `supabase/docker/.env.example` against root `.env` and warns on missing keys (`start_services.py:195-213`).
7. `prepare_supabase_env()` copies root `.env` to `supabase/docker/.env` (`start_services.py:216-227`).
8. `generate_searxng_secret_key()` copies `searxng/settings-base.yml` to `searxng/settings.yml` if missing and replaces `"ultrasecretkey"` with `secrets.token_hex(32)` (`start_services.py:303-359`).
9. `check_and_fix_docker_compose_for_searxng()` inspects `searxng/uwsgi.ini`; if missing, comments out `cap_drop: - ALL` inside the `searxng` service block; once present, re-enables it (`start_services.py:362-436`).
10. If `--upgrade` is set, `pull_images()` runs `docker compose -p localai ... pull` (`start_services.py:230-244`, `557-558`).
11. `stop_existing_containers()` runs `docker compose -p localai ... down` (`start_services.py:247-261`, `560`).
12. `start_supabase()` starts `supabase/docker/docker-compose.yml` (plus `docker-compose.override.public.supabase.yml` in public mode), sleeps `10` seconds, then `start_local_ai()` starts `docker-compose.yml` with the chosen profile and override (`start_services.py:264-300`, `562-569`).
13. Prints the resolved Dashboard URL (`https://<DASHBOARD_HOSTNAME>` in public mode or `http://localhost:<DASHBOARD_PORT>` in private mode, defaulting to `8090`) (`start_services.py:571-581`).

## Data touched
| value | where it is stored | which flow writes it |
| :--- | :--- | :--- |
| Root env secrets | `.env` | User (copied from `.env.example`) |
| Supabase env copy | `supabase/docker/.env` | `prepare_supabase_env()` |
| SearXNG config & key | `searxng/settings.yml` | `generate_searxng_secret_key()` |
| SearXNG `cap_drop` state | `docker-compose.yml` | `check_and_fix_docker_compose_for_searxng()` |
| Supabase line endings | `supabase/docker/volumes/pooler/pooler.exs` | `fix_windows_line_endings()` |

## Failure modes — [CONFIRMED from code, not observed]
| failure | what the code does | what the user sees |
| :--- | :--- | :--- |
| Missing `.env` | `sys.exit(1)` (`start_services.py:76-79`) | Error message telling user to copy `.env.example` |
| Invalid `ENCRYPTION_KEY` | `sys.exit(1)` (`start_services.py:84-89`) | Error with generator command |
| Bad chars in `POSTGRES_PASSWORD` | `sys.exit(1)` (`start_services.py:91-98`) | Error listing forbidden chars (`@`, `%`, `:`, `/`) |
| Incomplete `./supabase` dir | Deletes `./supabase` via `shutil.rmtree()` and re-clones (`start_services.py:141-143`) | Cleanup notice and fresh clone |
| Missing `searxng/settings-base.yml` | Logs warning and returns silently (`start_services.py:312-314`) | Warning; SearXNG may fail later |
| Docker daemon stopped in `--check` | Prints warning, does **not** set `hard_error` (`start_services.py:495-499`) | Exit code 0 with warning |
| `fix_windows_line_endings()` I/O error | Catches exception, prints warning (`start_services.py:191-192`) | Warning only |

## What is NOT in this flow
- Does **not** perform pre-upgrade backups (`pg_dumpall` or n8n export) before `--upgrade` pulls images.
- Does **not** wait for Supabase healthchecks — uses a fixed `time.sleep(10)` (`start_services.py:567`).

## Observations — [INFERRED, not verified at runtime]
- Because `start_services.py` edits `docker-compose.yml` in place on SearXNG's first run, `git status` will show `docker-compose.yml` modified until `searxng/uwsgi.ini` is created and `start_services.py` runs again.
- `docker compose` plugin vs standalone `docker-compose` is auto-detected by `get_compose_cmd()` (`start_services.py:31-50`).

## Where the trace stops
Stops at `subprocess.run(cmd, check=True)` handing control to Docker Compose / Docker Engine.
