# Flow 1 — Stack Bootstrap (`start_services.py`)

Archetype strategy: **CLI tool + Infrastructure as Code** — trace command parsing -> validation -> file side effects -> subprocess Docker Compose commands. Diagram: embedded below.

```mermaid
sequenceDiagram
    participant Op as Operator / Shell
    participant CLI as start_services.py
    participant Env as .env / supabase/docker/.env
    participant Git as GitHub (supabase/supabase)
    participant Searx as searxng/settings.yml & docker-compose.yml
    participant DC as Docker Compose (-p localai)
    participant Init as ollama-pull-llama-*

    Op->>CLI: python start_services.py --profile P --environment E [--check] [--upgrade] [--update-supabase]
    CLI->>Env: validate_env_file(E) (ENCRYPTION_KEY regex, POSTGRES_PASSWORD chars)
    alt --check passed
        CLI->>Env: check_supabase_env_sync()
        CLI->>Searx: generate_searxng_secret_key(check_only=True)
        CLI->>Searx: check_and_fix_docker_compose_for_searxng(check_only=True)
        CLI->>DC: git/docker/compose CLI + docker info checks
        CLI-->>Op: print "Preflight checks completed." & return
    end
    CLI->>Git: clone_supabase_repo(update_supabase) (sparse checkout docker/)
    CLI->>Env: fix_windows_line_endings() (pooler.exs CRLF -> LF on Windows)
    CLI->>Env: check_supabase_env_sync() & prepare_supabase_env() (copy root .env)
    CLI->>Searx: generate_searxng_secret_key(check_only=False)
    CLI->>Searx: check_and_fix_docker_compose_for_searxng(check_only=False)
    opt --upgrade
        CLI->>DC: docker compose -p localai [--profile P] -f docker-compose.yml -f override pull
    end
    CLI->>DC: docker compose -p localai [--profile P] -f docker-compose.yml -f override down
    CLI->>DC: start_supabase(E) (supabase/docker/docker-compose.yml [override] up -d)
    CLI->>CLI: time.sleep(10)
    CLI->>DC: start_local_ai(P, E) (docker-compose.yml [override] up -d)
    DC-->>Init: starts container (profile cpu/gpu-nvidia/gpu-amd)
    Init->>Init: poll ollama:11434 every 2s -> pull gemma4:e2b & bge-m3
    CLI-->>Op: print "Dashboard available at: <url>"
```

## Trigger

- Direct CLI invocation by the operator (`start_services.py:510-585`): `python start_services.py [--profile {cpu,gpu-nvidia,gpu-amd,none}] [--environment {private,public}] [--update-supabase] [--upgrade] [--check]`.
- Defaults: `--profile cpu`, `--environment private`, all boolean flags `False` (`start_services.py:512-542`).
- Referenced from `README.md`, `AGENTS.md`, and `dashboard/app.js:145-163` (`QUICK_COMMANDS`). No cron, daemon, or CI caller exists in the repository.

## Path — [CONFIRMED unless labelled]

1. `main()` parses CLI args (`start_services.py:510-544`). If `--check` is set, delegates to `run_preflight_checks(environment=args.environment)` and returns (`start_services.py:546-548`).
2. `validate_env_file(environment)` (`start_services.py:74-134`) verifies root `.env` exists (exits `1` if missing), parses `KEY=VALUE` via `parse_env_file(".env")` (`start_services.py:54-71`, stripping matching single/double quotes), checks `ENCRYPTION_KEY` against `r"[0-9a-fA-F]{64}"` (`start_services.py:87-94`, exits `1`), and rejects `@`, `%`, `:`, `/` in `POSTGRES_PASSWORD` (`start_services.py:96-102`, exits `1`). When `environment == "public"`, prints warnings (does not exit) if `LANGFLOW_AUTO_LOGIN != "false"` (default `"true"`), `NEXTAUTH_URL` starts with `"http://localhost"`, or any of 7 hostname keys is set while `LETSENCRYPT_EMAIL` is `"internal"` or lacks `"@"` (`start_services.py:104-133`).
3. In `--check` mode, `run_preflight_checks()` (`start_services.py:445-507`) runs read-only checks for Supabase `.env.example` key drift, SearXNG secret/cap_drop state, `shutil.which("git")`, `shutil.which("docker")`, Compose CLI (`docker compose` plugin vs standalone `docker-compose`, `start_services.py:31-51`), `docker info` daemon reachability (warning only), and presence of `supabase/docker/docker-compose.yml`. Exits `1` only if `git`, `docker`, or Compose CLI is missing (`start_services.py:505-506`).
4. In start mode, `clone_supabase_repo(update_supabase)` (`start_services.py:136-170`) checks `supabase/docker/docker-compose.yml`:
   - Missing: removes any partial `supabase/` directory (`shutil.rmtree("supabase")`), runs `git clone --filter=blob:none --no-checkout https://github.com/supabase/supabase.git`, `git sparse-checkout init --cone`, `git sparse-checkout set docker`, `git checkout master`.
   - Present + `--update-supabase`: runs `git checkout -- docker/volumes/pooler/pooler.exs` (`check=False`) and `git pull` inside `supabase/`.
   - Present without flag: skips pull.
