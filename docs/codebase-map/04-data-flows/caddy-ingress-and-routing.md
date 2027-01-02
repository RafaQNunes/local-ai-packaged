# Flow 5 — Caddy Ingress & Routing (`config/caddy/Caddyfile`)

Archetype strategy: **Infrastructure as Code** (ingress listener → path/host matcher → upstream proxy or static root). Diagram embedded below.

```mermaid
flowchart LR
  REQ(["HTTP/HTTPS Request"]) --> CADDY["caddy (:80/:443, private :8090)"]
  CADDY -->|"GET /config.json"| CFG["/srv/runtime/dashboard/config.json (no-store)"]
  CADDY -->|"private only: /api/control/*"| CTRL["stack-control:8095 (X-Control-Token)"]
  CADDY -->|"fallback /*"| STATIC["/srv/dashboard (pure static UI)"]
  CADDY -->|"active host blocks"| UP["n8n:5678 · open-webui:8080 · langflow:7860 · langfuse-web:3000 · kong:8000 · neo4j:7474"]
  CADDY -.->|"commented out by default"| OPT["ollama:11434 · bifrost:4000 · comfyui:8188 · searxng:8080"]
  CADDY -.->|"wildcard import"| ADDON["/etc/caddy/addons/*.conf"]
```

## Trigger

- Incoming browser/API traffic to Caddy (`docker-compose.yml`, `caddy:2-alpine`):
  - Private mode: `127.0.0.1:${DASHBOARD_PORT:-8090}` (`docker-compose.override.private.yml`) plus `127.0.0.1:80`/`443`.
  - Public mode: `:80` (HTTP→HTTPS redirect) and `:443` with automatic TLS (`email {$LETSENCRYPT_EMAIL}`).

## Path — CONFIRMED unless labelled

1. `docker-compose.yml` mounts `./config/caddy/Caddyfile:/etc/caddy/Caddyfile:ro`, `./config/caddy/addons:/etc/caddy/addons:ro`, `./dashboard:/srv/dashboard:ro`, and `${DATA_DIR:-./data}/runtime/dashboard:/srv/runtime/dashboard:ro`.
2. `{$DASHBOARD_HOSTNAME}` site block (`config/caddy/Caddyfile`) imports `(security_headers)` (`X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, `-Server`) and evaluates in order:
   - `handle /config.json`: serves `/srv/runtime/dashboard/config.json` (directory mount avoids single-file inode staleness on atomic writes) with `Content-Type: application/json; charset=utf-8` and `Cache-Control: no-store`.
   - `import /etc/caddy/addons/dashboard-api/*.conf`: in private mode, `docker-compose.override.private.yml` bind-mounts `config/caddy/addons/private-control.caddy` (`handle /api/control/*` with `header_up X-Control-Token {$STACK_CONTROL_TOKEN}`) over the inert `config/caddy/addons/dashboard-api/control.conf`. In public mode, `control.conf` stays comment-only so `/api/control/*` returns `404`.
   - `handle`: serves pure static `/srv/dashboard` (`index.html`, `app.js`, `styles.css`). `data/state/` is **never** mounted inside Caddy (`GET /state/services-state.json` verified `404`).
3. Active reverse-proxy blocks: `n8n:5678`, `open-webui:8080`, `langflow:7860`, `langfuse-web:3000`, `kong:8000`, `neo4j:7474`.
4. Commented blocks (disabled by default for security): `ollama:11434`, `bifrost:4000` (requires Bifrost dashboard auth before uncommenting), `comfyui:8188` (no built-in auth), and `searxng:8080` (Granian, includes CSP/HSTS/cache headers).
5. Custom extensions: `import /etc/caddy/addons/*.conf` loads user-supplied `.conf` files from `./config/caddy/addons/`.
6. Public port isolation: `docker-compose.override.public.yml` applies `ports: !reset null` to `analytics`, `kong`, and `supavisor`, leaving only Caddy `:80/:443` published on the host.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| TLS certs & ACME state | `caddy-data` (`/data`), `caddy-config` (`/config`) | Caddy runtime |
| Runtime `/config.json` | `${DATA_DIR:-./data}/runtime/dashboard/config.json` | `start_services.py` (`generate_dashboard_config()`) |
| Pure static dashboard | `./dashboard:/srv/dashboard:ro` | Host repo (Git) |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Upstream service stopped (e.g. optional `langfuse` or `langflow`) | Caddy `reverse_proxy` cannot dial upstream | `HTTP 502 Bad Gateway` |
| Public hostnames set while `LETSENCRYPT_EMAIL=internal` | `start_services.py` warns; ACME issuer rejects cert request (**INFERRED**) | TLS handshake fails on public domain |
| `BIFROST_HOSTNAME` / `OLLAMA_HOSTNAME` / `SEARXNG_HOSTNAME` / `COMFYUI_HOSTNAME` set in `.env` without uncommenting `config/caddy/Caddyfile` | Caddy has no matching site block | Connection closed / TLS error; Dashboard shows note to uncomment block |
| `/api/control/*` requested in public mode | `control.conf` is inert; falls through to `file_server` | `HTTP 404 Not Found` |
| `/state/*` requested in any mode | `data/state/` is not mounted in Caddy | `HTTP 404 Not Found` (verified live on `2026-12-31`) |

## What is NOT in this flow

- `qdrant` (`6333/6334`) and `minio` (`9010/9011`) have no Caddy site blocks (local-only).
- No Caddy-level basic auth or rate limiting on proxied services; authentication is delegated to each upstream app.
- No `/state/*` static route or mount exists.

## Observations — INFERRED, not verified at runtime

- In private mode, `config/caddy/Caddyfile` still binds `:8001–:8010` internally inside the container (not published to host) whenever public hostnames are unset; only `127.0.0.1:80`, `127.0.0.1:443`, and `127.0.0.1:${DASHBOARD_PORT:-8090}` are published.

## Where the trace stops

Stops at Caddy's `reverse_proxy` handoff to upstream containers and Caddy's internal ACME/TLS engine.
