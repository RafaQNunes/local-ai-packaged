# Flow 2 — Dashboard Loading & Status Probing (`dashboard/`)

Archetype strategy: **Static Frontend Application** — trace from initial DOM load and visible cards backward to `/config.json`, `SERVICE_GROUPS`, and `no-cors` probe fetches. Diagram: embedded below.

```mermaid
sequenceDiagram
    participant Browser
    participant Caddy as Caddy (/srv/dashboard & /config.json)
    participant JS as dashboard/app.js
    participant Svc as Service Endpoints (localhost or https://)

    Browser->>Caddy: GET / (or open dashboard/index.html via file://)
    Caddy-->>Browser: index.html + styles.css + app.js
    Browser->>JS: init()
    JS->>JS: renderReferenceList(QUICK_COMMANDS, INTERNAL_DNS_ITEMS)
    JS->>JS: bind listeners (mode-local, mode-online, check-status-btn, service-filter)
    JS->>JS: loadConfig()
    alt protocol == "file:"
        JS->>JS: state.config = {}, configSource = "file:// (offline fallback)"
    else HTTP/HTTPS
        JS->>Caddy: fetch("/config.json", cache:"no-store", timeout 1500ms)
        alt 200 OK JSON object
            Caddy-->>JS: 9 hostname keys from .env
            JS->>JS: state.config = data, configSource = "Caddy /config.json"
        else non-2xx / abort / error
            JS->>JS: fallback configSource ("default (no /config.json)" or "offline fallback")
        end
    end
    JS->>JS: state.mode = hasAnyPublicConfig || isBrowserOnPublicHost ? "online" : "local"
    opt state.mode == "local" and HTTP/HTTPS
        JS->>Caddy: GET /api/control/status (timeout 2500ms)
        alt 200 OK JSON (private mode)
            Caddy-->>JS: optional groups snapshot (desired, status, in_sync)
            JS->>JS: show #optional-controls & apply group badges to cards
        else absent / error (public mode)
            JS->>JS: hide #optional-controls
        end
    end
    JS->>JS: updateHeaderState() & renderOptionalControls() & renderServices()
    opt User clicks "Check Status"
        JS->>Svc: Promise.all(probeUrl(target.probeUrl, 2200ms), mode:"no-cors")
        Svc-->>JS: opaque response (true) or network error/abort (false)
        JS->>JS: update summary & re-render status chips
    end
```

## Trigger

- Opening `http://localhost:8090` (private mode), `https://<DASHBOARD_HOSTNAME>` (public mode), or `dashboard/index.html` directly via `file://` (`dashboard/index.html:95-100`).
- Subsequent user interactions: clicking `#mode-local` / `#mode-online` (`dashboard/app.js:685-690`), clicking `#check-status-btn` (`dashboard/app.js:691-693`), typing in `#service-filter` (`dashboard/app.js:694-697`), or clicking a Quick Reference `Copy` button (`dashboard/app.js:588-589`).

## Path — [CONFIRMED unless labelled]

1. Browser loads `dashboard/index.html:1-100`, stylesheet `dashboard/styles.css` (656 lines), and executes `dashboard/app.js:1-708` (IIFE, `"use strict"`). `init()` runs immediately at `dashboard/app.js:707`.
2. `init()` (`dashboard/app.js:681-705`) renders two static reference lists via `renderReferenceList()` (`dashboard/app.js:566-596`): `QUICK_COMMANDS` (4 commands, `dashboard/app.js:145-163`) and `INTERNAL_DNS_ITEMS` (6 addresses, `dashboard/app.js:165-172`).
3. `loadConfig()` (`dashboard/app.js:245-275`):
   - Short-circuits on `window.location.protocol === "file:"` with `state.config = {}` and `state.configSource = "file:// (offline fallback)"`.
   - Otherwise fetches `"/config.json"` with `cache: "no-store"` and an `AbortController` timeout of `1500` ms (`dashboard/app.js:252-258`).
   - Non-OK responses set `"default (no /config.json)"`; thrown/aborted requests set `"offline fallback"`. Valid JSON objects set `state.config = data` and `"Caddy /config.json"`.
4. Mode auto-detection (`dashboard/app.js:700-701`): sets `state.mode = "online"` if either `hasAnyPublicConfig(state.config)` (`dashboard/app.js:241-243`, checks the 9 `PUBLIC_CONFIG_KEYS` via `isRealPublicHostname()`, rejecting empty strings, strings starting with `":"`, unsubstituted `"{$..."`, and `localhost`/`127.0.0.1`/`::1`) **or** `isBrowserOnPublicHost()` (`dashboard/app.js:226-239`) returns `true`. Otherwise `"local"`.
5. `updateHeaderState()` (`dashboard/app.js:343-366`) updates active button classes, `aria-pressed`, `#env-badge` (`"Online (Public)"` vs `"Local (Private)"`), and `#config-source-badge`.
6. `renderServices()` (`dashboard/app.js:368-522`) filters the 3 `SERVICE_GROUPS` (`AI & Agents`: 4, `Data & Search`: 4, `Observability & Storage`: 2 — 10 cards total, `dashboard/app.js:24-143`) by `name`, `description`, `internalDns`, or group `title`.
7. For each visible service, `resolveServiceTarget(service)` (`dashboard/app.js:277-319`) computes `{ url, probeUrl, displayUrl, disabled, note, badgeOverride }`:
   - In `local` mode: returns `service.localUrl` and `service.probeUrl || service.localUrl` (note: `qdrant` probes `/healthz`, `minio` probes `http://localhost:9010/minio/health/live` while linking to `:9011`, `dashboard/app.js:84-86,132-134`).
   - In `online` mode: services with `localOnly: true` (`qdrant`, `minio`) render as disabled `<article>` with `"local-only"`. Services with a valid `state.config[configKey]` render as `<a target="_blank" rel="noopener noreferrer">` with `normalizePublicUrl()`. `ollama` and `searxng` add a note reminding that their Caddyfile blocks are commented by default (`dashboard/app.js:58,108,299-301`).
