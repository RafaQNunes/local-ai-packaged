# Flow 2 — Dashboard Loading & Status Probing (`dashboard/`)

Archetype strategy: Frontend application (trace from page load → config fetch → render → active probes). Diagram: embedded below.

```mermaid
sequenceDiagram
    participant Browser
    participant Caddy as caddy (:8090 / :443)
    participant App as dashboard/app.js
    participant Services as Local/Public Services

    Browser->>Caddy: GET /
    Caddy-->>Browser: index.html + styles.css + app.js (/srv/dashboard)
    App->>App: renderReferenceList(commands-list, dns-list)
    App->>Caddy: GET /config.json (timeout 1500ms, no-store)
    alt 200 OK
        Caddy-->>App: JSON hostnames for 9 services
        App->>App: Auto-select "online" if any real public hostname, else "local"
    else file:// or error
        App->>App: Fallback to empty config & "local" mode
    end
    App->>Browser: renderServices() (3 groups, 10 cards)
    Browser->>App: User clicks "Check Status"
    par parallel no-cors fetch (timeout 2200ms)
        App->>Services: fetch(probeUrl, {mode: "no-cors"})
        Services-->>App: opaque response (online) or abort/network error (offline)
    end
    App->>Browser: Update status chips & reachability summary
```

## Trigger
User opens `http://localhost:8090`, the public `DASHBOARD_HOSTNAME`, or `dashboard/index.html` directly via `file://`.

## Path — [CONFIRMED unless labelled]
1. `init()` populates Quick Reference lists (`QUICK_COMMANDS`, `INTERNAL_DNS_ITEMS`) and attaches listeners for mode toggle, status check, and service filter (`dashboard/app.js:684-699`).
2. `loadConfig()` returns immediately for `file://`; otherwise fetches `/config.json` with `cache: "no-store"` and a `1500ms` `AbortController` timeout (`dashboard/app.js:249-280`).
3. Caddy serves `/config.json` inline from `Caddyfile:8-12` with `Content-Type: application/json; charset=utf-8` and `Cache-Control: no-store`.
4. Mode is auto-selected as `"online"` if `hasAnyPublicConfig(state.config)` (any non-localhost, non-port-only hostname across `PUBLIC_CONFIG_KEYS`) or `isBrowserOnPublicHost()` is true; otherwise `"local"` (`dashboard/app.js:206-247`, `701-702`).
5. `renderServices()` renders `SERVICE_GROUPS` (`AI & Agents`, `Data & Search`, `Observability & Storage`) filtered by `state.filter` (`dashboard/app.js:401-536`).
6. Clicking `Check Status` calls `checkAllStatuses()`, which runs `probeUrl(target.url, 2200)` in parallel using `fetch(..., { mode: "no-cors", cache: "no-store" })` (`dashboard/app.js:595-672`).
7. Qdrant and MinIO use dedicated health endpoints for probing (`http://localhost:6333/healthz` and `http://localhost:9010/minio/health/live`) and are marked `localOnly: true` (`dashboard/app.js:84-95`, `127-138`).

## Data touched
| value | where it is stored | which flow writes it |
| :--- | :--- | :--- |
| Mode (`local` / `online`), config, filter, statuses | In-memory `state` object (`dashboard/app.js:198-204`) | `loadConfig()`, `setMode()`, `checkAllStatuses()`, filter input |
| Service catalog | Static `SERVICE_GROUPS` constant (`dashboard/app.js:25-141`) | Hardcoded |

## Failure modes — [CONFIRMED from code, not observed]
| failure | what the code does | what the user sees |
| :--- | :--- | :--- |
| `/config.json` fails or times out (1500ms) | Catches error, sets `state.config = {}` (`dashboard/app.js:273-276`) | Config badge shows `offline fallback`, defaults to Local mode |
| Probe fails or times out (2200ms) | `probeUrl()` returns `false` (`dashboard/app.js:607-609`) | Card chip shows `Unreachable` |
| `navigator.clipboard` unavailable | Falls back to hidden `<textarea>` + `document.execCommand("copy")` (`dashboard/app.js:563-577`) | Toast shows `Copied to clipboard` or `Copy failed — select manually` |

## What is NOT in this flow
- No authentication, backend API, or persistent localStorage — reloading resets mode, filter, and status chips.
- `Check Status` uses `no-cors`, so any HTTP response (including 4xx/5xx) counts as `Reachable`.

## Observations — [INFERRED, not verified at runtime]
- In `online` mode, `ollama` and `searxng` show a note that their Caddy blocks are commented out by default (`dashboard/app.js:63,110`), matching `Caddyfile:40-44,58-115`.

## Where the trace stops
Stops at the browser's `fetch(..., { mode: "no-cors" })` network boundary; internal service health is not inspected.