5. `fix_windows_line_endings()` (`start_services.py:173-197`) exits early unless `platform.system() == "Windows"` and `supabase/docker/volumes/pooler/pooler.exs` exists; replaces `b"\r\n"` with `b"\n"`.
6. `check_supabase_env_sync()` (`start_services.py:200-225`) compares active keys in `supabase/docker/.env.example` vs root `.env` and prints a warning listing `sorted(supa_keys - root_keys)`.
7. `prepare_supabase_env()` (`start_services.py:228-241`) copies root `.env` over `supabase/docker/.env` via `shutil.copyfile`.
8. `generate_searxng_secret_key(check_only=False)` (`start_services.py:311-361`) copies `searxng/settings-base.yml` to `searxng/settings.yml` if missing, then replaces literal `"ultrasecretkey"` with `secrets.token_hex(32)` using LF line endings (`newline="\n"`).
9. `check_and_fix_docker_compose_for_searxng(check_only=False)` (`start_services.py:364-442`) reads `docker-compose.yml` in binary mode to preserve `"\r\n"` vs `"\n"`, extracts the `  searxng:` block via regex, and checks whether `searxng/uwsgi.ini` exists:
   - Missing `uwsgi.ini` + active `cap_drop: - ALL`: comments both lines out.
   - Present `uwsgi.ini` + previously commented lines: uncomments both lines.
10. If `--upgrade` is set, `pull_images(profile, environment)` (`start_services.py:244-259`) runs `docker compose -p localai [--profile P] -f docker-compose.yml -f <override> pull`.
11. `stop_existing_containers(profile, environment)` (`start_services.py:262-277`) runs `docker compose -p localai ... down`.
12. `start_supabase(environment)` (`start_services.py:280-290`) runs `docker compose -p localai -f supabase/docker/docker-compose.yml [-f docker-compose.override.public.supabase.yml] up -d`.
13. Sleeps a hardcoded `10` seconds (`start_services.py:565`).
14. `start_local_ai(profile, environment)` (`start_services.py:293-308`) runs `docker compose -p localai [--profile P] -f docker-compose.yml -f <override> up -d`.
15. If `profile != "none"`, `ollama-pull-llama-{cpu,gpu,gpu-amd}` (`docker-compose.yml:51-59,428-445`) polls `OLLAMA_HOST=ollama:11434 ollama list` every 2 s and pulls `gemma4:e2b` and `bge-m3`.
16. Calls `refresh_optional_services_state()` (`start_services.py`) to execute `python manage_services.py sync --updated-by start_services` (read-only Docker inspect refresh, 30 s timeout) and update `dashboard/state/services-state.json`. Failures print a warning and never abort boot.
17. Re-parses `.env` and prints `https://<DASHBOARD_HOSTNAME>` (in `public` mode when set) or `http://localhost:${DASHBOARD_PORT:-8090}`.

## Data touched

| Value | Where it is stored | Which flow writes it |
| :--- | :--- | :--- |
| Root environment variables & secrets | `.env` | Operator (copied manually from `.env.example`) |
| Supabase copy of env | `supabase/docker/.env` | `prepare_supabase_env()` (`start_services.py:228-241`) |
| Upstream Supabase Compose files | `supabase/docker/` | `clone_supabase_repo()` (`start_services.py:136-170`) |
| `pooler.exs` line endings | `supabase/docker/volumes/pooler/pooler.exs` | `fix_windows_line_endings()` (`start_services.py:173-197`) |
| SearXNG runtime config & secret | `searxng/settings.yml` | `generate_searxng_secret_key()` (`start_services.py:311-361`) |
| `searxng` `cap_drop` comment state | `docker-compose.yml:393-394` | `check_and_fix_docker_compose_for_searxng()` (`start_services.py:364-442`) |
| Ollama model weights | Docker volume `ollama_storage` (`/root/.ollama`) | `ollama-pull-llama-*` (`docker-compose.yml:51-59`) |
| Optional services snapshot | `dashboard/state/services-state.json` (gitignored) | `refresh_optional_services_state()` -> `manage_services.py sync` |

