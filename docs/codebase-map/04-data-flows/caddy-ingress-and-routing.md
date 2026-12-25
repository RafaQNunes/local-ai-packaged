# Flow 3 — Caddy Ingress & Routing (`Caddyfile`)

Archetype strategy: **Infrastructure as Code** — trace external HTTP/HTTPS request matching from Caddy host listeners through site blocks, `/config.json` responder, and internal Docker DNS reverse proxies (including commented/unwired routes and overrides). Diagram: embedded below.

```mermaid
flowchart LR
    Client(["HTTP / HTTPS Client"])
    ACME(["Let's Encrypt / ZeroSSL"])

    subgraph CaddyBox["caddy container (caddy:2-alpine, cap_drop: ALL + NET_BIND_SERVICE)"]
        Listen["Listeners: :80, :443 (+ 127.0.0.1:8090 private)"]
        DashBlock["{$DASHBOARD_HOSTNAME}"]
        CfgHandler["handle /config.json (200 JSON, no-store)"]
        StaticHandler["handle (file_server /srv/dashboard)"]
        ActiveProxies["Active site blocks (6 services)"]
        Addons["import /etc/caddy/addons/*.conf"]
        Commented["Commented blocks: ollama, searxng"]
    end

    subgraph Targets["localai Docker Network"]
        N8N["n8n:5678"]
        WebUI["open-webui:8080"]
        Langflow["langflow:7860"]
        LFWeb["langfuse-web:3000"]
        Kong["kong:8000"]
        Neo4j["neo4j:7474"]
        Ollama["ollama:11434"]
        SearXNG["searxng:8080"]
    end

    classDef unwired stroke-dasharray: 5 5,stroke:#999,color:#999;
    class Addons,Commented unwired;

    Client -->|"Host header / port"| Listen
    Listen -.->|"public HTTPS ACME"| ACME
    Listen --> DashBlock
    DashBlock --> CfgHandler
    DashBlock --> StaticHandler
    Listen --> ActiveProxies
    ActiveProxies --> N8N
    ActiveProxies --> WebUI
    ActiveProxies --> Langflow
    ActiveProxies --> LFWeb
    ActiveProxies --> Kong
    ActiveProxies --> Neo4j
    Listen -.-> Addons
    Listen -.->|"commented out"| Commented
    Commented -.-> Ollama
    Commented -.-> SearXNG
```

## Trigger

- Any incoming HTTP/HTTPS request to Caddy on `:80`, `:443` (`docker-compose.yml:152-153`), or `127.0.0.1:${DASHBOARD_PORT:-8090}` in private mode (`docker-compose.override.private.yml:3-4`).
- Environment variables injected into the `caddy` container from `.env` with port fallbacks (`docker-compose.yml:166-176`): `DASHBOARD_HOSTNAME` (`:${DASHBOARD_PORT:-8090}`), `N8N_HOSTNAME` (`:8001`), `WEBUI_HOSTNAME` (`:8002`), `LANGFLOW_HOSTNAME` (`:8003`), `OLLAMA_HOSTNAME` (`:8004`), `SUPABASE_HOSTNAME` (`:8005`), `SEARXNG_HOSTNAME` (`:8006`), `LANGFUSE_HOSTNAME` (`:8007`), `NEO4J_HOSTNAME` (`:8008`), `LETSENCRYPT_EMAIL` (`internal`).

## Path — [CONFIRMED unless labelled]

1. Caddy loads read-only bind mounts (`docker-compose.yml:160-163`): `./Caddyfile` -> `/etc/caddy/Caddyfile`, `./caddy-addon` -> `/etc/caddy/addons`, and `./dashboard` -> `/srv/dashboard`. Persistent TLS/ACME state lives in named volumes `caddy-data` (`/data`) and `caddy-config` (`/config`) (`docker-compose.yml:164-165`).
2. Global block (`Caddyfile:1-4`) sets `email {$LETSENCRYPT_EMAIL}` for ACME certificate issuance.
3. Request matching selects the site block:
   - `{$DASHBOARD_HOSTNAME}` (`Caddyfile`):
     - `handle /config.json`: sets `Content-Type: application/json; charset=utf-8` and `Cache-Control: no-store`, responds `200` with interpolated JSON of the 9 hostname variables.
     - `import /etc/caddy/addons/dashboard-api/*.conf`: empty in public mode (`caddy-addon/dashboard-api/.gitkeep`); in private mode, `docker-compose.override.private.yml` mounts `caddy-addon/private-control.caddy` as `control.conf` to proxy `/api/control/*` to `stack-control:8095`.
     - `handle /state/*`: serves `/srv/dashboard/state/*` with `Cache-Control: no-store`.
     - Fallback `handle`: serves static files from `/srv/dashboard`.
   - `{$N8N_HOSTNAME}` -> `reverse_proxy n8n:5678` (`Caddyfile:20-24`).
   - `{$WEBUI_HOSTNAME}` -> `reverse_proxy open-webui:8080` (`Caddyfile:27-29`).
   - `{$LANGFLOW_HOSTNAME}` -> `reverse_proxy langflow:7860` (`Caddyfile:32-34`).
   - `{$LANGFUSE_HOSTNAME}` -> `reverse_proxy langfuse-web:3000` (`Caddyfile:37-39`).
   - `{$SUPABASE_HOSTNAME}` -> `reverse_proxy kong:8000` (`Caddyfile:47-49`).
   - `{$NEO4J_HOSTNAME}` -> `reverse_proxy neo4j:7474` (`Caddyfile:52-54`).
