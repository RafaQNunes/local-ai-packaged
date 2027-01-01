# Self-hosted AI Package (`localai`)

**Self-hosted AI Package**, forked from [coleam00/local-ai-packaged](https://github.com/coleam00/local-ai-packaged/), made by me, Rafael de Queiroz Nunes, is an open, docker compose template that quickly bootstraps a fully featured Local AI and Low Code development environment including Ollama for your local LLMs, Open WebUI for an interface to chat with your N8N agents, and Supabase for your database, vector store, and authentication.

## Documentation and References

| Guide | Contents |
| :--- | :--- |
| [coleam00/local-ai-packaged](https://github.com/coleam00/local-ai-packaged/) | Original project that this one was forked from |
| [n8n-io/self-hosted-ai-starter-kit](https://github.com/n8n-io/self-hosted-ai-starter-kit). | Original Local AI Starter Kit by the n8n team |
| [Setup Tutorial](docs/setup-tutorial.md) | Fresh clone → `.env` → first boot → in-app wiring → secondary services |
| [Managing Updates](docs/setup-tutorial.md#53-managing-updates-images-supabase--safe-upgrades) | Pinned vs. rolling tags, backups, `--upgrade`, `--update-supabase`, rollback |
| [Replicating Configuration](docs/setup-tutorial.md#54-replicating-your-configuration-fresh-machine--clean-rebuild) | 4-layer config map, fresh rebuild, and full data migration |
| [Troubleshooting](docs/setup-tutorial.md#56-troubleshooting) | Common errors, secret rules, and recovery steps |
| [Folders & Volumes](docs/folders-and-volumes.md) | 3-bucket layout, bind mounts, Docker volumes, Supabase schemas & future container guide |
| [Architecture Map](docs/codebase-map/INDEX.md) | Diagrams, data flows, guardrails, and code spine |
| [WSL 2 Config Example](docs/.wslconfig.example) | Recommended Windows Docker Desktop memory settings |

## Directory Layout

| Path | Tracked? | Purpose |
| :--- | :---: | :--- |
| `config/` | Yes | All static configs & templates (`caddy/`, `bifrost/`, `searxng/`, `langfuse/clickhouse/`) |
| `dashboard/` | Yes | Pure static web UI (`index.html`, `app.js`, `styles.css`) — no runtime config or state |
| `data/` (`DATA_DIR=./data`) | No | Single unified host-data root: `shared/` (`inbox/`, `media/`, `projects/`, `vault/`), `services/n8n/backup/`, `state/`, `runtime/` |
| `docker-compose*.yml`, `*.py` | Yes | Orchestration, `start_services.py`, and `manage_services.py` |
| `supabase/`, `docker-data/`, `archive/` | No | Upstream Supabase checkout, Docker Desktop disk folder, and local archives |

## Services

| Service | Purpose | Local URL (`private`) | Internal Docker DNS | Group |
| :--- | :--- | :--- | :--- | :--- |
| **[`Caddy`](https://caddyserver.com/)** | Managed HTTPS/TLS for custom domains | --- | --- | Core |
| **Dashboard** | Landing UI, metrics & private controls | `http://localhost:8090` | `http://caddy:8090` | Core |
| **[Ollama](https://ollama.com/)** | Local LLM & embeddings (`gemma4:e2b`, `bge-m3`) | `http://localhost:11434` | `http://ollama:11434` | Core |
| **[Bifrost](https://github.com/maximhq/bifrost)** | AI gateway, virtual keys, OTel (`512M` cap) | `http://localhost:4000` | `http://bifrost:4000/v1` | Core |
| **[SearXNG](https://docs.searxng.org/)** | Metasearch (Granian + Valkey DB `/0`) | `http://localhost:8081` | `http://searxng:8080` | Core |
| **[Supabase](https://supabase.com/) Core** | Postgres + pgvector, Envoy, Pooler, REST, Auth | `http://localhost:8000` | `http://kong:8000` / `db:5432` | Core |
| **[Supabase](https://supabase.com/) Extras** | Studio, Storage, Imgproxy, Realtime, Functions | `http://localhost:8000` | — | `supabase-extras` |
| **[Open WebUI](https://openwebui.com/)** | Chat UI for local/gateway models | `http://localhost:8080` | `http://open-webui:8080` | `open-webui` |
| **[n8n](https://n8n.io/)** | Workflow automation & AI agents | `http://localhost:5678` | `http://n8n:5678` | `n8n` |
| **[Langflow](https://www.langflow.org/)** | Visual RAG & agent builder | `http://localhost:7860` | `http://langflow:7860` | `langflow` |
| **[Qdrant](https://qdrant.tech/)** | Vector database | `http://localhost:6333/dashboard` | `http://qdrant:6333` | `qdrant` |
| **[Neo4j](https://neo4j.com/)** | Knowledge graph engine (`neo4j_data` volume) | `http://localhost:7474` | `neo4j:7474` / `7687` | `neo4j` |
| **[Langfuse v4](https://langfuse.com/)** | LLM tracing (`4.25G` RAM cap, ClickHouse + MinIO) | `http://localhost:3000` | `http://langfuse-web:3000` | `langfuse` |
| **[MinIO](https://min.io/)** | S3 console for Langfuse | `http://localhost:9011` | `http://minio:9000` | `langfuse` |

## Prerequisites

- **Python 3** (3.10+, stdlib only)
- **Git**
- **Docker / Compose v2** (WSL 2 on Windows; keep unencrypted TCP `:2375` disabled).

## Quick Start

Follow the [Setup Tutorial](docs/setup-tutorial.md) for full guide.

```bash
python start_services.py --init-env                        # Create .env with 25 secrets + paired JWTs + data/ tree
python start_services.py --profile <profile> --check       # Preflight (profile: cpu | gpu-nvidia | gpu-amd | none)
python start_services.py                                   # Boot (saves/reads STACK_PROFILE in .env)
```

## Day-2 Commands

```bash
python manage_services.py status                           # Optional groups status
python manage_services.py metrics [--json]                 # Live CPU/RAM, detected profile, VRAM
python manage_services.py stop|start <group|all>           # Toggle any optional group above
python manage_services.py sync --apply-desired [--dry-run] # Reconcile to data/state/services-state.json
python start_services.py --apply-langfuse [--dry-run]      # Toggle Bifrost OTel from raw v4 keys
python start_services.py --upgrade [--update-supabase]     # Pull images (+ optional Supabase) & restart
docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml --profile <profile> down --remove-orphans
```

> **Optional project name**: set `COMPOSE_PROJECT_NAME` in `.env` before first boot to replace the default `localai` prefix (`-p`, `<project>_*` volumes, and `<project>-neo4j-1`). Do not change it after volumes are initialized.

## License

Apache License 2.0 — see [LICENSE](LICENSE).