8. Clicking **Check Status** runs `checkAllStatuses()` (`dashboard/app.js:615-666`): guards against concurrent runs via `state.checking`, sets all enabled targets to `"checking"`, and runs `Promise.all` over `probeUrl(target.probeUrl, 2200)` (`dashboard/app.js:598-613`). `probeUrl` performs `fetch(url, { mode: "no-cors", cache: "no-store", signal })` and returns `true` whenever `fetch` resolves (ignoring HTTP status codes).
9. Clicking **Copy** runs `copyText()` (`dashboard/app.js:535-564`): uses `navigator.clipboard.writeText` when `window.isSecureContext` is true, otherwise creates a hidden `<textarea>` and calls `document.execCommand("copy")`, then shows `#toast` for `2000` ms (`dashboard/app.js:524-533`).
10. Switching mode via `setMode()` (`dashboard/app.js:668-679`) clears `state.statuses`, resets `#reachability-summary`, and re-renders.

## Data touched

| Value | Where it is stored | Which flow writes it |
| :--- | :--- | :--- |
| Hostname config JSON (9 keys) | Caddy `/config.json` response -> in-memory `state.config` | `.env` -> Caddy (`Caddyfile:8-12`) -> `loadConfig()` (`dashboard/app.js:245-275`) |
| Static catalog of 10 services | Hardcoded `SERVICE_GROUPS` (`dashboard/app.js:24-143`) | Source code |
| Quick commands & internal DNS | Hardcoded `QUICK_COMMANDS`, `INTERNAL_DNS_ITEMS` (`dashboard/app.js:145-172`) | Source code |
| UI state (`mode`, `filter`, `statuses`, `checking`) | In-memory `state` object (`dashboard/app.js:186-193`) | `init()`, `setMode()`, `checkAllStatuses()`, filter listener |
| Toast timer handle | Module-level `toastTimer` (`dashboard/app.js:195`) | `showToast()` (`dashboard/app.js:524-533`) |

## Failure modes — [CONFIRMED from code, not observed]

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| Opened via `file://` | Skips `fetch("/config.json")` (`dashboard/app.js:246-250`) | Badge shows `Config: file:// (offline fallback)`; local URLs used |
| `/config.json` > 1500 ms or network error | `AbortController` aborts; catch swallows error (`dashboard/app.js:252-274`) | Badge shows `Config: offline fallback`; silent fallback to `local` (unless on public host) |
| `/config.json` returns non-2xx | Leaves `state.config = {}` (`dashboard/app.js:260-264`) | Badge shows `Config: default (no /config.json)` |
| Service returns HTTP 404/500/502 on probe | `fetch(..., { mode: "no-cors" })` resolves with opaque response -> returns `true` (`dashboard/app.js:602-607`) | **False positive**: service chip shows green `"Reachable"` |
| Service unreachable or > 2200 ms on probe | Catch swallows error -> returns `false` (`dashboard/app.js:608-610`) | Chip shows `"Unreachable"` (no error reason shown) |
| Concurrent Click on Check Status | Early return if `state.checking` is `true` (`dashboard/app.js:616-618`) | Button disabled & spinning; click ignored |
| `Check Status` in Online mode with no configured hosts | Early return (`dashboard/app.js:633-636`) | `"No exposed endpoints to check in current mode."` |
| `navigator.clipboard` fails / non-HTTPS context | Falls back to hidden `<textarea>` + `document.execCommand("copy")` (`dashboard/app.js:535-564`) | Toast `"Copied to clipboard"` or `"Copy failed — select manually"` |
| Empty filter match | Renders `.empty-state` div (`dashboard/app.js:516-521`) | `'No services match "<query>".'` |

## What is NOT in this flow

- **No authentication**: Dashboard and `/config.json` are unauthenticated.
- **No persistence**: Mode choice and filter string are not saved to `localStorage` or URL query params.
- **No auto-polling**: Status checks only run when the user explicitly clicks **Check Status**.
- **No deep health checks**: `dashboard/app.js` never parses JSON from `/healthz` or checks Postgres/Redis/ClickHouse directly.
- **No `caddy` / `postgres` / `clickhouse` / `redis` cards**: Only 10 user-facing services are listed in `SERVICE_GROUPS`.
- **Optional control buttons in public mode or `file://`**: `#optional-controls` renders only when `GET /api/control/status` returns 200 OK in `local` mode (deployed exclusively by `docker-compose.override.private.yml`). See [Flow 4](./optional-services-control.md).

## Observations — [INFERRED, not verified at runtime]

- **False-positive probes via `no-cors`**: Because Caddy/Kong/reverse proxies return HTTP 401/403/502 responses without throwing a network error, `mode: "no-cors"` (`dashboard/app.js:603`) marks a crashed backend behind a live Caddy proxy as `"Reachable"`.
- **Minor XSS hardening note**: `renderServices()` safely uses `textContent` for user filter echo and service fields (`dashboard/app.js:519`), using `innerHTML` only for hardcoded `ICONS` SVG strings (`dashboard/app.js:441`).
- **Stale comment/env doc**: `.env.example:19` says the dashboard defaults to port `80`, whereas `dashboard/app.js` and `README.md:53` target `http://localhost:8090`.

## Where the trace stops

The trace stops at outbound browser `fetch` calls to `/config.json` (handled by Caddy, see Flow 3) and to each service's `probeUrl` (opaque responses prevent reading headers, status codes, or bodies inside browser JS).