## Failure modes — [CONFIRMED from code, not observed]

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Root `.env` missing | `sys.exit(1)` (`start_services.py:79-82`) | Error telling user to copy `.env.example` |
| `ENCRYPTION_KEY` not 64 hex chars | `sys.exit(1)` (`start_services.py:87-94`) | Error + Python `secrets.token_hex(32)` command |
| `POSTGRES_PASSWORD` contains `@`, `%`, `:`, or `/` | `sys.exit(1)` (`start_services.py:96-102`) | Error listing offending characters |
| Public mode insecure config (`LANGFLOW_AUTO_LOGIN`, `NEXTAUTH_URL`, `LETSENCRYPT_EMAIL`) | Prints warning only; does **not** abort (`start_services.py:104-133`) | Warning text; startup proceeds anyway |
| Partial `supabase/` checkout | Deletes entire `supabase/` dir via `shutil.rmtree` and re-clones (`start_services.py:145-147`) | Message about cleanup, then `git clone` output |
| `git pull` fails during `--update-supabase` | `run_command(..., check=True)` raises `CalledProcessError` (`start_services.py:22-27,165`) | Traceback / non-zero exit |
| `pooler.exs` CRLF fix fails | Catches `Exception`, prints warning, continues (`start_services.py:196-197`) | Warning line (Supavisor may later fail on Windows) |
| Missing `supabase/docker/.env.example` or `.env` | Silent `return` (`start_services.py:206-207`) | Nothing |
| `searxng/settings-base.yml` missing | Prints warning, returns (`start_services.py:322-324`) | Warning; SearXNG may fail to start |
| Error generating SearXNG secret or patching `docker-compose.yml` | Catches `Exception`, prints message, continues (`start_services.py:360-361,441-442`) | Error text; startup proceeds with unpatched files |
| `docker-compose.yml` `searxng:` indented differently | Regex fails silently (`start_services.py:394-439`) | Nothing (or `"custom"` in `--check` mode) |
| `docker compose` plugin missing | Falls back to standalone `docker-compose`, or returns `["docker", "compose"]` (`start_services.py:31-51`) | Fails in `run_command` (or `--check` exit 1) |
| `time.sleep(10)` insufficient for Supabase DB | Blindly proceeds to `start_local_ai()` (`start_services.py:565-568`) | `n8n` may crash-loop until `db` is ready |

## What is NOT in this flow

- **No `.env` generation**: `start_services.py` never copies `.env.example` to `.env` or generates `ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, or `N8N_ENCRYPTION_KEY`.
- **No `public` host-port check for non-listed Supabase services**: `validate_env_file()` does not check whether `supabase/docker/docker-compose.yml` publishes ports other than `analytics`, `kong`, and `supavisor`.
- **No `ollama-pull-llama` completion wait**: `start_services.py` returns immediately after `docker compose up -d`; model downloads continue in the background.
- **No workflow auto-import**: `n8n/backup/` is empty; starter workflows in `archive/` are never imported by the bootstrap script.
- **No backup/restore command**: Backups are documented manually outside `start_services.py`.

## Observations — [INFERRED, not verified at runtime]

- **Redundant two-stage startup**: Because `docker-compose.yml:1-2` already has `include: - ./supabase/docker/docker-compose.yml`, `stop_existing_containers()` (`down`) stops Supabase too, and `start_local_ai()` re-reconciles Supabase services after `start_supabase()` already ran 10 seconds earlier.
- **Fixed 10-second sleep**: `time.sleep(10)` (`start_services.py:565`) is a coarse race-condition heuristic; cold pulls or slow WSL2 disks may leave `db` unready when `n8n` boots.
- **Persistent `cap_drop` disabled state**: On this machine `searxng/` contains only `settings-base.yml` and `settings.yml` (no `uwsgi.ini`), so `searxng` currently runs with `cap_drop: - ALL` commented out (`docker-compose.yml:393-394`).
- **`README.md` model mismatch**: `README.md:332-334` claims `ollama` pulls `qwen2.5:7b-instruct-q4_K_M` and `nomic-embed-text`, whereas `docker-compose.yml:59` pulls `gemma4:e2b` and `bge-m3`.

## Where the trace stops

The trace stops at the `subprocess.run` boundary into `docker compose` (`start_services.py:27`), `git` (`start_services.py:27`), and the upstream `supabase/docker/docker-compose.yml` (cloned at runtime; not inspected line-by-line). Container entrypoint behavior inside third-party images (`ollama`, `n8n`, `langfuse`, `searxng`, `caddy`) is external to this repository.
