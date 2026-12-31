# Flow 2 — Bifrost AI Gateway & OTel (`config/bifrost/` & `data/runtime/bifrost/`)

Archetype strategy: **Infrastructure as Code** (config → container runtime → upstream inference & optional OTel sink). Diagram embedded below.

```mermaid
sequenceDiagram
  participant Client as Client (Open WebUI / n8n / Langflow / API)
  participant BF as bifrost (:4000)
  participant DB as SQLite (bifrost_data: config.db / logs.db)
  participant OL as ollama (:11434)
  participant EXT as External Cloud Providers
  participant LF as langfuse-web (:3000/api/public/otel/v1/traces)

  Client->>BF: POST http://bifrost:4000/v1/chat/completions
  BF->>DB: Read provider config/keys & write request log
  alt Ollama model
    BF->>OL: HTTP http://ollama:11434 (allow_private_network: true)
    OL-->>BF: Completion / embedding response
  else Cloud provider (configured in Bifrost UI)
    BF->>EXT: Provider API call
    EXT-->>BF: Completion response
  end
  opt otel plugin enabled in data/runtime/bifrost/config.json
    BF-->>LF: HTTP OTel GenAI trace (Authorization: env.BIFROST_LANGFUSE_BEARER, langfuse-project-id: env.BIFROST_LANGFUSE_PUBLIC_KEY, v4)
  end
  BF-->>Client: OpenAI-compatible JSON / stream
```

## Trigger

- Container boot via `docker-compose.yml` (`maximhq/bifrost:${BIFROST_VERSION:-v2.9.2}`, `restart: unless-stopped`).
- HTTP requests to `http://bifrost:4000/v1` (internal Docker DNS) or `http://localhost:4000` (private host loopback in `docker-compose.override.private.yml`).
- Periodic Docker healthcheck every `30s` against `http://127.0.0.1:4000/health`.

## Path — CONFIRMED unless labelled

1. Compose creates `bifrost` with `APP_HOST=0.0.0.0`, `APP_PORT=4000`, `APP_DIR=/app/data`, `LOG_LEVEL=${BIFROST_LOG_LEVEL:-info}`, `LOG_STYLE=json`, `GOGC=${BIFROST_GOGC:-100}`, `GOMEMLIMIT=${BIFROST_GOMEMLIMIT:-450MiB}`, plus optional `BIFROST_ENCRYPTION_KEY`, `BIFROST_SETUP_TOKEN`, `BIFROST_LANGFUSE_PUBLIC_KEY`, and derived `BIFROST_LANGFUSE_BEARER` (`Bearer ${BIFROST_LANGFUSE_SECRET_KEY}`).
2. Hardening and limits: `cap_drop: [ALL]`, `no-new-privileges:true`, `memswap_limit: 512M`, `cpus: "1.0"`, `memory: 512M`.
3. Mounts: persistent volume `bifrost_data:/app/data` and read-only `${DATA_DIR:-./data}/runtime/bifrost/config.json:/app/data/config.json:ro` (the legacy `./bifrost:/app/bifrost:ro` mount was removed).
4. `config/bifrost/config.base.json` (copied to `data/runtime/bifrost/config.json` by `start_services.py`) enables SQLite persistence at `/app/data/config.db` (`config_store`) and `/app/data/logs.db` (`logs_store`).
5. Registers provider `ollama` at `http://ollama:11434` (`allow_private_network: true`) with wildcard key entry `local-ollama` (`models: ["*"]`, `weight: 1.0`, empty key value).
6. Defines the `otel` plugin with `enabled: false`, `service_name: "bifrost-gateway"`, `collector_url: "http://langfuse-web:3000/api/public/otel/v1/traces"`, `traces_enabled: true`, `trace_type: "genai_extension"`, `protocol: "http"`, headers `Authorization: "env.BIFROST_LANGFUSE_BEARER"`, `langfuse-project-id: "env.BIFROST_LANGFUSE_PUBLIC_KEY"`, and `x-langfuse-ingestion-version: "4"`.
7. **CONFIRMED**: Running `python start_services.py --apply-langfuse` validates raw Langfuse v4 keys in `.env`, flips `otel.enabled` in `data/runtime/bifrost/config.json`, and recreates only `bifrost` so it exports OTel spans to Langfuse v4 with zero Base64 conversion.
8. `manage_services.py` lists `"bifrost"` in `EXCLUDED_SHARED_CONTAINERS`, preventing optional-group stops from shutting down the gateway.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| Tracked base template | `config/bifrost/config.base.json` | Developer (Git) |
| Generated runtime config | `data/runtime/bifrost/config.json` (mounted `:ro`) | `start_services.py` |
| Providers, virtual keys, UI settings | `bifrost_data` volume (`/app/data/config.db`) | Bifrost runtime |
| Request/usage logs | `bifrost_data` volume (`/app/data/logs.db`) | Bifrost runtime |
| Archived unmounted catalog exports | `archive/bifrost/datasheet.json`, `model-parameters.json` | Local archive (unmounted) |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| `/health` probe fails 5× (`30s` interval, `5s` timeout, `15s` start period) | Docker marks `bifrost` unhealthy (`docker-compose.yml:182-191`) | Dashboard probe `http://localhost:4000/health` shows `Unreachable` |
| Memory exceeds `512M` (`memswap_limit: 512M`) | Go GC targets `450MiB`; hard ceiling OOM-kills container, Docker restarts (`unless-stopped`) | Brief 502 / connection reset |
| `otel.enabled` set `true` while `langfuse` optional group is stopped or `BIFROST_LANGFUSE_*` keys are missing/invalid | `start_services.py --apply-langfuse` rejects partial/invalid keys (exit 1); `--check` warns on drift | Missing traces in Langfuse; potential gateway error logs |
| Public exposure attempted without editing `Caddyfile` | `{$BIFROST_HOSTNAME}` block is commented (`Caddyfile:53-57`) | Public hostname not routed; Dashboard notes block must be uncommented |

## What is NOT in this flow

- **No Supabase Postgres or Redis dependency**: Bifrost uses local SQLite (`bifrost_data`) — it does not connect to `db:5432` or `redis:6379`.
- **No automatic Open WebUI / n8n / Langflow wiring**: `open-webui` defaults directly to `OLLAMA_BASE_URL` (`docker-compose.yml:144`); clients must be pointed at `http://bifrost:4000/v1` explicitly.
- **No custom backup CLI**: backup requires snapshotting or copying the `bifrost_data` volume (`/app/data/config.db` and `logs.db`).

## Observations — INFERRED, not verified at runtime

- `maximhq/bifrost` is pinned via `BIFROST_VERSION:-v2.9.2` in `docker-compose.yml`.
- `docker-compose.yml` whitelists `host.docker.internal,ollama,bifrost` for Langfuse LLM connections.
- `.env.example` ships empty `BIFROST_LANGFUSE_PUBLIC_KEY=` and `BIFROST_LANGFUSE_SECRET_KEY=` defaults; paste raw Langfuse v4 keys post-boot and run `python start_services.py --apply-langfuse`.

## Where the trace stops

Stops at the `maximhq/bifrost:${BIFROST_VERSION:-v2.9.2}` container boundary; Bifrost Go internals, UI auth setup, and SQLite migrations are external to this repository.