4. `import /etc/caddy/addons/*.conf` loads any drop-in route configs placed in `./caddy-addon/` (currently only `.gitkeep`; `private-control.caddy` intentionally uses `.caddy` so it is never picked up globally).
5. `OLLAMA_HOSTNAME` (`Caddyfile:41-44`) and `SEARXNG_HOSTNAME` (`Caddyfile:58-115`, which would otherwise add `zstd gzip`, CSP, HSTS, `X-Robots-Tag`, and cache headers) are commented out by default.
6. In `--environment public`, `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` apply `ports: !reset null` to `analytics`, `kong`, and `supavisor` so clients cannot bypass Caddy for those services.

## Data touched

| Value | Where it is stored | Which flow writes it |
| :--- | :--- | :--- |
| Caddy routing config | `./Caddyfile` (mounted `:ro`) | Operator |
| Optional addon configs | `./caddy-addon/*.conf` (mounted `:ro`, currently empty) | Operator |
| Static dashboard assets | `./dashboard/` (mounted `:ro`) | Repository |
| ACME certs & Caddy state | Docker volumes `caddy-data` (`/data`), `caddy-config` (`/config`) | Caddy runtime |
| JSON log output | Docker `json-file` (`max-size: "1m"`, `max-file: "1"`, `docker-compose.yml:181-185`) | Caddy runtime |

## Failure modes — [CONFIRMED from code, not observed]

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| `LETSENCRYPT_EMAIL` left as `"internal"` on public domains | ACME issuance cannot provide a valid contact email (`Caddyfile:3`, `start_services.py:128-133`) | TLS cert failure in Caddy logs; HTTPS handshake fails |
| `OLLAMA_HOSTNAME` or `SEARXNG_HOSTNAME` set in `.env` without uncommenting `Caddyfile` | `/config.json` still publishes the hostname (`Caddyfile:11`), but no site block exists | Dashboard shows card as active; clicking fails to connect / TLS mismatch |
| Upstream container down | Caddy `reverse_proxy` fails to dial internal DNS port | HTTP `502 Bad Gateway` (note: dashboard `no-cors` probe still reports `"Reachable"`) |
| Invalid syntax in `caddy-addon/*.conf` | Caddy refuses to reload / exits on startup | All proxied routes unavailable |
| Request to `:8001`–`:8008` from host in private mode | `docker-compose.yml:151-159` only publishes `80` and `443`; `docker-compose.override.private.yml:3-4` only publishes `DASHBOARD_PORT` (`8090`), **not** `8001`–`:8008` | Connection refused on host ports `8001`–`8008` (private access uses direct service ports instead) |
| Special chars / quotes in `.env` hostname values | Raw string interpolation inside backtick JSON literal (`Caddyfile:11`) | Malformed `/config.json`; `dashboard/app.js` catches parse error and falls back to `"offline fallback"` |

## What is NOT in this flow

- **No auth middleware / basic auth**: Neither `Caddyfile` nor `caddy-addon/` configures `basic_auth` or forward auth. Authentication is delegated entirely to each upstream app (which is why `ollama` and `searxng` are commented out).
- **No Qdrant or MinIO proxy block**: Neither service has an env var in `docker-compose.yml` or a block in `Caddyfile`.
- **No Neo4j Bolt (`:7687`) proxy**: Only Neo4j HTTP Browser (`neo4j:7474`) is proxied (`Caddyfile:52-54`).
- **No explicit rate limiting or CORS config** on active blocks (CORS headers exist only inside the commented-out SearXNG block, `Caddyfile:97-100`).

## Observations — [INFERRED, not verified at runtime]

- **Unpublished internal Caddy ports**: `docker-compose.yml:168-175` defaults Caddy site blocks to `:8001`–`:8008`, and `.env.example:20,100` mentions Caddy listening on `:8001`–`:8008`, yet neither `docker-compose.yml` nor `docker-compose.override.private.yml` publishes `8001`–`8008` to the host. They are reachable only inside the Docker network unless host ports are added.
- **Public-mode `/config.json` exposure**: `Caddyfile:11` echoes all configured hostnames (including `OLLAMA_HOSTNAME` / `SEARXNG_HOSTNAME` even when commented out) publicly without authentication.

## Where the trace stops

The trace stops at Caddy's `reverse_proxy <service>:<port>` handoff (`Caddyfile:23,28,33,38,48,53`). Upstream request handling inside `n8n`, `open-webui`, `langflow`, `langfuse-web`, `kong`, and `neo4j` lives inside external container images.
