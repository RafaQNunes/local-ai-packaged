# Flow 4 — Dashboard Loading & Probes (`dashboard/`)

Archetype strategy: **Static Frontend** (page boot → config & control fetch → state resolution → DOM render & user probes). Diagram embedded below.

```mermaid
flowchart LR
  LOAD["Browser loads dashboard/index.html + app.js"] --> REF["Render QUICK_COMMANDS & INTERNAL_DNS_ITEMS"]
  LOAD --> CFG{"protocol === file:?"}
  CFG -->|"Yes"| OFFLINE["config={} · mode=local · controlAvailable=false"]
  CFG -->|"No"| FETCH_CFG["GET /config.json (1500ms timeout)"]
  FETCH_CFG --> MODE{"Public hostname in config or window.location?"}
  MODE -->|"Online"| RENDER["updateHeaderState() · renderOptionalControls() · renderServices()"]
  MODE -->|"Local"| CTRL["GET /api/control/status (2500ms timeout)"]
  CTRL --> RENDER
  RENDER -->|"Click Check Status"| PROBE["Parallel no-cors fetch (2200ms) → Reachable / Unreachable"]
  RENDER -->|"Click Start/Stop/Sync"| POST["POST /api/control/* (120000ms) → update state & toast"]
```

## Trigger

- Browser navigates to `http://localhost:8090` (private), `https://<DASHBOARD_HOSTNAME>` (public), or opens `dashboard/index.html` directly via `file://`.
- User clicks **Local/Online**, **Check Status**, **Filter**, **Copy**, or Optional Services buttons (`dashboard/app.js:968-1018`).

## Path — CONFIRMED unless labelled

1. `init()` (`dashboard/app.js:968-1018`) renders static `QUICK_COMMANDS` (`160-198`) and `INTERNAL_DNS_ITEMS` (`200-208`, including `http://bifrost:4000/v1`) and binds event listeners.
2. `loadConfig()` (`286-316`) skips fetch on `file://`; otherwise calls `GET /config.json` (`cache: "no-store"`, `1500ms` abort timeout).
3. Mode auto-detection (`1007-1008`): sets `state.mode = "online"` if `hasAnyPublicConfig(state.config)` (`PUBLIC_CONFIG_KEYS` at `210-221`, checking non-loopback, non-`:port`, non-`{$...}`) or `isBrowserOnPublicHost()`; else `"local"`.
4. If `state.mode === "local"`, `init()` calls `loadMetrics()` (`GET /api/control/metrics`, falling back to `GET /api/control/status` if metrics fail). Metrics provide container state, CPU%, RAM (`usage - inactive_file`), Ollama VRAM (`/api/ps`), `detected_profile`, and group `in_sync` status without mutating `services-state.json`.
5. `renderServices()` renders a **unified single card per service** across 3 sections (`AI & Agents`, `Data & Search`, `Observability & Storage`), embedding status, clickable title/URL, internal DNS, live RAM/CPU/container bar, saved state, impact note, and inline **Start / Stop** buttons for all 7 optional groups (`Core` / `Protected core` pill for protected services). There is no duplicate "Optional Services" card grid.
6. **Auto-refresh & theme**: chained `setTimeout` ticker supports `15s / 30s / 60s / Off` (default `30s`, stored in `localStorage["myhub.refreshInterval"]`), pauses when `document.hidden` is true, and refreshes immediately on returning to the tab. Light/dark toggle persists in `localStorage["myhub.theme"]` (`data-theme="light"` on `<html>`).
7. **Quick Reference**: `buildQuickCommands()` omits `--profile` on `start_services.py` commands (`.env` `STACK_PROFILE` governs) and injects `stack_profile` into `docker compose ... down`.
7. **On-demand reachability** (`checkAllStatuses()`, `668-720`): fires parallel `fetch(url, { mode: "no-cors", cache: "no-store" })` (`probeUrl()`, `651-666`, `2200ms` timeout) using `probeUrl` (e.g. `http://localhost:4000/health` for Bifrost, `http://localhost:6333/healthz` for Qdrant, `http://localhost:9010/minio/health/live` for MinIO) or `probePath` (`n8n` `/healthz`).
8. **Control mutations** (`runControlAction()`, `914-953`): sends `POST /api/control/*` with a `120000ms` timeout, locks all control buttons while `state.controlBusy` is true, updates `state.controlState`, re-renders, and shows a `2000ms` toast (`571-580`).

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| UI `state` (`mode`, `config`, `filter`, `statuses`, `controlState`, `controlBusy`) | In-memory JS object (`dashboard/app.js:234-245`) | `loadConfig()`, `loadOptionalControlStatus()`, `checkAllStatuses()`, `runControlAction()`, `setMode()` |
| Rendered DOM cards & badges | Browser DOM (`dashboard/index.html`) | `renderServices()`, `renderOptionalControls()`, `updateHeaderState()` |

## Failure modes — CONFIRMED from code, not observed

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| `/config.json` fails, non-200, or exceeds `1500ms` | Caught (`318-320`); sets `config={}`, `configSource="offline fallback"` | Falls back silently to Local URLs |
| `/api/control/status` returns 404/error or exceeds `2500ms` (e.g. public mode) | Caught (`906-908`); `controlAvailable=false` | Optional Services panel stays `hidden` |
| `POST /api/control/*` fails or exceeds `120s` | Caught (`932-944`); unlocks buttons in `finally` | Toast shows API error or `"Control request failed or timed out"` |
| `no-cors` probe returns HTTP 4xx/5xx | `fetch` still resolves opaque response (`648-653`) | Marked `Reachable` (cannot distinguish HTTP 500 from 200) |
| Clipboard API unavailable (insecure origin / `file://`) | Falls back to hidden `<textarea>` + `execCommand("copy")` (`593-610`) | Toast `"Copied to clipboard"` or `"Copy failed"` |

## What is NOT in this flow

- Does **not** persist `state.mode` or filter text to `localStorage` or URL params (resets on reload).
- Does **not** poll container status automatically (manual **Check Status** or **Sync** only).
- Does **not** read `/state/services-state.json` directly (even though `Caddyfile:14-18` exposes `/state/*`); it always reads `/api/control/status`.

## Observations — INFERRED, not verified at runtime

- Service catalog in `dashboard/app.js:26-158` is hardcoded; adding/renaming a service in `docker-compose.yml` requires matching updates in `app.js` and `Caddyfile`.
- `dashboard/index.html:79` footer note still says "Shared `redis` stays running for SearXNG and n8n", although `n8n` does not configure Redis.

## Where the trace stops

Stops at browser `fetch()` boundaries (`/config.json`, `/api/control/*`, and opaque `no-cors` service probes).
