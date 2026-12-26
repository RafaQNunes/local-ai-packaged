# Self-hosted AI Package

**Self-hosted AI Package** is an open, docker compose template that
quickly bootstraps a fully featured Local AI and Low Code development
environment including Ollama for your local LLMs, Open WebUI for an interface to chat with your N8N agents, and Supabase for your database, vector store, and authentication. 

This is Cole's version with a couple of improvements and the addition of Supabase, Open WebUI, LiteLLM Proxy, Langflow, Neo4j, Langfuse, SearXNG, and Caddy!
Pre-built RAG AI Agent workflows from the video are archived locally in the git-ignored `archive/n8n/backup/workflows/` folder (if present) - see [Importing Starter Workflows](#importing-starter-workflows) for setup instructions.

**IMPORTANT**: Supabase has updated a couple environment variables so you may have to add some new default values in your .env that I have in my .env.example if you have had this project up and running already and are just pulling new changes. Specifically, you need to add "POOLER_DB_POOL_SIZE=5" to your .env. This is required if you have had the package running before June 14th.

**February 26th, 2026 Update**: The latest Supabase storage container (`storage-api v1.37.8`) now requires several new environment variables. If you have already been running the Local AI Package and are pulling new changes, you need to add the following to your `.env` file:

```bash
GLOBAL_S3_BUCKET=stub
REGION=stub
STORAGE_TENANT_ID=stub
S3_PROTOCOL_ACCESS_KEY_ID=625729a08b95bf1b7ff351a663f3a23c
S3_PROTOCOL_ACCESS_KEY_SECRET=850181e4652dd023b7a98c58ae0d2d34bd487ee0cc3254aed6eda37307425907
```

These are already included in the `.env.example`, so if you are setting up for the first time you just need to copy them over. The `stub` values work fine for local file-based storage. Without these variables, the Supabase storage container will crash on startup with a "Region is missing" error.

**December 25th, 2026 Update (LiteLLM Gateway)**: **LiteLLM Proxy (`v1.115.1`)** is now included as the centralized OpenAI-compatible AI gateway, storing encrypted provider API keys and virtual key usage inside an isolated `litellm` schema in Supabase Postgres (`supabase-db`) via a dedicated non-superuser role (`litellm_app`). If you are pulling these changes onto an existing `.env`, add the following variables before running `start_services.py` (generate unique random values; do not use `@`, `%`, `:`, or `/` in `LITELLM_DB_PASSWORD`):

```bash
LITELLM_MASTER_KEY=sk-<generate-64-hex>
LITELLM_SALT_KEY=sk-<generate-64-hex>
LITELLM_DB_PASSWORD=<uri-safe-password>
LITELLM_UI_USERNAME=admin
LITELLM_UI_PASSWORD=<strong-ui-password>
# Optional: paste a LiteLLM Virtual Key for Open WebUI (NEVER use LITELLM_MASTER_KEY)
OPEN_WEBUI_LITELLM_KEY=
```

See [LiteLLM Gateway (`manage_litellm.py`)](#litellm-gateway-manage_litellmpy) below for backup, restore, and key export commands.

**December 26th, 2026 Update (Langfuse v4 + Low-RAM Tuning)**: **Langfuse** has been upgraded to **v4** (`langfuse/langfuse:4`, `langfuse/langfuse-worker:4`, and `clickhouse/clickhouse-server:26.8-alpine`) with a **`4.25G` total RAM ceiling** (`langfuse/clickhouse/` XML overrides + MinIO overflow offloading for payloads `> 2 MiB`) and opt-in `langfuse_otel` / Langflow tracing hooks. See [docs/langfuse-v4-observability.md](docs/langfuse-v4-observability.md) for the clean-start cutover steps and integration guide (LiteLLM, Langflow, Open WebUI, n8n).

## Important Links

- [Original Local AI Package](https://github.com/coleam00/local-ai-packaged/)  from Colen Medim

- [Original Local AI Starter Kit](https://github.com/n8n-io/self-hosted-ai-starter-kit) by the n8n team

- [Langfuse v4 Observability & Low-RAM Guide](docs/langfuse-v4-observability.md) — clean-start cutover, ClickHouse XML tuning, and LiteLLM / Langflow / Open WebUI / n8n tracing setup

- [Architecture & codebase map](docs/codebase-map/INDEX.md) — system diagrams, data flows, key files, immutable secrets, and backup/upgrade commands

- [WSL 2 config example](docs/.wslconfig.example) — sample memory/resource limits for Docker Desktop on Windows

![n8n.io - Screenshot](./assets/n8n-demo.gif)

Curated by <https://github.com/n8n-io> and <https://github.com/coleam00>, it combines the self-hosted n8n
platform with a curated list of compatible AI products and components to
quickly get started with building self-hosted AI workflows.

### Initial Dashboard Landing Page

A static, zero-dependency landing page is included in `dashboard/` and served automatically by Caddy:

- **Local (`--environment private`)**: Open `http://localhost:8090` (configurable via `DASHBOARD_PORT` in `.env`, bound strictly to `127.0.0.1:8090`) once containers are running, or open `dashboard/index.html` directly in your browser via `file://` while containers are stopped.
- **Online (`--environment public`)**: Set `DASHBOARD_HOSTNAME=hub.yourdomain.com` in `.env` and open `https://hub.yourdomain.com` (standard HTTPS port `443`; port `8090` is not exposed publicly).

The page reads `/config.json` from Caddy to auto-detect Local vs Online URLs, provides a manual mode toggle, lets you check service reachability on demand, and includes a quick-reference panel for stack commands and internal Docker DNS addresses.

### Optional Services Control (`manage_services.py`)

You can independently stop or start the four memory-intensive optional service groups (**`neo4j`**, **`langflow`**, **`qdrant`**, and **`langfuse`** — excluding shared **`redis`**, which stays running for SearXNG and n8n) without changing `docker-compose.yml` or `.env`:

```bash
python manage_services.py status                 # Inspect live state and refresh dashboard/state/services-state.json
python manage_services.py stop langfuse          # Stop langfuse-web/worker, then postgres/clickhouse/minio
python manage_services.py start langfuse         # Start data stores, wait for healthy, then start web/worker
python manage_services.py stop neo4j qdrant      # Stop specific groups independently
python manage_services.py stop all               # Stop all four optional groups
python manage_services.py start all              # Start all four optional groups
python manage_services.py sync --apply-desired   # Reconcile Docker to saved desired state
```

- `start_services.py` keeps **all services on by default** and performs only a non-blocking read-only snapshot refresh at the end of boot.
- In `--environment private`, `docker-compose.override.private.yml` adds `docker-socket-proxy` (restricted to container inspect/start/stop on an internal network) and `stack-control` (`python manage_services.py serve`), enabling individual **Start/Stop**, **Start All**, **Stop All**, **Sync**, and **Apply Saved** controls directly in the Dashboard (`http://localhost:8090`).
- In `--environment public`, neither `docker-socket-proxy`, `stack-control`, nor `/api/control/*` is deployed, and the Dashboard hides the control panel automatically.
- Runtime state is persisted locally in `dashboard/state/services-state.json` (gitignored).
- In `--environment private`, `docker-compose.override.private.yml` overrides `restart: unless-stopped` on `neo4j`, `langfuse-web`, `langfuse-worker`, `clickhouse`, and `minio` (keeping `docker-compose.yml` untouched) and sets `RECONCILE_ON_START=true` on `stack-control` so disabled services stay stopped and enabled services start to match `dashboard/state/services-state.json` across Docker restarts.
- Core services (`redis`, `caddy`, `db`, `litellm`, and `litellm-db-init`) are explicitly excluded from optional group control.

### LiteLLM Gateway (`manage_litellm.py`)

LiteLLM Proxy (`ghcr.io/berriai/litellm:v1.115.1`, running as `nonroot` UID `65532` with `cap_drop: ALL`) centralizes model routing, virtual keys, budgets, and provider credentials:

- **Local UI & API (`--environment private`)**: Admin UI at `http://localhost:4000/ui` (bound to `127.0.0.1:4000`); internal OpenAI-compatible DNS at `http://litellm:4000/v1`.
- **Public access (`--environment public`)**: Commented out in `Caddyfile` by default. Only uncomment `{$LITELLM_HOSTNAME}` after setting a strong `LITELLM_UI_PASSWORD`, `LITELLM_MASTER_KEY`, and `LITELLM_SALT_KEY`.
- **Isolated Supabase schema**: On startup, the oneshot `litellm-db-init` container runs `litellm/init-db.sh` to create the non-superuser role `litellm_app` and schema `litellm` in `supabase-db` (visible in Supabase Studio, revoked from `PUBLIC`/`anon`/`authenticated`/`service_role`, and isolated from core Supabase schemas).
- **Zero-config Ollama & Redis cache**: `litellm/config.yaml` uses wildcard routes (`ollama_chat/*` and `ollama/*`) so any pulled Ollama model works automatically, and reuses the shared Valkey/Redis container on DB `/1` for exact response caching (keeping SearXNG isolated on DB `/0`).
- **Supply-chain pinning**: Never switch `litellm` to `:latest`. After your first pull / `cosign` verification, pin the immutable `@sha256:...` digest in `docker-compose.yml`.

Use `manage_litellm.py` (stdlib-only Python) to back up, restore, or export data from the `litellm` schema (outputs go to gitignored `litellm/backups/` and `litellm/exports/`):

```bash
python manage_litellm.py backup                                       # Dump schema 'litellm' to litellm/backups/
python manage_litellm.py restore --input <dump.sql> --confirm         # Restore dump into supabase-db (supports --dry-run)
python manage_litellm.py export-keys                                  # Export masked models, credentials & virtual key metadata
python manage_litellm.py export-keys --include-secrets --format yaml  # Export decrypted provider API keys (YAML or JSON)
```

> [!IMPORTANT]
> Never rotate or lose `LITELLM_SALT_KEY` after registering models or credentials in the UI — it encrypts provider API keys at rest in the database. Note that LiteLLM **Virtual Keys** are stored as SHA-256 hashes and cannot be reversed by `export-keys`; use `manage_litellm.py backup` to preserve active virtual keys.

### What’s included

✅ [**Self-hosted n8n**](https://n8n.io/) - Low-code platform with over 400
integrations and advanced AI components

✅ [**Supabase**](https://supabase.com/) - Open source database as a service -
most widely used database for AI agents

✅ [**Ollama**](https://ollama.com/) - Cross-platform LLM platform to install
and run the latest local LLMs

✅ [**Open WebUI**](https://openwebui.com/) - ChatGPT-like interface to
privately interact with your local models and N8N agents

✅ [**LiteLLM Proxy**](https://docs.litellm.ai/) - OpenAI-compatible AI gateway
with virtual keys, budgets, Redis exact caching, and encrypted provider credentials
stored in Supabase Postgres (schema `litellm`)

✅ [**Langflow**](https://www.langflow.org/) - Visual low-code AI agent
and RAG builder that pairs very well with n8n

✅ [**Qdrant**](https://qdrant.tech/) - Open source, high performance vector
store with an comprehensive API. Even though you can use Supabase for RAG, this was
kept unlike Postgres since it's faster than Supabase so sometimes is the better option.

✅ [**Neo4j**](https://neo4j.com/) - Knowledge graph engine that powers tools like GraphRAG, LightRAG, and Graphiti 

✅ [**SearXNG**](https://searxng.org/) - Open source, free internet metasearch engine which aggregates 
results from up to 229 search services. Users are neither tracked nor profiled, hence the fit with the local AI package.

✅ [**Caddy**](https://caddyserver.com/) - Managed HTTPS/TLS for custom domains

✅ [**Langfuse v4**](https://langfuse.com/) - Open source LLM engineering platform for agent observability, evaluations, and prompt management (with Low-RAM ClickHouse tuning)

## Prerequisites

Before you begin, make sure you have the following software installed:

- [Python](https://www.python.org/downloads/) - Required to run the setup script
- [Git/GitHub Desktop](https://desktop.github.com/) - For easy repository management
- [Docker/Docker Desktop](https://www.docker.com/products/docker-desktop/) - Required to run all services

## Installation

Clone the repository and navigate to the project directory:

```bash
git clone -b stable https://github.com/coleam00/local-ai-packaged.git
cd local-ai-packaged
```

Before running the services, you need to set up your environment variables for Supabase following their [self-hosting guide](https://supabase.com/docs/guides/self-hosting/docker#securing-your-services).

1. Make a copy of `.env.example` and rename it to `.env` in the root directory of the project
2. Set the following required environment variables:

   ```bash
   ############
   # N8N Configuration
   ############
   N8N_ENCRYPTION_KEY=
   N8N_USER_MANAGEMENT_JWT_SECRET=

   ############
   # Supabase Secrets
   ############
   POSTGRES_PASSWORD=        # Avoid '@', '%', ':', and '/' characters
   JWT_SECRET=
   ANON_KEY=
   SERVICE_ROLE_KEY=
   DASHBOARD_USERNAME=
   DASHBOARD_PASSWORD=
   POOLER_TENANT_ID=

   ############
   # Supabase Storage (defaults work for local stub storage)
   ############
   GLOBAL_S3_BUCKET=stub
   REGION=stub
   STORAGE_TENANT_ID=stub
   S3_PROTOCOL_ACCESS_KEY_ID=
   S3_PROTOCOL_ACCESS_KEY_SECRET=

   ############
   # Neo4j Secrets
   ############   
   NEO4J_AUTH=

   ############
   # Langfuse credentials
   ############

   CLICKHOUSE_PASSWORD=
   MINIO_ROOT_PASSWORD=
   LANGFUSE_SALT=
   NEXTAUTH_SECRET=
   NEXTAUTH_URL=http://localhost:3000
   ENCRYPTION_KEY=           # Must be 64 hex chars (e.g. `openssl rand -hex 32`)

   ############
   # LiteLLM Gateway (persisted in Supabase schema 'litellm')
   ############
   LITELLM_MASTER_KEY=       # Must start with 'sk-' (never pass to client apps)
   LITELLM_SALT_KEY=         # Immutable >= 32 chars (encrypts provider API keys in DB)
   LITELLM_DB_PASSWORD=      # Avoid '@', '%', ':', and '/' characters
   LITELLM_UI_USERNAME=admin
   LITELLM_UI_PASSWORD=
   OPEN_WEBUI_LITELLM_KEY=   # Optional: paste a Virtual Key after first boot
   ```

> [!IMPORTANT]
> Make sure to generate secure random values for all secrets. Never use the example values in production.

3. Set the following environment variables if deploying to production (`--environment public`), otherwise leave commented:

   ```bash
   ############
   # Caddy Config
   ############

   DASHBOARD_HOSTNAME=hub.yourdomain.com
   N8N_HOSTNAME=n8n.yourdomain.com
   WEBUI_HOSTNAME=openwebui.yourdomain.com
   LANGFLOW_HOSTNAME=langflow.yourdomain.com
   SUPABASE_HOSTNAME=supabase.yourdomain.com
   LANGFUSE_HOSTNAME=langfuse.yourdomain.com
   NEO4J_HOSTNAME=neo4j.yourdomain.com
   LETSENCRYPT_EMAIL=you@yourdomain.com

   # Also update these for public deployments:
   NEXTAUTH_URL=https://langfuse.yourdomain.com
   LANGFLOW_AUTO_LOGIN=false
   LANGFLOW_SUPERUSER=admin
   LANGFLOW_SUPERUSER_PASSWORD=your_secure_password
   LANGFLOW_SECRET_KEY=your_random_secret_key

   # Optional (commented out in Caddyfile by default because they have no built-in auth):
   # OLLAMA_HOSTNAME=ollama.yourdomain.com
   # SEARXNG_HOSTNAME=searxng.yourdomain.com
   # Optional (commented out in Caddyfile by default; enable only with strong LITELLM_UI_PASSWORD):
   # LITELLM_HOSTNAME=litellm.yourdomain.com
   ```

---

The project includes a `start_services.py` script that handles starting both the Supabase and local AI services. The script accepts a `--profile` flag to specify which GPU configuration to use.

### For Nvidia GPU users

```bash
python start_services.py --profile gpu-nvidia
```

> [!NOTE]
> If you have not used your Nvidia GPU with Docker before, please follow the
> [Ollama Docker instructions](https://github.com/ollama/ollama/blob/main/docs/docker.mdx).

### For AMD GPU users on Linux

```bash
python start_services.py --profile gpu-amd
```

### For Mac / Apple Silicon users

If you're using a Mac with an M1 or newer processor, you can't expose your GPU to the Docker instance, unfortunately. There are two options in this case:

1. Run the starter kit fully on CPU:

   ```bash
   python start_services.py --profile cpu
   ```

2. Run Ollama on your Mac for faster inference, and connect to that from the n8n instance:

   ```bash
   python start_services.py --profile none
   ```

   If you want to run Ollama on your mac, check the [Ollama homepage](https://ollama.com/) for installation instructions.

#### For Mac users running OLLAMA locally

If you're running Ollama locally on your Mac (not in Docker, via `--profile none`), point Open WebUI to your host Ollama instance in `.env`:

```bash
OLLAMA_BASE_URL=http://host.docker.internal:11434
```

Additionally, after you see "Editor is now accessible via: <http://localhost:5678/>":

1. Head to <http://localhost:5678/home/credentials>
2. Click on "Local Ollama service"
3. Change the base URL to "<http://host.docker.internal:11434/>"

### For everyone else

```bash
python start_services.py --profile cpu
```

### The environment argument

The **start_services.py** script offers the possibility to pass one of two options for the environment argument, **private** (default environment) and **public**:

- **private:** you are deploying the stack in a safe environment, hence a lot of ports can be made accessible without having to worry about security
- **public:** the stack is deployed in a public environment, which means the attack surface should be made as small as possible. All ports except for 80 and 443 are closed

The stack initialized with

```bash
   python start_services.py --profile gpu-nvidia --environment private
   ```

equals the one initialized with

```bash
   python start_services.py --profile gpu-nvidia
   ```

## Deploying to the Cloud

### Prerequisites for the below steps

- Linux machine (preferably Ubuntu) with Nano, Git, and Docker installed

### Extra steps

Before running the above commands to pull the repo and install everything:

1. Run the commands as root to open up the necessary ports:
   - ufw enable
   - ufw allow 80 && ufw allow 443
   - ufw reload
   ---
   **WARNING**

   ufw does not shield ports published by docker, because the iptables rules configured by docker are analyzed before those configured by ufw. There is a solution to change this behavior, but that is out of scope for this project. Just make sure that all traffic runs through the caddy service via port 443. Port 80 should only be used to redirect to port 443.

   ---
2. Run the **start_services.py** script with the environment argument **public** to indicate you are going to run the package in a public environment. The script will make sure that all ports, except for 80 and 443, are closed down, e.g.

```bash
   python3 start_services.py --profile gpu-nvidia --environment public
   ```

3. Set up A records for your DNS provider to point your subdomains you'll set up in the .env file for Caddy
to the IP address of your cloud instance.

   For example, A record to point n8n to [cloud instance IP] for n8n.yourdomain.com

**NOTE**: If you are using a cloud machine without the "docker compose" command available by default, such as a Ubuntu GPU instance on DigitalOcean, run these commands before running start_services.py:

- `DOCKER_COMPOSE_VERSION=$(curl -s https://api.github.com/repos/docker/compose/releases/latest | grep 'tag_name' | cut -d'"' -f4)`
- sudo curl -L "<https://github.com/docker/compose/releases/download/${DOCKER_COMPOSE_VERSION}/docker-compose-linux-x86_64>" -o /usr/local/bin/docker-compose
- sudo chmod +x /usr/local/bin/docker-compose
- sudo mkdir -p /usr/local/lib/docker/cli-plugins
- sudo ln -s /usr/local/bin/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose

## Importing Starter Workflows

This package can optionally use pre-built n8n workflows (moved to the local git-ignored `archive/n8n/backup/workflows/` folder; not tracked in git). To import them:

1. Open n8n at <http://localhost:5678/> (or your custom domain if deployed to the cloud)
2. Go to your workflow list and click the three-dot menu or use **Import from File**
3. Select the JSON files from `archive/n8n/backup/workflows/` on your local machine (if you kept the archive)

For detailed instructions, see the [official n8n import/export documentation](https://docs.n8n.io/workflows/export-import/).

> [!NOTE]
> You'll need to create credentials for each workflow after importing. See step 3 in Quick Start below.

## ⚡️ Quick start and usage

The main component of the self-hosted AI starter kit is a docker compose file
pre-configured with network and disk so there isn’t much else you need to
install. After completing the installation steps above, follow the steps below
to get started.

1. Open <http://localhost:5678/> in your browser to set up n8n. You’ll only
   have to do this once. You are NOT creating an account with n8n in the setup here,
   it is only a local account for your instance!
2. Optionally import a workflow from the local git-ignored `archive/n8n/backup/workflows/` folder (see [Importing Starter Workflows](#importing-starter-workflows)), then open it from your workflow list.
3. Create credentials for every service:
   
   Ollama URL: <http://ollama:11434>

   Postgres (through Supabase): use DB, username, and password from .env. IMPORTANT: Host is 'db'
   Since that is the name of the service running Supabase

   Qdrant URL: <http://qdrant:6333> (API key can be whatever since this is running locally)

   Google Drive: Follow [this guide from n8n](https://docs.n8n.io/integrations/builtin/credentials/google/).
   Don't use localhost for the redirect URI, just use another domain you have, it will still work!
   Alternatively, you can set up [local file triggers](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.localfiletrigger/).
4. Select **Test workflow** to start running the workflow.
5. If this is the first time you’re running the workflow, you may need to wait
   until Ollama finishes downloading `qwen2.5:7b-instruct-q4_K_M` and `nomic-embed-text` (note: V1 workflows reference `llama3.1:latest` and V3 references `qwen2.5:14b-8k`, which require a manual `ollama pull` or updating the model name in the node). You can inspect the docker
   console logs to check on the progress.
6. Make sure to toggle the workflow as active and copy the "Production" webhook URL!
7. Open <http://localhost:8080/> in your browser to set up Open WebUI (note: <http://localhost:3000/> is Langfuse).
You’ll only have to do this once. You are NOT creating an account with Open WebUI in the 
setup here, it is only a local account for your instance!
8. *(Optional)* Go to Workspace -> Functions -> Add Function -> Give name + description then paste in
the code [published here on Open WebUI's site](https://openwebui.com/f/coleam/n8n_pipe/). (only needed if you want to chat with an n8n workflow inside Open WebUI instead of n8n's built-in chat UI).
9. Click on the gear icon and set the `n8n_url` to the internal Docker webhook URL for your workflow (e.g., `http://n8n:5678/webhook/<webhook-id>`).
10. Toggle the function on and now it will be available in your model dropdown in the top left! 

To open n8n at any time, visit <http://localhost:5678/> in your browser.
To open Open WebUI at any time, visit <http://localhost:8080/>, LiteLLM Gateway Admin UI at <http://localhost:4000/ui>, and Langfuse at <http://localhost:3000/>.

To route Open WebUI through LiteLLM without exposing `LITELLM_MASTER_KEY`:

1. Open <http://localhost:4000/ui> and sign in with `LITELLM_UI_USERNAME` / `LITELLM_UI_PASSWORD`.
2. Add your provider API keys/models directly in the LiteLLM UI (saved encrypted in Supabase schema `litellm`).
3. Create a dedicated **Virtual Key** for Open WebUI (optionally with budget/model limits), paste it into `OPEN_WEBUI_LITELLM_KEY` in `.env`, and recreate `open-webui`. Inside `n8n` and `langflow`, use `http://litellm:4000/v1` with their own Virtual Keys.

With your n8n instance, you’ll have access to over 400 integrations and a
suite of basic and advanced AI nodes such as
[AI Agent](https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.agent/),
[Text classifier](https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.text-classifier/),
and [Information Extractor](https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.information-extractor/)
nodes. To keep everything local, just remember to use the Ollama node for your
language model and Qdrant as your vector store.

> [!NOTE]
> This starter kit is designed to help you get started with self-hosted AI
> workflows. While it’s not fully optimized for production environments, it
> combines robust components that work well together for proof-of-concept
> projects. You can customize it to meet your specific needs

## Upgrading

To update all containers (both local AI and Supabase images) to their latest versions and restart the stack in a single command, run:

```bash
python start_services.py --profile <your-profile> --upgrade
```

Replace `<your-profile>` with one of: `cpu`, `gpu-nvidia`, `gpu-amd`, or `none`.

To also pull the latest upstream `supabase/docker` Compose changes before pulling images and restarting, add `--update-supabase`:

```bash
python start_services.py --profile <your-profile> --upgrade --update-supabase
```

Without `--upgrade`, `start_services.py` restarts containers using the already-pulled local images (only pulling images if they are being downloaded for the first time).

## Troubleshooting

Here are solutions to common issues you might encounter:

### Supabase Issues

- **Supabase Pooler Restarting**: If the supabase-pooler container keeps restarting itself, follow the instructions in [this GitHub issue](https://github.com/supabase/supabase/issues/30210#issuecomment-2456955578).

- **Supabase Analytics Startup Failure**: If the supabase-analytics container fails to start after changing your Postgres password, delete the folder `supabase/docker/volumes/db/data`.

- **If using Docker Desktop**: Make sure Docker Desktop is running (with WSL 2 backend enabled on Windows). Keep "Expose daemon on tcp://localhost:2375 without TLS" **disabled** for security.

- **Supabase Service Unavailable** - Make sure you don't have an "@" character in your Postgres password! If the connection to the kong container is working (the container logs say it is receiving requests from n8n) but n8n says it cannot connect, this is generally the problem from what the community has shared. Other characters might not be allowed too, the @ symbol is just the one I know for sure!

- **SearXNG Restarting**: If the SearXNG container keeps restarting, run the command "chmod 755 searxng" within the local-ai-packaged folder so SearXNG has the permissions it needs to create the uwsgi.ini file.

- **Files not Found in Supabase Folder** - If you get any errors around files missing in the supabase/ folder like .env, docker/docker-compose.yml, etc. this most likely means you had a "bad" pull of the Supabase GitHub repository when you ran the start_services.py script. Delete the supabase/ folder within the Local AI Package folder entirely and try again.

### GPU Support Issues

- **Windows GPU Support**: If you're having trouble running Ollama with GPU support on Windows with Docker Desktop:
  1. Open Docker Desktop settings
  2. Enable WSL 2 backend
  3. See the [Docker GPU documentation](https://docs.docker.com/desktop/features/gpu/) for more details

- **Linux GPU Support**: If you're having trouble running Ollama with GPU support on Linux, follow the [Ollama Docker instructions](https://github.com/ollama/ollama/blob/main/docs/docker.mdx).

### n8n Node Issues

- **Local File Trigger or Execute Command nodes not available**: Starting with n8n v2+, these nodes are disabled by default for security. This repository enables `NODES_EXCLUDE=[]` by default in the `x-n8n` section of `docker-compose.yml` so local `/data/shared` workflows work out of the box. See [Accessing local files](#accessing-local-files) for details.

## 👓 Recommended reading

n8n is full of useful content for getting started quickly with its AI concepts
and nodes. If you run into an issue, check [Troubleshooting](#troubleshooting) or the [Local AI community](https://thinktank.ottomator.ai/c/local-ai/18).

- [AI agents for developers: from theory to practice with n8n](https://blog.n8n.io/ai-agents/)
- [Tutorial: Build an AI workflow in n8n](https://docs.n8n.io/advanced-ai/intro-tutorial/)
- [Langchain Concepts in n8n](https://docs.n8n.io/advanced-ai/langchain/langchain-n8n/)
- [Demonstration of key differences between agents and chains](https://docs.n8n.io/advanced-ai/examples/agent-chain-comparison/)
- [What are vector databases?](https://docs.n8n.io/advanced-ai/examples/understand-vector-databases/)

## 🎥 Video walkthrough

- [Cole's Guide to the Local AI Starter Kit](https://youtu.be/pOsO40HSbOo)

## 🛍️ More AI templates

For more AI workflow ideas, visit the [**official n8n AI template
gallery**](https://n8n.io/workflows/?categories=AI). From each workflow,
select the **Use workflow** button to automatically import the workflow into
your local n8n instance.

### Learn AI key concepts

- [AI Agent Chat](https://n8n.io/workflows/1954-ai-agent-chat/)
- [AI chat with any data source (using the n8n workflow too)](https://n8n.io/workflows/2026-ai-chat-with-any-data-source-using-the-n8n-workflow-tool/)
- [Chat with OpenAI Assistant (by adding a memory)](https://n8n.io/workflows/2098-chat-with-openai-assistant-by-adding-a-memory/)
- [Use an open-source LLM (via HuggingFace)](https://n8n.io/workflows/1980-use-an-open-source-llm-via-huggingface/)
- [Chat with PDF docs using AI (quoting sources)](https://n8n.io/workflows/2165-chat-with-pdf-docs-using-ai-quoting-sources/)
- [AI agent that can scrape webpages](https://n8n.io/workflows/2006-ai-agent-that-can-scrape-webpages/)

### Local AI templates

- [Tax Code Assistant](https://n8n.io/workflows/2341-build-a-tax-code-assistant-with-qdrant-mistralai-and-openai/)
- [Breakdown Documents into Study Notes with MistralAI and Qdrant](https://n8n.io/workflows/2339-breakdown-documents-into-study-notes-using-templating-mistralai-and-qdrant/)
- [Financial Documents Assistant using Qdrant and](https://n8n.io/workflows/2335-build-a-financial-documents-assistant-using-qdrant-and-mistralai/) [ Mistral.ai](http://mistral.ai/)
- [Recipe Recommendations with Qdrant and Mistral](https://n8n.io/workflows/2333-recipe-recommendations-with-qdrant-and-mistral/)

## Tips & tricks

### Accessing local files

The self-hosted AI starter kit will create a shared folder (by default,
located in the same directory) which is mounted to the n8n container and
allows n8n to access files on disk. This folder within the n8n container is
located at `/data/shared` -- this is the path you’ll need to use in nodes that
interact with the local filesystem.

**Nodes that interact with the local filesystem**

- [Read/Write Files from Disk](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.filesreadwrite/)
- [Local File Trigger](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.localfiletrigger/)
- [Execute Command](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.executecommand/)

**Local File Trigger and Execute Command nodes**

Starting with n8n v2+, the `Local File Trigger` and `Execute Command` nodes are disabled by default for security reasons. They are pre-enabled in this repository via `NODES_EXCLUDE=[]` in the `x-n8n` section of `docker-compose.yml`:

```yaml
x-n8n: &service-n8n
  image: n8nio/n8n:latest
  environment:
    # ... other variables ...
    - NODES_EXCLUDE=[]
```

If you want to disable them again, remove or comment out `- NODES_EXCLUDE=[]` and restart the `n8n` container:

```bash
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <your-profile> up -d n8n
```

See [n8n 2.0 Breaking Changes](https://docs.n8n.io/2-0-breaking-changes/#disable-executecommand-and-localfiletrigger-nodes-by-default) for more details.

## 📜 License

This project (originally created by the n8n team, link at the top of the README) is licensed under the Apache License 2.0 - see the
[LICENSE](LICENSE) file for details.
