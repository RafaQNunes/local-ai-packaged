# **Local AI Packaged** — Step-by-Step Setup Tutorial

A complete, fresh-clone configuration guide for **Local AI Packaged** — taking you from `git clone` to a fully wired self-hosted AI stack. For the concise service overview and quick-start cheat sheet, see [README.md](../README.md).

> [!NOTE]
> **Scope**: This guide focuses on **Local / Private mode (`--environment private`)** and covers every primary service: **Supabase**, **n8n**, **Ollama**, **Open WebUI**, **Bifrost AI Gateway**, **Langfuse v4 (+ MinIO)**, **SearXNG + Redis (Valkey)**, and **Dashboard + Caddy**.
>
> **Neo4j**, **Langflow**, and **Qdrant** are intentionally kept secondary: only their minimal pre-boot `.env` requirements appear in Part 1, and optional activation is deferred to [Part 4 — Secondary Services Appendix](#part-4--secondary-services-appendix-neo4j-langflow-qdrant). A compact **Public / Cloud (`--environment public`)** checklist is included in [Step 1.8](#step-18--dashboard--caddy-private-default--public-checklist).

---

## Table of Contents

- [Setup Flow Overview](#setup-flow-overview)
- [Part 0 — Fresh Clone, Prerequisites & What Lives Where](#part-0--fresh-clone-prerequisites--what-lives-where)
- [Part 1 — `.env` Configuration (App-by-App)](#part-1--env-configuration-app-by-app)
  - [Step 1.1 — Create `.env`](#step-11--create-env)
  - [Step 1.2 — Supabase (Core DB, Auth, API Gateway, Storage & Studio)](#step-12--supabase-core-db-auth-api-gateway-storage--studio)
  - [Step 1.3 — n8n (Workflow Automation & AI Agents)](#step-13--n8n-workflow-automation--ai-agents)
  - [Step 1.4 — Ollama & Open WebUI (Local Models & Chat UI)](#step-14--ollama--open-webui-local-models--chat-ui)
  - [Step 1.5 — Bifrost AI Gateway](#step-15--bifrost-ai-gateway)
  - [Step 1.6 — Langfuse v4 (Observability & MinIO)](#step-16--langfuse-v4-observability--minio)
  - [Step 1.7 — SearXNG & Shared Redis (Valkey)](#step-17--searxng--shared-redis-valkey)
  - [Step 1.8 — Dashboard & Caddy (Private Default + Public Checklist)](#step-18--dashboard--caddy-private-default--public-checklist)
  - [Step 1.9 — Minimal Pre-Boot `.env` Notes for Secondary Services](#step-19--minimal-pre-boot-env-notes-for-secondary-services)
- [Part 2 — Preflight Validation & First Boot](#part-2--preflight-validation--first-boot)
- [Part 3 — In-App Configurations (Post-Boot, Dependency Order)](#part-3--in-app-configurations-post-boot-dependency-order)
  - [Internal Docker DNS Cheat-Sheet](#internal-docker-dns-cheat-sheet)
  - [Step 3.1 — Dashboard (`http://localhost:8090`)](#step-31--dashboard-httplocalhost8090)
  - [Step 3.2 — Langfuse v4 (`http://localhost:3000`) & MinIO (`http://localhost:9011`)](#step-32--langfuse-v4-httplocalhost3000--minio-httplocalhost9011)
  - [Step 3.3 — Bifrost AI Gateway (`http://localhost:4000`)](#step-33--bifrost-ai-gateway-httplocalhost4000)
  - [Step 3.4 — Open WebUI (`http://localhost:8080`)](#step-34--open-webui-httplocalhost8080)
  - [Step 3.5 — n8n (`http://localhost:5678`)](#step-35--n8n-httplocalhost5678)
  - [Step 3.6 — Supabase Studio (`http://localhost:8000`)](#step-36--supabase-studio-httplocalhost8000)
  - [Step 3.7 — SearXNG (`http://localhost:8081`)](#step-37--searxng-httplocalhost8081)
- [Part 4 — Secondary Services Appendix (Neo4j, Langflow, Qdrant)](#part-4--secondary-services-appendix-neo4j-langflow-qdrant)
- [Part 5 — Day-2 Operations, Updates, Replication & Troubleshooting](#part-5--day-2-operations-updates-replication--troubleshooting)
  - [5.1 End-to-End Verification Checklist](#51-end-to-end-verification-checklist)
  - [5.2 Common Day-2 Commands](#52-common-day-2-commands)
  - [5.3 Managing Updates (Images, Supabase & Safe Upgrades)](#53-managing-updates-images-supabase--safe-upgrades)
  - [5.4 Replicating Your Configuration (Fresh Machine / Clean Rebuild)](#54-replicating-your-configuration-fresh-machine--clean-rebuild)
  - [5.5 Separate Data Stores (Backup Awareness)](#55-separate-data-stores-backup-awareness)
  - [5.6 Troubleshooting](#56-troubleshooting)

---

## Part 0 — Fresh Clone, Prerequisites & What Lives Where

### 0.1 Cloning the Repository

**PowerShell (Windows):**

```powershell
git clone https://github.com/RafaQNunes/local-ai-packaged.git LocalAI
Set-Location LocalAI
```

**Bash (Linux / macOS / Git Bash):**

```bash
git clone https://github.com/RafaQNunes/local-ai-packaged.git LocalAI
cd LocalAI
```

### 0.2 Required Tools

- **Git** — used to clone this repository and let `start_services.py` sparse-clone upstream Supabase on first boot.
- **Python 3** (3.10+ recommended; stdlib only — no `pip install` needed).
- **Docker & Docker Compose v2** (`docker compose` plugin or `docker-compose`):
  - **Windows**: Install **Docker Desktop** with the **WSL 2 backend** enabled. Keep *"Expose daemon on tcp://localhost:2375 without TLS"* **disabled** (this stack uses an isolated `docker-socket-proxy` in private mode instead).
  - **Linux (NVIDIA GPU)**: Install Docker Engine, Compose plugin, and the NVIDIA Container Toolkit.
  - **macOS (Apple Silicon)**: Docker Desktop works with `--profile cpu`, or run native Ollama on macOS with `--profile none` (see [Step 1.4](#step-14--ollama--open-webui-local-models--chat-ui)).

### 0.3 Windows Only — Recommended WSL 2 Memory Limits

If you run Docker Desktop on Windows, copy [`.wslconfig.example`](./.wslconfig.example) to your Windows user profile so WSL 2 can run the stack comfortably and automatically reclaim idle RAM and disk space:

```powershell
Copy-Item .\docs\.wslconfig.example "$env:USERPROFILE\.wslconfig"
```

Open `$env:USERPROFILE\.wslconfig` (e.g. `C:\Users\<username>\.wslconfig`) and adjust `memory=` (for example `12GB`–`20GB`) and `swap=` to fit your machine. Wait to restart WSL 2 until after installing Docker Desktop, then run `wsl --shutdown` and reopen Docker Desktop.

### 0.4 Choose Your Hardware Profile (`STACK_PROFILE`)

`STACK_PROFILE` in `.env` is the single source of truth for your hardware profile (left empty in `.env.example`):

- **First run with `--profile`**: `start_services.py` saves it automatically to `STACK_PROFILE` in `.env` without prompting.
- **First run without `--profile`**: in an interactive terminal, `start_services.py` asks you to pick one of the four profiles below and saves it to `.env`.
- **Subsequent runs**: simply run `python start_services.py` (no flag needed). If you pass a different `--profile`, `start_services.py` asks for confirmation before updating `.env`; answering **No** cancels the entire run.

Hardware profile GPU `--profile` options:

| Profile | When to Use | Ollama Behavior |
| :--- | :--- | :--- |
| `--gpu-nvidia` | NVIDIA GPU (Linux or Windows WSL 2) | Runs `ollama-gpu` with GPU reservation |
| `--gpu-amd` | AMD GPU (Linux ROCm) | Runs `ollama-gpu-amd` (`ollama/ollama:rocm`) |
| `--cpu` | No GPU / fallback CPU inference | Runs `ollama-cpu` |
| `--none` | Native Ollama on host (e.g., Apple Silicon Mac) | Skips Ollama container; set `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env` |

For the complete host-folder and Docker named-volume inventory (including Supabase database schemas), see [folders-and-volumes.md](./folders-and-volumes.md).

### Optional project name (`COMPOSE_PROJECT_NAME`)

- Leave empty in `.env` to use the default `localai`.
- Set a custom lowercase name matching `^[a-z0-9][a-z0-9_-]*$` **before first boot** to rename the Compose project (`-p`), `<project>_*` named volumes, default network, Compose labels, and unnamed containers (such as `<project>-neo4j-1`).
- Do **not** change `COMPOSE_PROJECT_NAME` after volumes are initialized unless you migrate existing volumes.

### 0.6 What Exists, What Gets Created & Where You Configure Things

On a fresh clone, several paths referenced by Compose and scripts do **not** exist yet because they are listed in [`.gitignore`](../.gitignore).

> [!WARNING]
> **Do not create any of these missing files manually right now.** Every required file is generated either by `python start_services.py --init-env` (Part 1) or automatically during first boot (Part 2).

<details>
<summary>Here is the complete map of what lives where across the setup lifecycle:</summary>

| Layer / Stage | Path or Location | Status on Fresh Clone | Who Creates It / What You Configure |
| :--- | :--- | :--- | :--- |
| **1. Pre-wired repo files** | `config/bifrost/config.base.json`, `config/searxng/settings-base.yml`, `config/langfuse/clickhouse/*.xml`, `config/caddy/Caddyfile`, `config/caddy/addons/`, `docker-compose*.yml` | Present (tracked) | Already configured: Bifrost Ollama provider + opt-in OTel plugin template (`enabled: false`), SearXNG Valkey DB `/0` + HTML/JSON output, Langfuse v4, pinned image version defaults, and Caddy reverse proxy rules with security headers. |
| **2. Environment (Part 1)** | `.env` | Missing | **You (via `--init-env`)** — run `python start_services.py --init-env` in [Step 1.1](#step-11--create-env). Holds all 25 secrets (including `STACK_CONTROL_TOKEN`), `DATA_DIR=./data` (plus optional future container overrides), encryption keys, Supabase JWTs/URLs/auth, default Ollama models & GPU settings, optional Bifrost/Langfuse keys, optional image version overrides, SearXNG Granian workers, and Caddy hostnames/ports. |
| **3. First-boot auto-generated (Part 2)** | `supabase/` | Missing | **Automatic** — `start_services.py` sparse-clones `supabase/supabase` (`master`, `docker/` only) and normalizes `pooler.exs` line endings on Windows. |
| **3. First-boot auto-generated (Part 2)** | `supabase/docker/.env` | Missing | **Automatic** — `start_services.py` writes a scoped file (LF line endings, `0600` on POSIX) containing only Supabase-referenced keys on every start. **Never edit it directly.** |
| **3. First-boot auto-generated (Part 2)** | `data/runtime/bifrost/config.json` | Missing | **Automatic** — `start_services.py` copies `config/bifrost/config.base.json` and toggles `otel.enabled` based on `BIFROST_LANGFUSE_*` keys (gitignored under `data/` so normal boots keep `git status` clean). |
| **3. First-boot auto-generated (Part 2)** | `data/runtime/dashboard/config.json` | Missing | **Automatic** — `start_services.py` writes valid escaped JSON served at `/config.json` (omitting `stack_profile` and unexposed services in `--environment public`). |
| **3. First-boot auto-generated (Part 2)** | `data/runtime/searxng/settings.yml` | Missing | **Automatic** — `start_services.py` copies `config/searxng/settings-base.yml` and generates a random 64-hex `secret_key`. |
| **3. First-boot auto-generated (Part 2)** | `data/state/services-state.json` | Missing | **Automatic** — created by `manage_services.py sync` during `start_services.py`. |
| **3. First-boot auto-generated (Part 2)** | `data/shared/{inbox,media,projects,vault}`, `data/services/n8n/backup/`, and named Docker volumes (`ollama_storage`, `neo4j_data`, `neo4j_logs`, `bifrost_data`, `open-webui`, `n8n_storage`, `valkey-data`, `langfuse_*`, `caddy-*`, `qdrant_storage`, `langflow`) | Missing | **Automatic** — `start_services.py` ensures the `data/` subdirectories exist (`data/shared/` mounts into n8n at `/data/shared` and prepares `media/`, `projects/`, `vault/` for future containers); Compose creates named volumes on WSL2 `ext4` on first start. |
| **4. App UIs (Part 3)** | Browser UIs after first boot | Configured after boot | Admin/owner accounts, Langfuse API keys (unless using `LANGFUSE_INIT_*`), Bifrost cloud provider keys & Virtual Keys, Open WebUI → Bifrost & SearXNG connections, n8n credentials, and Supabase `pgvector` extension / buckets / tables. |

</details>

---

## Part 1 — `.env` Configuration (App-by-App)

Work through **Steps 1.1 → 1.9** in order before starting any container.

### Step 1.1 — Create `.env`

<details>
<summary><strong>Automatic Alternative: create `.env` with `python start_services.py --init-env`</strong></summary>

On a fresh clone (before first boot), let [`start_services.py`](../start_services.py) create `.env` from `.env.example` and populate all 25 secrets — including paired Supabase HS256 JWTs, S3 protocol keys, and `STACK_CONTROL_TOKEN` — in one safe command:

```bash
python start_services.py --init-env
```

You can also generate and immediately run preflight checks in one step:

```bash
python start_services.py --init-env --check
```

What `--init-env` does (and why it is safe):

- **Never overwrites** an existing `.env` file (exits with status `1` if `.env` already exists).
- **Refuses to run** if persistent database directories (`supabase/docker/volumes/db/data`) already contain data, preventing accidental rotation of immutable secrets (and warns if named volumes like `localai_neo4j_data` already exist).
- **Never prints secret values** to your terminal — it lists only the key names populated.
- **Uses Python's standard library only** (works identically in Windows PowerShell, Linux, macOS, and Git Bash — no `openssl` or `sh` required).

> [!CAUTION]
> **Immutable Secrets — NEVER Rotate After First Boot**
>
> Once containers initialize their databases/volumes on first boot, rotating any of these values will break decryption or database authentication:
>
> - `POSTGRES_PASSWORD` (Supabase Postgres `db` + n8n + Langfuse `postgres`)
> - `N8N_ENCRYPTION_KEY` (encrypts saved n8n credentials)
> - `ENCRYPTION_KEY` (Langfuse — **must be exactly 64 hex chars**)
> - `LANGFUSE_SALT` & `NEXTAUTH_SECRET` (Langfuse)
> - `JWT_SECRET`, `ANON_KEY`, `SERVICE_ROLE_KEY` (Supabase Auth / API / Storage)
> - `PG_META_CRYPTO_KEY`, `REALTIME_DB_ENC_KEY`, `SECRET_KEY_BASE`, `VAULT_ENC_KEY` (Supabase internal encryption)
> - `BIFROST_ENCRYPTION_KEY` (if set before encrypting provider keys in Bifrost)
>
> (`STACK_CONTROL_TOKEN` protects the private `stack-control` API between Caddy and `stack-control`; unlike the keys above, it can be safely regenerated at any time and is auto-added to existing `.env` files on boot.)
>
> Back up your generated `.env` in a password manager before your first boot.

> [!WARNING]
> **`POSTGRES_PASSWORD` Character Rule**
>
> If you ever customize `POSTGRES_PASSWORD` manually, do **not** include `@`, `%`, `:`, `/`, `$`, `?`, `#`, `&`, or whitespace. It is interpolated directly into `DATABASE_URL` strings and Compose YAML; `start_services.py` hard-fails if any disallowed character appears.

#### What `--init-env` Generates (25 Keys)

| Category | Keys Generated | Format / Why It Matters |
| :--- | :--- | :--- |
| **Paired Supabase JWTs** | `JWT_SECRET`, `ANON_KEY`, `SERVICE_ROLE_KEY` | HS256 JWTs (`iss: "supabase"`, 10-year expiry) signed with your `JWT_SECRET`. Demo JWTs in `.env.example` expire on **`2027-01-09`**. |
| **Strict-length / URI-safe** | `POSTGRES_PASSWORD` (48 hex), `ENCRYPTION_KEY` (64 hex), `REALTIME_DB_ENC_KEY` (16 chars), `VAULT_ENC_KEY` (32 chars), `PG_META_CRYPTO_KEY` (48 chars), `SECRET_KEY_BASE` (64 chars) | Exact lengths prevent container crashes; hex avoids `@`, `%`, `:`, `/` in `DATABASE_URL`. |
| **App secrets & logins** | `N8N_ENCRYPTION_KEY` (64 hex), `N8N_USER_MANAGEMENT_JWT_SECRET` (64 hex), `DASHBOARD_PASSWORD`, `POOLER_TENANT_ID`, `CLICKHOUSE_PASSWORD`, `MINIO_ROOT_PASSWORD`, `LANGFUSE_SALT`, `NEXTAUTH_SECRET`, `S3_PROTOCOL_ACCESS_KEY_ID` (32 hex), `S3_PROTOCOL_ACCESS_KEY_SECRET` (64 hex) | Replaces publicly known `.env.example` defaults flagged by `start_services.py --check`. |
| **Optional / deferred** | `BIFROST_ENCRYPTION_KEY` (64 hex), `BIFROST_SETUP_TOKEN` (64 hex), `NEO4J_AUTH`, `LOGFLARE_PUBLIC_ACCESS_TOKEN`, `LOGFLARE_PRIVATE_ACCESS_TOKEN` | Bifrost keys recommended before adding cloud API keys; `NEO4J_AUTH` used when Neo4j starts; `LOGFLARE_*` used only with `docker-compose.logs.yml`. |

</details>

<details>
<summary><strong>Manual Alternative (if you prefer inspecting/copying secrets yourself)</strong></summary>

1. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell, or `cp .env.example .env` in Bash).
2. Run the equivalent Python 3 stdlib command to print all 25 keys and paste them manually (no duplicates):

```bash
python -c "import base64, hashlib, hmac, json, secrets, time; b64u = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode(); jwt_secret = secrets.token_hex(32); sign = lambda role: (lambda msg: msg + '.' + b64u(hmac.new(jwt_secret.encode(), msg.encode(), hashlib.sha256).digest()))(b64u(json.dumps({'alg':'HS256','typ':'JWT'}, separators=(',',':')).encode()) + '.' + b64u(json.dumps({'role':role,'iss':'supabase','iat':int(time.time()),'exp':int(time.time())+315360000}, separators=(',',':')).encode())); items = [('N8N_ENCRYPTION_KEY', secrets.token_hex(32)), ('N8N_USER_MANAGEMENT_JWT_SECRET', secrets.token_hex(32)), ('POSTGRES_PASSWORD', secrets.token_hex(24)), ('JWT_SECRET', jwt_secret), ('ANON_KEY', sign('anon')), ('SERVICE_ROLE_KEY', sign('service_role')), ('DASHBOARD_PASSWORD', secrets.token_urlsafe(24)), ('POOLER_TENANT_ID', str(1000 + secrets.randbelow(9000))), ('PG_META_CRYPTO_KEY', secrets.token_hex(24)), ('REALTIME_DB_ENC_KEY', secrets.token_hex(8)), ('SECRET_KEY_BASE', secrets.token_hex(32)), ('VAULT_ENC_KEY', secrets.token_hex(16)), ('S3_PROTOCOL_ACCESS_KEY_ID', secrets.token_hex(16)), ('S3_PROTOCOL_ACCESS_KEY_SECRET', secrets.token_hex(32)), ('NEO4J_AUTH', 'neo4j/' + secrets.token_hex(16)), ('CLICKHOUSE_PASSWORD', secrets.token_hex(16)), ('MINIO_ROOT_PASSWORD', secrets.token_hex(16)), ('LANGFUSE_SALT', secrets.token_hex(16)), ('NEXTAUTH_SECRET', secrets.token_hex(16)), ('ENCRYPTION_KEY', secrets.token_hex(32)), ('BIFROST_ENCRYPTION_KEY', secrets.token_hex(32)), ('BIFROST_SETUP_TOKEN', secrets.token_hex(32)), ('LOGFLARE_PUBLIC_ACCESS_TOKEN', secrets.token_hex(24)), ('LOGFLARE_PRIVATE_ACCESS_TOKEN', secrets.token_hex(24)), ('STACK_CONTROL_TOKEN', secrets.token_hex(32))]; print('\n'.join(f'{k}={v}' for k, v in items))"
```

3. Optionally, you can write each key to `.env` manually.

</details>

### 1.2 Host Storage Root (`DATA_DIR`)

- `DATA_DIR`: the single root folder for all host bind-mount data that this repo manages (created automatically by `start_services.py` on boot).
- The standard folder name is `./data` (relative to the repo root), but you can override it in `.env` with an absolute path (e.g., `D:/localai-data` on Windows or `/mnt/data/localai` on Linux) if you want to store your data on a separate drive.
- See [folders-and-volumes.md](./folders-and-volumes.md) for every mount.

</details>

<details>
<summary><strong>What `DATA_DIR` does move:</strong></summary>

| Under `${DATA_DIR}` | Purpose |
| :--- | :--- |
| `shared/{inbox,media,projects,vault}` | Cross-container user files (`shared/` mounts into `n8n` at `/data/shared`; `media/`, `projects/`, and `vault/` are reserved for future ComfyUI, OpenCode/T3 Code, and Obsidian containers). |
| `services/n8n/backup/` | Host-accessible n8n workflow exports (`/backup` inside `n8n`). |
| `state/` | Control-plane snapshot `services-state.json` (and lock/corrupt backups), mounted only in `stack-control`. |
| `runtime/{bifrost,searxng,dashboard}/` | Generated runtime files (`bifrost/config.json`, `searxng/settings.yml`, `dashboard/config.json`). |

</details>

<details>
<summary><strong>What `DATA_DIR` does *not* move:</strong></summary>

- **Docker named volumes** (`ollama_storage`, `neo4j_data`, `neo4j_logs`, `bifrost_data`, `open-webui`, `n8n_storage`, `qdrant_storage`, `langflow`, `langfuse_*`, `valkey-data`, `db-config`, `caddy-*`) stay on Docker Engine's WSL 2 `ext4` disk for database and ML-weight I/O performance.
- **Upstream Supabase bind mounts** (`supabase/docker/volumes/db/data`, `storage`, `functions`, `snippets`) stay inside `./supabase/docker/` because they are defined by upstream `supabase/docker/docker-compose.yml`.

</details>

<details>
<summary><strong>Path rules & precedence</strong></summary>

(enforced by `resolve_data_dir()` in `start_services.py` and `manage_services.py`):

- **Precedence**: shell environment variable `DATA_DIR` overrides `.env`, which defaults to `./data` (matching Docker Compose).
- **Relative paths** (e.g., `./data`): must stay inside the repository root (path traversal outside the repo is rejected). Keep the default `./data` name if you want Git to ignore it automatically — `.gitignore` only ignores `data/`.
- **Absolute paths** (e.g., `D:/localai-data` on Windows or `/mnt/data/localai` on Linux): supported for external drives. Prefer forward slashes (`/`) on Windows to avoid backslash-escaping issues in `.env` and Compose.
- **Disallowed**: tilde paths (`~`, `~/...`, `~\...`, which Docker Compose does not expand) and symlinks/junctions anywhere along the path.
- **Moving `DATA_DIR` after first boot**: stop the stack first, move your existing `data/` contents to the new directory (so you keep `state/services-state.json` and `services/n8n/backup/`), update `DATA_DIR` in `.env`, then run `python start_services.py --check` and `python start_services.py`. Remember to back up external `DATA_DIR` locations separately.

</details><br>

---

### Step 1.2 — Supabase (Core DB, Auth, API Gateway, Storage & Studio)

Already populated by `--init-env` (or the manual alternative above) — verify these keys in the Supabase sections of `.env`:

| Variable | Requirement | What to Set / Notes |
| :--- | :--- | :--- |
| `POSTGRES_PASSWORD` | **Required · Immutable · URI-safe** | 48-hex value (shared by Supabase `db`, n8n, and Langfuse `postgres`). |
| `JWT_SECRET` | **Required · Immutable** | 64-hex value (`>= 32` chars). Must match `ANON_KEY` and `SERVICE_ROLE_KEY`. |
| `ANON_KEY` | **Required · Immutable** | HS256 `anon` JWT signed with your `JWT_SECRET`. |
| `SERVICE_ROLE_KEY` | **Required · Immutable** | HS256 `service_role` JWT signed with your `JWT_SECRET`. |
| `DASHBOARD_USERNAME` | Required | Studio Basic Auth username (keep `supabase` or customize). |
| `DASHBOARD_PASSWORD` | **Required** · *Rotatable* | Strong password (do not leave `.env.example` default). |
| `POOLER_TENANT_ID` | Required | Random tenant ID (e.g., 4-digit number). |
| `PG_META_CRYPTO_KEY` | **Required · Immutable** | 32+ chars (`token_hex(24)` gives 48). |
| `REALTIME_DB_ENC_KEY` | **Required · Immutable** | **Exactly 16 chars** (`token_hex(8)`). |
| `SECRET_KEY_BASE` | **Required · Immutable** | 64+ chars (`token_hex(32)`). |
| `VAULT_ENC_KEY` | **Required · Immutable** | **Exactly 32 chars** (`token_hex(16)`). |
| `S3_PROTOCOL_ACCESS_KEY_ID` | **Required** · *Rotatable* | Strong password (do not leave `.env.example` default). |
| `S3_PROTOCOL_ACCESS_KEY_SECRET` | **Required** · *Rotatable* | Strong password (do not leave `.env.example` default). |

#### Storage Settings (File-Based — Works Out of the Box)

- Leave the three `"stub"` values as-is when using the default file-based storage (`supabase/docker/volumes/storage`).
- The two `S3_PROTOCOL_ACCESS_KEY_*` keys are **generated fresh by `--init-env`** (matching upstream `supabase/docker/utils/generate-keys.sh` — do not reuse the public demo values from `.env.example`):

```env
GLOBAL_S3_BUCKET=stub
REGION=stub
STORAGE_TENANT_ID=stub
# Already populated by --init-env (32-hex ID and 64-hex secret):
# S3_PROTOCOL_ACCESS_KEY_ID=<generated-32-hex>
# S3_PROTOCOL_ACCESS_KEY_SECRET=<generated-64-hex>
```

- **Where `S3_PROTOCOL_ACCESS_KEY_*` are used**: Only by `supabase-storage` to authenticate **external S3-compatible clients** (`aws s3`, `rclone`, `boto3`, DuckDB) hitting `http://localhost:8000/storage/v1/s3`. They are **not** used by Supabase Studio, the JS/Python SDK (`ANON_KEY` / `SERVICE_ROLE_KEY`), or Langfuse's MinIO (`minio` / `MINIO_ROOT_PASSWORD`).
- **Safe to rotate anytime**: Unlike the immutable keys above, these are static startup auth keys — update `.env` and re-run `start_services.py` to rotate without affecting existing buckets or files.
- **Note on `docker-compose.s3.yml`**: Do not layer upstream's `supabase/docker/docker-compose.s3.yml` directly into this stack; its `minio` service name collides with Langfuse's `minio` service.

#### URLs, PostgREST & Optional Supabase Features

Keep these defaults for local private mode:

```env
API_GW_HTTP_PORT=8000
POSTGRES_HOST=db
POSTGRES_DB=postgres
POSTGRES_PORT=5432
PGRST_DB_SCHEMAS=public,graphql_public
PGRST_DB_EXTRA_SEARCH_PATH=public
PGRST_DB_MAX_ROWS=1000
SITE_URL=http://localhost:3000
API_EXTERNAL_URL=http://localhost:8000/auth/v1
SUPABASE_PUBLIC_URL=http://localhost:8000
ENABLE_EMAIL_SIGNUP=true
ENABLE_EMAIL_AUTOCONFIRM=true
IMGPROXY_AUTO_WEBP=true
```

- **Keep `/auth/v1` on `API_EXTERNAL_URL`**: Upstream Supabase Auth uses `${API_EXTERNAL_URL}` as its JWT issuer and builds `${API_EXTERNAL_URL}/callback` to match Envoy's `/auth/v1/callback` route.
- **SQL Editor Assistant (optional)**: Set `OPENAI_API_KEY=` only if you want AI SQL assistance inside Supabase Studio.
- **Google OAuth (optional)**: Uncomment `GOOGLE_ENABLED`, `GOOGLE_CLIENT_ID`, and `GOOGLE_SECRET` in `.env` **and** uncomment the matching `GOTRUE_EXTERNAL_GOOGLE_*` lines in `supabase/docker/docker-compose.yml` after first boot.
- **Optional Logflare/Vector analytics**: `LOGFLARE_PUBLIC_ACCESS_TOKEN` and `LOGFLARE_PRIVATE_ACCESS_TOKEN` are only active if you manually layer `supabase/docker/docker-compose.logs.yml`. Replace them with your generated values anyway for good hygiene.
- **Leave `JWT_KEYS`, `JWT_JWKS`, `*_ASYMMETRIC`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` empty** unless intentionally configuring asymmetric ES256 auth keys later.

---

### Step 1.3 — n8n (Workflow Automation & AI Agents)

Already populated by `--init-env` — verify both keys in `.env`:

| Variable | Requirement | What to Set |
| :--- | :--- | :--- |
| `N8N_ENCRYPTION_KEY` | **Required · Immutable** | 64-hex value from `--init-env`. |
| `N8N_USER_MANAGEMENT_JWT_SECRET` | **Required · Immutable** | Distinct 64-hex value from `--init-env`. |

What Compose wires automatically for n8n (no extra `.env` keys needed):

- Uses Supabase Postgres (`db:5432`, user `postgres`, password `${POSTGRES_PASSWORD}`, isolated schema `n8n_schema` via `DB_POSTGRESDB_SCHEMA=n8n_schema` in `docker-compose.yml`). `public` stays reserved for Supabase/PostgREST and your own tables.
- Waits until `db` is `healthy` before booting.
- Sets `N8N_WEBHOOK_URL` from `N8N_HOSTNAME` (defaults to `http://localhost:5678` in private mode).
- Sets `NODES_EXCLUDE=[]` in **private mode only** (`docker-compose.override.private.yml`) so `LocalFileTrigger` and `ExecuteCommand` remain enabled in n8n v2+ for local `/data/shared` workflows.

---

### Step 1.4 — Ollama & Open WebUI (Local Models & Chat UI)

These defaults pull lightweight, capable local models and seed them into Open WebUI on first boot:

Ollama configuration:

```env
OLLAMA_GPU_COUNT=all
OLLAMA_SCHED_SPREAD=1
OLLAMA_KEEP_ALIVE=10m
# CUDA_VISIBLE_DEVICES=0
```

Open WebUI standard models:

```env
DEFAULT_CHAT_MODEL=gemma4:e2b
DEFAULT_EMBEDDING_MODEL=bge-m3
```

Key rules & optional tuning:

- **`DEFAULT_CHAT_MODEL` & `DEFAULT_EMBEDDING_MODEL`**: Automatically pulled by `ollama-pull-llama-*` and configured on Open WebUI (`DEFAULT_MODELS`, `EMBEDDING_ENGINE=ollama`, `EMBEDDING_MODEL`). You can pull additional models anytime later.
- **GPU selection**: Leave `CUDA_VISIBLE_DEVICES` **commented out** to expose all GPUs. For a single GPU on a multi-GPU host, uncomment and set e.g. `CUDA_VISIBLE_DEVICES=0`. **Never set `CUDA_VISIBLE_DEVICES=""`** (an empty string hides all GPUs; `start_services.py` rejects it).
- **VRAM / Context tuning (optional — uncomment to override Compose defaults)**:
  - `OLLAMA_CONTEXT_LENGTH=32768`
  - `OLLAMA_FLASH_ATTENTION=1`
  - `OLLAMA_KV_CACHE_TYPE=q8_0`
  - `OLLAMA_MAX_LOADED_MODELS=3`
- **Apple Silicon macOS (`--profile none`)**: Uncomment and set `OLLAMA_BASE_URL=http://host.docker.internal:11434`. Otherwise leave it commented so Open WebUI uses `http://ollama:11434`.

> [!NOTE]
> Open WebUI stores `DEFAULT_MODELS` and `EMBEDDING_MODEL` in its SQLite `webui.db` (`PersistentConfig`) on first boot. Changing them in `.env` after first boot will not override values saved in the UI.

---

### Step 1.5 — Bifrost AI Gateway

Recommended before adding any cloud provider API keys inside Bifrost:

| Variable | Requirement | What to Set |
| :--- | :--- | :--- |
| `BIFROST_ENCRYPTION_KEY` | **Recommended · Immutable** | 64-hex value from `--init-env` (`>= 32` chars). Protects encrypted keys inside `bifrost_data/config.db`. |
| `BIFROST_SETUP_TOKEN` | Optional / Recommended | 64-hex value from `--init-env`. |
| `BIFROST_LANGFUSE_PUBLIC_KEY` / `BIFROST_LANGFUSE_SECRET_KEY` | Optional (set later) | **Leave empty** during initial setup unless using Langfuse headless init in [Step 1.6](#optional-fast-track--headless-langfuse-first-boot-langfuse_init_). You will paste the raw Langfuse v4 keys in [Step 3.2](#step-32--langfuse-v4-httplocalhost3000--minio-httplocalhost9011) and run `python start_services.py --apply-langfuse` (no Base64 conversion needed). |

Optional runtime tuning (defaults already applied inside Compose within Bifrost's `512M` RAM cap):

```env
# BIFROST_LOG_LEVEL=info
# BIFROST_GOGC=100
# BIFROST_GOMEMLIMIT=450MiB
```

---

### Step 1.6 — Langfuse v4 (Observability & MinIO)

Already populated by `--init-env` — verify these keys in the Langfuse section of `.env`:

| Variable | Requirement | What to Set |
| :--- | :--- | :--- |
| `CLICKHOUSE_PASSWORD` | **Required** | Random password from `--init-env` (`token_hex(16)`). |
| `MINIO_ROOT_PASSWORD` | **Required** | Random password from `--init-env` (`token_hex(16)`). Used with default username `minio`. |
| `LANGFUSE_SALT` | **Required · Immutable** | Random secret from `--init-env` (`token_hex(16)`). |
| `NEXTAUTH_SECRET` | **Required · Immutable** | Random secret from `--init-env` (`token_hex(16)`). |
| `NEXTAUTH_URL` | **Required** | `http://localhost:3000` for private mode (set to `https://langfuse.yourdomain.com` in public mode). |
| `ENCRYPTION_KEY` | **Required · Immutable** | **Strictly 64 hex chars** from `--init-env` (`start_services.py` blocks startup if invalid). |
| `LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED` | Default `true` | Offloads observation fields `> 2 MiB` (`2097152` bytes) to MinIO to keep ClickHouse RAM low. |

Note that `LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST` already defaults to `host.docker.internal,ollama,bifrost` in `docker-compose.yml` so Langfuse Playground and Evaluators can reach both Ollama and Bifrost.

#### Optional Fast-Track — Headless Langfuse First Boot (`LANGFUSE_INIT_*`)

If you want to skip creating the Langfuse org, project, user, and API keys manually in the browser (Step 3.2) — and wire `BIFROST_LANGFUSE_PUBLIC_KEY` / `BIFROST_LANGFUSE_SECRET_KEY` before your very first boot — uncomment and fill these variables **only before your first boot on an empty Langfuse database**:

```env
LANGFUSE_INIT_ORG_ID=myhub-org
LANGFUSE_INIT_ORG_NAME=MyHub
LANGFUSE_INIT_PROJECT_ID=myhub-project
LANGFUSE_INIT_PROJECT_NAME=LocalAI
LANGFUSE_INIT_PROJECT_PUBLIC_KEY=pk-lf-<generate-your-own>
LANGFUSE_INIT_PROJECT_SECRET_KEY=sk-lf-<generate-your-own>
LANGFUSE_INIT_USER_EMAIL=you@example.com
LANGFUSE_INIT_USER_NAME=Admin
LANGFUSE_INIT_USER_PASSWORD=<strong-password>
```

If you skip this fast-track, leave all `LANGFUSE_INIT_*` lines commented out and create your account & keys in the UI during [Step 3.2](#step-32--langfuse-v4-httplocalhost3000--minio-httplocalhost9011).

*(Also note: `LANGFLOW_LANGFUSE_PUBLIC_KEY` and `LANGFLOW_LANGFUSE_SECRET_KEY` can stay empty for now since Langflow is secondary. If you ever set `LANGFUSE_BASE_URL`, keep it commented out or set to `http://langfuse-web:3000` — never `http://localhost:3000`.)*

---

### Step 1.7 — SearXNG & Shared Redis (Valkey)

No required `.env` variables are needed for SearXNG or Redis in private mode:

- `start_services.py` automatically creates `data/runtime/searxng/settings.yml` from `config/searxng/settings-base.yml` and generates a random 64-hex `secret_key`.
- SearXNG connects to shared `redis` (`valkey:8-alpine`) at `valkey://redis:6379/0` with empty auth (`REDIS_AUTH`). If you ever enable `--requirepass` on Valkey, update `REDIS_AUTH` and `config/searxng/settings-base.yml` together.
- Optional Granian concurrency tuning (defaults suit single-node local use):

```env
# SEARXNG_GRANIAN_WORKERS=1
# SEARXNG_GRANIAN_BLOCKING_THREADS=4
```

---

### Step 1.8 — Dashboard & Caddy (Private Default + Public Checklist)

For **Local / Private mode (`--environment private`)**, keep:

```env
DASHBOARD_PORT=8090
```

All services — including Caddy (`80`, `443`, `8090`), Supabase Envoy (`8000`), and Supavisor (`5432`, `6543`) — are strictly bound to `127.0.0.1` loopback via `docker-compose.override.private.yml`.

#### Compact Public / Cloud Checklist (`--environment public`)

Only apply these steps if deploying to a public server with a domain:

1. Point DNS `A` records for each subdomain to your server IP and open TCP ports `80` and `443`.
2. In `.env`, uncomment `DASHBOARD_HOSTNAME`, `N8N_HOSTNAME`, `WEBUI_HOSTNAME`, `LANGFLOW_HOSTNAME`, `SUPABASE_HOSTNAME`, `LANGFUSE_HOSTNAME`, `NEO4J_HOSTNAME`, and set `LETSENCRYPT_EMAIL=you@yourdomain.com`.
3. Update `NEXTAUTH_URL=https://langfuse.yourdomain.com`, `SUPABASE_PUBLIC_URL=https://supabase.yourdomain.com`, `API_EXTERNAL_URL=https://supabase.yourdomain.com/auth/v1`, and `SITE_URL=https://<your-app-url>`.
4. Lock down Langflow: uncomment `LANGFLOW_AUTO_LOGIN=false`, `LANGFLOW_SUPERUSER`, `LANGFLOW_SUPERUSER_PASSWORD`, and `LANGFLOW_SECRET_KEY`.
5. Keep `{$BIFROST_HOSTNAME}` commented in [`config/caddy/Caddyfile`](../config/caddy/Caddyfile) until you enable Bifrost dashboard auth inside the UI ([Step 3.3](#step-33--bifrost-ai-gateway-httplocalhost4000)); then uncomment the block in `config/caddy/Caddyfile` and `BIFROST_HOSTNAME` in `.env`.
6. Keep `{$OLLAMA_HOSTNAME}` and `{$SEARXNG_HOSTNAME}` commented out unless protected with authentication (neither has built-in auth).
7. Start with `python start_services.py --profile <profile> --environment public` (`docker-compose.override.public.yml` resets non-Caddy ports so only `:80` and `:443` are exposed; `stack-control` and `docker-socket-proxy` are not deployed).

---

### Step 1.9 — Minimal Pre-Boot `.env` Notes for Secondary Services

Even though we defer Neo4j, Langflow, and Qdrant UI configuration to [Part 4](#part-4--secondary-services-appendix-neo4j-langflow-qdrant), check these pre-boot items now:

- **Neo4j**: Already replaced with a random `neo4j/<password>` by `--init-env`. (If editing manually, set it before first boot — Neo4j applies `NEO4J_AUTH` **only when the `neo4j_data` volume is empty**, and `start_services.py --check` warns if left as `neo4j/password`.)
- **Langflow**: Nothing required in `.env` for `--environment private` (`LANGFLOW_AUTO_LOGIN` defaults to `true` in `docker-compose.override.private.yml` only; base Compose defaults to `false`). For public deployments, follow Step 1.8.
- **Qdrant**: Nothing required in `.env`.

---

## Part 2 — Preflight Validation & First Boot

### Step 2.1 — Run Read-Only Preflight Checks

Validate `.env`, secret formats, Git, Docker CLI/daemon, and Compose before creating or starting anything:

```bash
python start_services.py --check
```

Confirm:

- No `Error:` lines (exit code `0`).
- No unexpected `Warning:` lines about default secrets from `.env.example`.
- On a fresh clone, seeing *"Supabase checkout not yet cloned"* and *"SearXNG settings.yml not created yet"* is completely normal.

### Step 2.2 — Start the Stack (First Boot)

```bash
python start_services.py --profile <profile> # replace <profile> with `gpu-nvidia`, `gpu-amd`, `cpu`, or `none`
```

What happens automatically on first boot (expect several minutes for image & model downloads):

1. Validates `.env`, ensures `STACK_CONTROL_TOKEN` exists, and sparse-clones `./supabase/` (`docker/` only) from GitHub.
2. Normalizes Windows CRLF → LF line endings in `supabase/docker/volumes/pooler/pooler.exs`.
3. Writes a **scoped `supabase/docker/.env`** (LF line endings, `0600` on POSIX; only Supabase-referenced keys).
4. Ensures `data/` subdirectories exist and generates `data/runtime/bifrost/config.json` (from `config/bifrost/config.base.json`), `data/runtime/dashboard/config.json`, and `data/runtime/searxng/settings.yml` (from `config/searxng/settings-base.yml` with a random `secret_key`).
5. Runs a single dependency-ordered Docker Compose pass (`-p localai --remove-orphans`): waits for `db` healthy before Supabase services & `n8n`, `redis` healthy before `searxng` & Langfuse, and `postgres`/`clickhouse`/`minio` healthy before `langfuse-web`/`worker`.
6. Launches `ollama-pull-llama-*` to pull `DEFAULT_CHAT_MODEL` (`gemma4:e2b`) and `DEFAULT_EMBEDDING_MODEL` (`bge-m3`).
7. Refreshes `data/state/services-state.json` and prints `Dashboard available at: http://localhost:8090`.

Watch the model download finish with:

```bash
docker logs -f ollama-pull-llama
```

Press `Ctrl+C` once you see it exit cleanly (or check `docker ps -a --filter name=ollama-pull-llama` shows `Exited (0)`).

### Step 2.3 — Optionally Stop Secondary Services to Save RAM

Since this walkthrough defers **Neo4j**, **Langflow**, **Langfuse**, and **Qdrant**, you can stop them immediately (or leave them stopped from the Dashboard UI in Step 3.1):

```bash
python manage_services.py stop neo4j langflow langfuse qdrant
```

In private mode, `stack-control` saves this desired state to `data/state/services-state.json` and reconciles it automatically on future restarts (`RECONCILE_ON_START=true`). Shared `redis`, `caddy`, `db`, and `bifrost` are protected and never stopped by `manage_services.py`.

---

## Part 3 — In-App Configurations (Post-Boot, Dependency Order)

Configure the apps **in the order below** so each service's generated keys and URLs are ready for the next app.

### Internal Docker DNS Cheat-Sheet

> [!IMPORTANT]
> **Never use `localhost` or `127.0.0.1` inside container UIs** (Open WebUI, n8n, Bifrost, Langfuse). Inside Docker, `localhost` refers to the container itself — always use the **Internal Docker DNS** column below.

| Service | Host Browser URL (`private`) | Internal Docker DNS (Use Inside Apps) |
| :--- | :--- | :--- |
| **Dashboard (`caddy`)** | `http://localhost:8090` | `http://caddy:8090` |
| **Ollama** | `http://localhost:11434` | `http://ollama:11434` |
| **Bifrost AI Gateway** | `http://localhost:4000` | `http://bifrost:4000/v1` |
| **Open WebUI** | `http://localhost:8080` | `http://open-webui:8080` |
| **n8n** | `http://localhost:5678` | `http://n8n:5678` |
| **Supabase Studio / API** | `http://localhost:8000` | `http://kong:8000` *(Envoy alias)* |
| **Supabase Postgres** | `127.0.0.1:5432` (pooler `6543`) | `db:5432` |
| **SearXNG** | `http://localhost:8081` | `http://searxng:8080` |
| **Langfuse v4 Web** | `http://localhost:3000` | `http://langfuse-web:3000` |
| **MinIO S3 / Console** | `http://localhost:9011` *(API `9010`)* | `http://minio:9000` |

---

### Step 3.1 — Dashboard (`http://localhost:8090`)

1. Open `http://localhost:8090` in your browser.
2. Confirm the header shows **Local** mode (detected from Caddy `/config.json`), your configured **Profile** badge (`STACK_PROFILE`), and the **Detected** Ollama profile badge (matching with `✓` or warning in amber on mismatch).
3. Review the **live usage summary** (active containers, stack RAM, total CPU, Ollama VRAM via `/api/ps`, and ComfyUI VRAM via `/system_stats`). Adjust the **Auto** refresh selector (`15s / 30s / 60s / Off`, saved in browser storage and paused when the tab is hidden) and toggle **Light / Dark** theme anytime.
4. Each service has a **single unified card** with live CPU/RAM metrics, status, links, saved state, and inline **Start / Stop** controls for all 8 optional groups (`neo4j`, `langflow`, `qdrant`, `langfuse`, `open-webui`, `n8n`, `supabase-extras`, and `comfyui`). Core services (`ollama`, `bifrost`, `supabase-core`, `searxng`) are protected and never stopped.
5. Expand **Quick Reference** anytime for one-click copy of stack commands (automatically using your configured profile for `docker compose ... down`) and internal Docker DNS addresses.

---

### Step 3.2 — Langfuse v4 (`http://localhost:3000`) & MinIO (`http://localhost:9011`)

*(Complete this step before Bifrost if you want LLM tracing/observability enabled right away. If you don't need tracing yet, skip to [Step 3.3](#step-33--bifrost-ai-gateway-httplocalhost4000) and stop the `langfuse` group via `python manage_services.py stop langfuse` to save up RAM.)*

1. **Initial Account, Org & Project** *(skip if you used `LANGFUSE_INIT_*` in Step 1.6)*:
   - Open `http://localhost:3000` and click **Sign Up** to create your local admin user.
   - Create an **Organization** (e.g., `MyHub`) and a **Project** (e.g., `LocalAI`).
2. **Generate Project API Keys**:
   - Go to **Project Settings → API Keys → Create new API keys**.
   - Copy both raw values carefully:
     - **Public Key (`LANGFUSE_PUBLIC_KEY`)**: in Langfuse v4 this is your **Project ID** (e.g., a 25-character alphanumeric ID — it does **not** start with `pk-lf-`; legacy/headless-init `pk-lf-...` keys are also accepted).
     - **Secret Key (`LANGFUSE_SECRET_KEY`)**: starts with **`sk-lf-`** (shown only once — save it immediately).
3. **Paste Raw Keys into `.env` and Apply (No Base64 Required)**:
   - Open your root `.env` and set both raw values:

     ```env
     BIFROST_LANGFUSE_PUBLIC_KEY=<your-langfuse-public-key>
     BIFROST_LANGFUSE_SECRET_KEY=sk-lf-<your-langfuse-secret-key>
     ```

   - Run the automated apply helper (validates both keys, sets `otel.enabled: true` in generated `data/runtime/bifrost/config.json`, seeded from [`config/bifrost/config.base.json`](../config/bifrost/config.base.json), and recreates only `bifrost` if it is running):

     ```bash
     python start_services.py --apply-langfuse
     ```

     *(Add `--dry-run` first if you want to preview the changes without modifying files or restarting `bifrost`.)*
   - Verify with preflight checks:

     ```bash
     python start_services.py --profile <profile> --check
     ```

     *(Confirm there are no Langfuse/Bifrost key or `otel.enabled` sync warnings.)*
   <br>
   *Sources: [Langfuse OpenTelemetry Ingestion](https://langfuse.com/integrations/native/opentelemetry) · [Bifrost Observability - Langfuse](https://docs.getbifrost.ai/features/observability/otel#langfuse)*

4. **Optional — Add an LLM Connection** (for Langfuse Playground / LLM-as-a-Judge):
   - Go to **Project Settings → LLM Connections → Add LLM Connection**.
   - Use OpenAI-compatible base URL `http://bifrost:4000/v1` (with a Virtual Key created in Step 3.3) or `http://ollama:11434/v1`. Both `ollama` and `bifrost` are already allowed by `LANGFUSE_LLM_CONNECTION_WHITELISTED_HOST`.
5. **Optional — MinIO Console Inspection**:
   - Open `http://localhost:9011`, sign in with username `minio` and your `MINIO_ROOT_PASSWORD`, and verify the `langfuse` bucket exists (used for event uploads and `> 2 MiB` overflow payloads).

---

### Step 3.3 — Bifrost AI Gateway (`http://localhost:4000`)

Bifrost is your unified OpenAI-compatible gateway (`http://bifrost:4000/v1`), storing config and logs in SQLite (`bifrost_data` volume).

1. Open `http://localhost:4000`.
2. **Verify Pre-Wired Ollama Provider**:
   - Open **Providers** and confirm `ollama` is already configured (seeded from [`config/bifrost/config.base.json`](../config/bifrost/config.base.json) → generated `data/runtime/bifrost/config.json`) pointing to `http://ollama:11434` with wildcard models `["*"]`.
3. **Add Cloud Providers (Required)**:
   - Add API keys for any external providers you use (OpenAI, Anthropic, Google Gemini, OpenRouter, etc.). They are stored encrypted in `bifrost_data/config.db` using `BIFROST_ENCRYPTION_KEY`.
4. **Create Virtual Keys**:
   - Go to **Virtual Keys** and create dedicated keys for each client app (e.g., `open-webui`, `n8n`), assigning allowed providers/models and optional budgets or rate limits.
   - Copy these Virtual Keys — you will use them in Open WebUI (Step 3.4) and n8n (Step 3.5).
5. **Enable Dashboard Auth / Security**:
   - Configure authentication in Bifrost **Security** settings (mandatory before ever exposing `BIFROST_HOSTNAME` in `Caddyfile`).
6. **Optional — Verify Langfuse v4 OTel Tracing**:
   - If you completed Step 3.2 and ran `python start_services.py --apply-langfuse`, `otel.enabled` in generated `data/runtime/bifrost/config.json` is already set to `true` and `bifrost` was already recreated with `Authorization: Bearer <secret>` + `langfuse-project-id: <public>` headers.
   - Send a test request through `http://bifrost:4000/v1` (or via Open WebUI / n8n after Steps 3.4–3.5) and confirm a trace appears in Langfuse (`http://localhost:3000`).

> [!TIP]
> If you stop the optional `langfuse` group later to save RAM, clear/comment both `BIFROST_LANGFUSE_PUBLIC_KEY` and `BIFROST_LANGFUSE_SECRET_KEY` in `.env` and run `python start_services.py --apply-langfuse` to flip `otel.enabled` back to `false` and recreate `bifrost`.

---

### Step 3.4 — Open WebUI (`http://localhost:8080`)

1. Open `http://localhost:8080` and create the **first local Admin account**.
2. **Verify Default Local Models (Ollama)**:
   - Confirm your configured `DEFAULT_CHAT_MODEL` (default: `gemma4:e2b` in `.env`, mapped to `DEFAULT_MODELS` in Open WebUI) appears in the model selector once `ollama-pull-llama` finishes.
   - Open **Admin Panel → Settings → Documents / Embeddings** and verify the embedding engine is `ollama` with your configured `DEFAULT_EMBEDDING_MODEL` (default: `bge-m3` in `.env`, mapped to `EMBEDDING_MODEL` in Open WebUI).
   - *(You can customize both model names in `.env` before first boot in [Step 1.4](#step-14--ollama--open-webui-local-models--chat-ui). If you change them later, re-run `start_services.py` or pull via `docker exec ollama ollama pull <model>`, and update the active default inside Open WebUI's UI because `webui.db` persists first-boot settings.)*
3. **Connect Bifrost Gateway (Local + Cloud Models in One Place)**:
   - Open **Admin Panel → Settings → Connections → OpenAI API**.
   - Click **+** to add a connection:
     - **URL**: `http://bifrost:4000/v1`
     - **API Key**: your `open-webui` Bifrost Virtual Key from Step 3.3
   - Save and verify models load in the chat dropdown.
4. **Enable SearXNG Web Search**:
   - Open **Admin Panel → Settings → Web Search**.
   - Toggle **Enable Web Search** on.
   - **Web Search Engine**: `searxng`
   - **Searxng Query URL**: `http://searxng:8080/search?q=<query>&format=json`
   - Save and run a quick chat prompt with **Web Search** toggled on.
5. **Note on `PersistentConfig`**: Open WebUI persists settings in `webui.db` (`open-webui` volume); after first boot, changes made in the UI take precedence over `.env`.

---

### Step 3.5 — n8n (`http://localhost:5678`)

1. Open `http://localhost:5678` and create your **local Owner account** (skip or dismiss the optional paid license prompt).
2. Open **Overview → Credentials → Create Credential** and set up the core connections using **internal Docker DNS**:

   | Credential Type | Field Values |
   | :--- | :--- |
   | **Ollama** | Base URL: `http://ollama:11434` |
   | **External LLM APIs (via Bifrost by OpenAI Connector)** | Base URL: `http://bifrost:4000/v1` · API Key: your `n8n` Bifrost Virtual Key |
   | **Postgres** | Host: `db` · Port: `5432` · Database: `postgres` · User: `postgres` · Password: `POSTGRES_PASSWORD` from `.env` · SSL: `disable` |
   | **Supabase** | Host: `http://kong:8000` · Service Role Secret: `SERVICE_ROLE_KEY` from `.env` *(or `ANON_KEY` for scoped RLS access)* |
   | **SearXNG (HTTP Request)** | Method: `GET` · URL: `http://searxng:8080/search?q={{ encodeURIComponent($json.query) }}&format=json` |

3. **Local Files for RAG / Automation**:
   - Host folder `${DATA_DIR:-./data}/shared` (`inbox/`, `media/`, `projects/`, `vault/`) is mounted inside n8n at `/data/shared` (and `${DATA_DIR:-./data}/services/n8n/backup` at `/backup`).
   - `NODES_EXCLUDE=[]` is pre-configured so `LocalFileTrigger` and `ExecuteCommand` nodes work out of the box in n8n v2+.

---

### Step 3.6 — Supabase Studio (`http://localhost:8000`)

1. Open `http://localhost:8000` and enter your Basic Auth credentials (`DASHBOARD_USERNAME` and `DASHBOARD_PASSWORD` from `.env`).
2. **Enable `pgvector` (for RAG / Embeddings in Postgres)**:
   - Open **Database → Extensions**, search for `vector`, and toggle it **on** (or run `create extension if not exists vector;` in **SQL Editor**).
3. **Important Schema Note**:
   - n8n stores its tables in the dedicated `n8n_schema` schema of this same `db` instance (configured via `DB_POSTGRESDB_SCHEMA=n8n_schema` under `x-n8n` in `docker-compose.yml`, with `PUBLIC` privileges revoked and **not** exposed in `PGRST_DB_SCHEMAS`). On a **fresh database**, create the schema before starting `n8n` (`CREATE SCHEMA IF NOT EXISTS n8n_schema;`).
   - **Do not rename the `public` schema itself** (`ALTER SCHEMA public RENAME TO ...`): Supabase's `supabase/docker/volumes/db/privileges.sql`, PostgREST (`PGRST_DB_SCHEMAS=public,graphql_public` and `PGRST_DB_EXTRA_SEARCH_PATH=public`), Studio, and client SDKs all expect `public` to exist. Use `public` (or another dedicated schema) for your own app/RAG tables.
4. **Storage & Auth**:
   - Create Storage buckets under **Storage** if your workflows store files/documents.
   - Manage Auth users, redirect URLs, and email templates under **Authentication**.

---

### Step 3.7 — SearXNG (`http://localhost:8081`)

SearXNG has **no admin UI**. It is already pre-configured with `valkey://redis:6379/0` and JSON API output.

1. Verify the health and JSON API from your terminal:

   **PowerShell (Windows):**

   ```powershell
   curl.exe -sS http://localhost:8081/healthz
   curl.exe -sS -H "X-Forwarded-For: 127.0.0.1" "http://localhost:8081/search?q=localai&format=json" | Select-Object -First 10
   ```

   **Bash (Linux / macOS / Git Bash):**

   ```bash
   curl -sS http://localhost:8081/healthz
   curl -sS -H "X-Forwarded-For: 127.0.0.1" "http://localhost:8081/search?q=localai&format=json" | head -c 500
   ```

2. To customize search engines, language defaults, or safe search later, edit `data/runtime/searxng/settings.yml` (gitignored, generated on first boot) and restart SearXNG:

   ```bash
   docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml restart searxng
   ```

---

## Part 4 — Secondary Services Appendix (Neo4j, Langflow, Qdrant, ComfyUI)

These optional services are deferred from the main walkthrough. Enable any of them anytime without editing `docker-compose.yml`:

| Service | Start Command | Local URL | Internal Docker DNS | Minimal Notes When Enabling Later |
| :--- | :--- | :--- | :--- | :--- |
| **Neo4j** | `python manage_services.py start neo4j` | `http://localhost:7474` | `neo4j:7474` / `bolt://neo4j:7687` | Uses `NEO4J_AUTH` set in Step 1.9 (applied only when the `neo4j_data` volume is empty). RAM capped at `1G` (heap `256M–512M`, pagecache `256M`). |
| **Langflow** | `python manage_services.py start langflow` | `http://localhost:7860` | `http://langflow:7860` | Uses local SQLite (`langflow` volume, capped at `2G` RAM / `2.0` CPUs). Configure Global Variables in UI (Bifrost Virtual Key, `http://bifrost:4000/v1`). For optional Langfuse tracing, set `LANGFLOW_LANGFUSE_PUBLIC_KEY` and `LANGFLOW_LANGFUSE_SECRET_KEY` in `.env` (leave `LANGFUSE_BASE_URL` unset or `http://langfuse-web:3000`) and recreate `langflow`. |
| **Qdrant** | `python manage_services.py start qdrant` | `http://localhost:6333/dashboard` | `http://qdrant:6333` *(gRPC `6334`)* | No API key configured by default (`qdrant_storage` volume). Create collections directly from n8n/Langflow or the dashboard. Local-only (not routed through Caddy). |
| **ComfyUI** | `python manage_services.py start comfyui` | `http://localhost:8188` | `http://comfyui:8188` | Profile-scoped (`gpu-nvidia`, `gpu-amd`, `cpu`; skipped on `none`). Stopped by default (`desired=False`). Live VRAM appears in Dashboard and `manage_services.py metrics` via `GET /system_stats` only while running. |

Check status or stop them again at any time:

```bash
python manage_services.py status
python manage_services.py stop neo4j langflow qdrant comfyui
```

### ComfyUI Setup, Multi-GPU, Storage & Open WebUI Integration

1. **Multi-GPU vs. Single Dedicated GPU (`.env`)**:
   - **Both GPUs (`ComfyUI-MultiGPU`)**: Set `COMFYUI_GPU_COUNT=all`, `COMFYUI_INSTALL_MULTIGPU=true`, and list GPU UUIDs (or indices) in `COMFYUI_CUDA_VISIBLE_DEVICES` (primary GPU first so it maps to `cuda:0`, e.g., RTX 5060 Ti followed by RTX 3060).
   - **Single GPU only (e.g., RTX 5060 Ti)**: Keep `COMFYUI_GPU_COUNT=all` (or `1`) and set `COMFYUI_CUDA_VISIBLE_DEVICES=<5060-ti-uuid>`. Leave it empty or commented to expose all GPUs (safely unset by `config/comfyui/entrypoint-wrapper.sh`).
   - **Image tag pins**: Override `COMFYUI_NVIDIA_TAG` (default `cu130-megapak-pt211`), `COMFYUI_AMD_TAG` (default `rocm`), or `COMFYUI_CPU_TAG` (default `cpu`) in `.env`.
   - **Public exposure**: `{$COMFYUI_HOSTNAME}` stays commented out in `config/caddy/Caddyfile` by default because ComfyUI has no built-in authentication. Protect it behind auth before uncommenting.
2. **Model Storage (`ext4` Volume vs. Windows Explorer Drop-In)**:
   - Heavy checkpoints, diffusion models, LoRAs, and VAEs downloaded inside ComfyUI or ComfyUI-Manager belong in the WSL2 `ext4` named volume **`comfyui_models`** (`/root/ComfyUI/models`) for fast loading.
   - For quick Windows Explorer drop-in, copy files into `data/shared/media/models/<subfolder>/` (`checkpoints`, `diffusion_models`, `loras`, `vae`, `text_encoders`, `controlnet`, `upscale_models`, `embeddings`), mounted read-only at `/shared_models` via `config/comfyui/extra_model_paths.yaml` (`is_default: false`).
   - Generated artifacts and workflows live in `data/shared/media/{input,output,workflows}` and are immediately visible to `n8n` at `/data/shared/media/...`.
3. **Windows / WSL2 Performance Tuning**:
   - Ensure `%USERPROFILE%\.wslconfig` allocates enough RAM/swap for large diffusion models (see [Step 0.3](#03-windows-only--recommended-wsl-2-memory-limits)).
   - In **NVIDIA Control Panel → Manage 3D Settings**, set **CUDA - Sysmem Fallback Policy → Prefer No Sysmem Fallback** to prevent silent slow spillover from VRAM into system RAM on Windows display GPUs.
   - If you hit pinned-memory allocation errors or sluggish offload under WSL2, add `--disable-pinned-memory` to `COMFYUI_CLI_ARGS` in `.env` and recreate `comfyui-gpu`.
4. **Open WebUI Image Generation Integration**:
   - `open-webui` is pre-wired (without `depends_on: comfyui`, so Open WebUI starts normally even while ComfyUI is stopped): `ENABLE_IMAGE_GENERATION=true`, `IMAGE_GENERATION_ENGINE=comfyui`, `COMFYUI_BASE_URL=http://comfyui:8188`.
   - In ComfyUI, enable **Dev Mode Options** in Settings, build/test your workflow, then click **Export (API)** to download the API-format JSON.
   - In Open WebUI (**Admin Panel → Settings → Images**), confirm the ComfyUI base URL is `http://comfyui:8188`, upload the API-format workflow JSON, and map the prompt/model/size node IDs before saving.

---

## Part 5 — Day-2 Operations, Updates, Replication & Troubleshooting

### 5.1 End-to-End Verification Checklist

- [ ] `python start_services.py --profile <profile> --check` exits `0` with no unintended warnings.
- [ ] `http://localhost:8090` loads in **Local** mode, **Refresh** displays live container metrics, and inline **Start** / **Stop** controls on each service card work.
- [ ] `ollama-pull-llama` exited `0` (`DEFAULT_CHAT_MODEL` / `DEFAULT_EMBEDDING_MODEL`, default `gemma4:e2b` and `bge-m3`, are pulled).
- [ ] `http://localhost:4000` shows `ollama` provider healthy and your Virtual Keys created.
- [ ] `http://localhost:8080` chats with your `DEFAULT_CHAT_MODEL` (default `gemma4:e2b`), lists Bifrost models, and returns **SearXNG Web Search** results.
- [ ] `http://localhost:5678` tests green on Ollama, Bifrost (OpenAI), Postgres (`db:5432`), and Supabase (`http://kong:8000`) credentials.
- [ ] `http://localhost:8000` logs in with `DASHBOARD_USERNAME` / `DASHBOARD_PASSWORD` and displays schemas/extensions.
- [ ] `http://localhost:8081/search?q=test&format=json` returns HTTP `200` JSON results.
- [ ] *(If Langfuse OTel enabled)* A chat request routed through `http://bifrost:4000/v1` creates a trace in `http://localhost:3000`.
- [ ] `git status` stays clean after normal boots and `--apply-langfuse`.

### 5.2 Common Day-2 Commands

For the compact command list, see [README.md → Day-2 Commands](../README.md#day-2-commands). Common extras:

```bash
# Preview or apply saved desired state from data/state/services-state.json
python manage_services.py sync --apply-desired --dry-run
python manage_services.py sync --apply-desired

# Re-sync Bifrost Langfuse OTel config (preview with --dry-run)
python start_services.py --apply-langfuse --dry-run
python start_services.py --apply-langfuse

# Pull updated container images & restart (uses STACK_PROFILE from .env)
python start_services.py --upgrade --update-supabase

# Stop the whole stack (private mode; replace 'localai' if COMPOSE_PROJECT_NAME is set in .env)
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <profile> down --remove-orphans
```

### 5.3 Managing Updates (Images, Supabase & Safe Upgrades)

Images are split into **pinned** (stateful/critical) and **rolling** channels so routine upgrades do not trigger unexpected migrations or permission drift.

| Category | Services / Source | Strategy | How to Update |
| :--- | :--- | :--- | :--- |
| **Pinned stateful / critical** | `n8n` (`N8N_VERSION`), `neo4j` (`NEO4J_VERSION`), `qdrant` (`QDRANT_VERSION`), `bifrost` (`BIFROST_VERSION`), `langflow` (`LANGFLOW_VERSION`), `docker-socket-proxy` (`DOCKER_SOCKET_PROXY_VERSION`) | Version variable in `docker-compose*.yml` (override in `.env` or bump default) | Review release notes → back up → bump tag → `python start_services.py --upgrade` |
| **Major/minor pinned** | `langfuse` (`4`), `clickhouse` (`26.8-alpine`), `postgres` (`17`), `valkey` (`8-alpine`), `caddy` (`2-alpine`), `python` (`3.12-alpine`) | Fixed tag in `docker-compose*.yml` | Patch updates pull with `--upgrade`; change major/minor only with migration guide |
| **Rolling upstream** | `ollama`, `open-webui` (`:main`), `searxng`, `minio` | Tracks upstream channel | `python start_services.py --upgrade` |
| **Supabase Compose** | `./supabase/docker/` sparse checkout | Explicit opt-in (`--update-supabase`) | Back up `db` & `db-config` → `python start_services.py --upgrade --update-supabase` |
| **Repository updates** | `git pull` on this repo | Scripts, templates, Compose & dashboard | `git pull` → `python start_services.py --check` → `python start_services.py` |

#### Safe Upgrade Workflow

1. **Read release notes** for any pinned or major-version bump (schema migrations, deprecated env vars).
2. **Back up stateful stores** (never mix the two Postgres instances):
   ```bash
   docker ps --format "{{.Names}}\t{{.Image}}" > pre-upgrade-images.txt
   docker exec supabase-db pg_dumpall -U postgres > backup-supabase-db.sql
   docker exec langfuse-postgres pg_dumpall -U postgres > backup-langfuse-db.sql
   docker exec n8n n8n export:workflow --all --output=/backup/workflows.json
   ```
   Briefly stop containers before snapshotting `neo4j_data`, `bifrost_data`, `langflow`, `qdrant_storage`, `open-webui`, `langfuse_minio_data`, or `db-config` (`pgsodium` key).
3. **Bump the tag**: override in `.env` (quick single-host test) or update the default in `docker-compose.yml` / `docker-compose.override.private.yml` (and `.env.example` comment) so all replicas stay aligned. For strict `docker-socket-proxy` pinning, inspect its digest (`docker image inspect tecnativa/docker-socket-proxy:lts --format "{{index .RepoDigests 0}}"`) and pin by `@sha256:...`.
4. **Apply & verify**:
   ```bash
   python start_services.py --check
   python start_services.py --upgrade                  # add --update-supabase only when intended
   python manage_services.py metrics
   docker logs --tail 50 bifrost n8n langfuse-web supabase-db
   ```
   `--remove-orphans` cleans up stale containers when switching `private ↔ public` or Ollama profiles. `--update-supabase` resets `pooler.exs` before `git pull`; keep custom overrides outside `supabase/`.

#### Rollback Procedure

1. Revert the tag in `.env` / `docker-compose*.yml` (or previous Git commit) and run `python start_services.py` (without `--upgrade`).
2. If an automatic database migration already ran and the older image refuses to start, restore the matching pre-upgrade backup before starting the older version.

### 5.4 Replicating Your Configuration (Fresh Machine / Clean Rebuild)

| Layer | Examples | Tracked in Git? | How It Is Replicated |
| :--- | :--- | :--- | :--- |
| **1. Declarative config** | `docker-compose*.yml`, `config/caddy/`, `config/bifrost/config.base.json`, `config/searxng/settings-base.yml`, `config/langfuse/clickhouse/*.xml`, `dashboard/` | **Yes** | `git clone` / `git pull` |
| **2. Generated runtime** | `data/runtime/bifrost/config.json`, `data/runtime/dashboard/config.json`, `data/runtime/searxng/settings.yml`, `supabase/docker/.env`, `supabase/` | No (`.gitignore`) | Regenerated by `python start_services.py` |
| **3. Secrets & state** | `.env`, `data/state/services-state.json` | No (`.gitignore`) | Password manager / backup (or `--init-env` for a fresh install) |
| **4. Persisted data** | `db` + `db-config` + `storage/`, Langfuse stores, `bifrost_data`, `langflow`, `n8n_storage`, `open-webui`, `ollama_storage`, `neo4j_data`, `neo4j_logs`, `qdrant_storage`, `data/shared/`, `data/services/n8n/backup/` | No | Restore from backups (see [folders-and-volumes.md](folders-and-volumes.md)) |

- **Config-only rebuild**: clone repo → restore `.env` (or run `python start_services.py --init-env --profile <profile> --check`) → optionally copy `data/state/services-state.json` and `data/services/n8n/backup/` → run `python start_services.py` → complete [Part 3](#part-3--in-app-configurations-post-boot-dependency-order) (or import workflows & re-run `--apply-langfuse`).
- **Full data migration**: clone the same commit → copy `.env` (immutable secrets!) and `services-state.json` → restore bind mounts and `localai_*` volumes (**especially `db-config`** and `supabase/docker/volumes/db/data/`) → run `--check`, then `python start_services.py`.

### 5.5 Separate Data Stores (Backup Awareness)

Never mix backups or migrations between these separate stores (full inventory in [docs/folders-and-volumes.md](folders-and-volumes.md)):

- **`db` (`supabase-db`)**: Supabase (`public` schema) + n8n (isolated `n8n_schema` via `DB_POSTGRESDB_SCHEMA=n8n_schema`; never rename `public`). *Optional public hardening*: use a dedicated least-privilege Postgres role for `n8n` instead of `postgres`.
- **`postgres` (`langfuse-postgres`)**: Langfuse v4 only (`postgres:17`, host `127.0.0.1:5433`).
- **`bifrost_data` volume**: Bifrost SQLite (`config.db`, `logs.db`).
- **`langflow` volume**: Langflow SQLite (`langflow.db`).
- **`clickhouse` / `minio` / `valkey-data` / `n8n_storage` / `open-webui` / `ollama_storage`**: Each in its own named Docker volume.

### 5.6 Troubleshooting

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `Error: ENCRYPTION_KEY in .env must be a 64-character hex string` | Placeholder or wrong length | Generate with `python -c "import secrets; print(secrets.token_hex(32))"`. |
| `Error: POSTGRES_PASSWORD ... unsupported URI/interpolation characters` | Contains `@`, `%`, `:`, `/`, `$`, `?`, `#`, `&`, or whitespace | Replace with a hex/alphanumeric password before first boot. |
| `Error: CUDA_VISIBLE_DEVICES is set to an empty string` | `CUDA_VISIBLE_DEVICES=""` hides all GPUs | Comment out the line to use all GPUs, or set indices (e.g., `0`). |
| `STACK_CONTROL_TOKEN` missing or `401` on `/api/control/*` | Calling `stack-control` directly without token | Run `python start_services.py` (auto-generates token and injects via Caddy). |
| Connection refused inside n8n / Open WebUI / Langflow | Used `http://localhost:...` inside a container | Switch to the **Internal Docker DNS** address (`http://ollama:11434`, `http://bifrost:4000/v1`, `db:5432`, `http://kong:8000`, `http://searxng:8080`, `http://langfuse-web:3000`). |
| `BIFROST_LANGFUSE_AUTH` deprecated / OTel 401 errors | Using legacy Base64 `BIFROST_LANGFUSE_AUTH`, swapped keys, or wrong secret prefix | Remove `BIFROST_LANGFUSE_AUTH`, set raw `BIFROST_LANGFUSE_PUBLIC_KEY` (v4 Project ID or `pk-lf-...`) and `BIFROST_LANGFUSE_SECRET_KEY` (`sk-lf-...`) in `.env`, and run `python start_services.py --apply-langfuse`. |
| Bifrost OTel enabled but no traces appear | `otel.enabled` still `false` in generated `data/runtime/bifrost/config.json`, or `langfuse` group is stopped | Start `langfuse` (`python manage_services.py start langfuse`) and run `python start_services.py --apply-langfuse`. |
| Open WebUI ignores new `DEFAULT_MODELS` in `.env` | Already initialized in `webui.db` (`PersistentConfig`) | Change the default model in Open WebUI **Admin Panel → Settings**. |
| SearXNG restart loop on Linux | Container cannot write `data/runtime/searxng/settings.yml` | Run `chmod 755 data/runtime/searxng` and restart `searxng`. |
| `supabase/` files missing or corrupted | Interrupted first clone | Back up `supabase/docker/volumes/db/data` first if initialized! On an empty clone, delete `./supabase/` and re-run `python start_services.py --profile <profile>`. |
| `services-state.json.corrupt.<ts>` created on boot | Malformed JSON in `data/state/services-state.json` | Startup reconcile skipped auto-start for safety; inspect the file or run `python manage_services.py sync`. |
| Supabase Auth/DB fails after changing `POSTGRES_PASSWORD` | Old volume initialized with previous password | Revert to the original password to keep data — or on a fresh disposable install, wipe `supabase/docker/volumes/db/data` and restart. |
