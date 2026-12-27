# Flow 5 — Caddy Ingress & Routing (`Caddyfile`)

Archetype strategy: **Infrastructure as Code** (ingress listener → path/host matcher → upstream proxy or static root). Diagram embedded below.

```mermaid
flowchart LR
  REQ(["HTTP/HTTPS Request"]) --> CADDY["caddy (:80/:443, private :8090)"]
  CADDY -->|"GET /config.json"| CFG["Inline JSON responder (no-store)"]
  CADDY -->|"private only: /api/control/*"| CTRL["stack-control:8095"]
  CADDY -->|"/state/*"| STATE["/srv/dashboard/state (no-store)"]
  CADDY -->|"fallback /*"| STATIC["/srv/dashboard static files"]
  CADDY -->|"active host blocks"| UP["n8n:5678 · open-webui:8080 · langflow:7860 · langfuse-web:3000 · kong:8000 · neo4j:7474"]
  CADDY -.->|"commented out by default"| OPT["ollama:11434 · bifrost:4000 · searxng:8080"]
  CADDY -.->|"wildcard import"| ADDON["/etc/caddy/addons/*.conf"]
```

## Trigger

- Incoming browser/API traffic to Caddy (`docker-compose.yml:242-282`, `caddy:2-alpine`):
  - Private mode: `127.0.0.1:${DASHBOARD_PORT:-8090}` (`docker-compose.override.private.yml:3-4`) plus `:80`/`:443`.
  - Public mode: `:80` (HTTP→HTTPS redirect) and `:443` with automatic TLS (`email {$LETSENCRYPT_EMAIL}`, `Caddyfile:1-4`).

## Path — CONFIRMED unless labelled

1. `docker-compose.yml:261-272` maps env vars with internal fallback ports (`DASHBOARD_HOSTNAME:-:8090`, `N8N:-:8001`, `WEBUI:-:8002`, `LANGFLOW:-:8003`, `OLLAMA:-:8004`, `SUPABASE:-:8005`, `SEARXNG:-:8006`, `LANGFUSE:-:8007`, `NEO4J:-:8008`, `BIFROST:-:8009`, `LETSENCRYPT_EMAIL:-internal`).
2. `{$DASHBOARD_HOSTNAME}` site block (`Caddyfile:7-23`) evaluates in order:
   - `handle /config.json` (`8-12`): returns `200` JSON of all 10 hostnames (`dashboard`, `n8n`, `webui`, `langflow`, `langfuse`, `supabase`, `neo4j`, `ollama`, `searxng`, `bifrost`) with `Cache-Control: no-store`.
   - `import /etc/caddy/addons/dashboard-api/*.conf` (`13`): in private mode, `docker-compose.override.private.yml:6` bind-mounts `caddy-addon/private-control.caddy` (`handle /api/control/* { reverse_proxy stack-control:8095 }`) over the inert `caddy-addon/dashboard-api/control.conf`. In public mode, `control.conf` stays comment-only so `/api/control/*` falls through to the static file server (`404`).
   - `handle /state/*` (`14-18`): serves `/srv/dashboard/state/*` with `Cache-Control: no-store`.
   - `handle` (`19-22`): serves static `/srv/dashboard`.
3. Active reverse-proxy blocks (`Caddyfile:26-67`): `n8n:5678`, `open-webui:8080`, `langflow:7860`, `langfuse-web:3000`, `kong:8000`, `neo4j:7474`.
4. Commented blocks (disabled by default for security): `ollama:11434` (`48-51`), `bifrost:4000` (`53-57`, requires Bifrost dashboard auth before uncommenting), and `searxng:8080` (`70-127`, includes CSP/HSTS/cache headers).
5. Custom extensions: `import /etc/caddy/addons/*.conf` (`68`) loads user-supplied `.conf` files from `./caddy-addon/`.
6. Public port isolation: `docker-compose.override.public.yml` and `docker-compose.override.public.supabase.yml` (`1-9` each) apply `ports: !reset null` to `analytics`, `kong`, and `supavisor`, leaving only Caddy `:80/:443` published on the host.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| TLS certs & ACME state | `caddy-data` (`/data`), `caddy-config` (`/config`) | Caddy runtime |
| Hostname config JSON | Rendered on-the-fly from container env vars | `Caddyfile:11` |
| Static dashboard & state | `./dashboard:/srv/dashboard:ro` | Host repo / `manage_services.py` |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Upstream service stopped (e.g. optional `langfuse` or `langflow`) | Caddy `reverse_proxy` cannot dial upstream | `HTTP 502 Bad Gateway` |
| Public hostnames set while `LETSENCRYPT_EMAIL=internal` | `start_services.py:129-135` warns; ACME issuer rejects cert request (**INFERRED**) | TLS handshake fails on public domain |
| `BIFROST_HOSTNAME` / `OLLAMA_HOSTNAME` / `SEARXNG_HOSTNAME` set in `.env` without uncommenting `Caddyfile` | Caddy has no matching site block | Connection closed / TLS error; Dashboard shows note to uncomment block |
| `/api/control/*` requested in public mode | `control.conf` is inert; falls through to `file_server` | `HTTP 404 Not Found` |

## What is NOT in this flow

- `qdrant` (`6333/6334`) and `minio` (`9010/9011`) have no Caddy site blocks (local-only).
- No Caddy-level basic auth or rate limiting on proxied services; authentication is delegated to each upstream app.

## Observations — INFERRED, not verified at runtime

- In private mode, `Caddyfile` still binds `:8001–:8009` internally inside the container (not published to host) whenever public hostnames are unset; only `:80`, `:443`, and `127.0.0.1:${DASHBOARD_PORT:-8090}` are published.
- Exposing `/state/*` (`Caddyfile:14-18`) serves `dashboard/state/services-state.json` if present even in public mode (read-only container status snapshot, no secrets).

## Where the trace stops

Stops at Caddy's `reverse_proxy` handoff to upstream containers and Caddy's internal ACME/TLS engine.
