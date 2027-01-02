# Flow 4 — Dashboard Loading & Probes (`dashboard/`)

Archetype strategy: **Static Frontend** (page boot → generated config & live metrics fetch → state resolution → DOM render & auto-refresh).

```mermaid
flowchart LR
  LOAD["Browser loads dashboard/index.html + app.js"] --> REF["Render Quick Reference & Internal DNS"]
  LOAD --> CFG{"protocol === file:?"}
  CFG -->|"Yes"| OFFLINE["config={} · mode=local · controlAvailable=false"]
  CFG -->|"No"| FETCH_CFG["GET /config.json (data/runtime/dashboard/config.json, 1500ms)"]
  FETCH_CFG --> MODE{"Public hostname in config or window.location?"}
  MODE -->|"Online"| RENDER["updateHeaderState() · renderServices()"]
  MODE -->|"Local"| METRICS["GET /api/control/metrics (fallback: read-only /status)"]
  METRICS --> RENDER
  RENDER -->|"Click Refresh (no control)"| PROBE["Parallel no-cors fetch (2200ms) → Reachable / Unreachable"]
  RENDER -->|"Click Start/Stop/Sync"| POST["POST /api/control/* + X-MyHub-Control: 1<br/>(120s group / 300s all)"]
```

## Trigger

- Browser navigates to `http://localhost:8090` (private), `https://<DASHBOARD_HOSTNAME>` (public), or opens `dashboard/index.html` directly via `file://`.
- User clicks **Local/Online**, **Refresh**, **Filter**, **Copy**, or inline card **Start / Stop** and batch controls.

## Path — CONFIRMED

1. `init()` binds listeners, applies saved theme (`localStorage["myhub.theme"]`), and renders static `INTERNAL_DNS_ITEMS`.
2. `loadConfig()` skips fetch on `file://`; otherwise calls `GET /config.json` (`cache: "no-store"`, `1500ms` timeout), served by Caddy from `/srv/runtime/dashboard` (`data/runtime/dashboard/config.json`: escaped JSON; `stack_profile` and commented/unset services omitted in public mode).
3. Mode auto-detection sets `state.mode = "online"` if `hasAnyPublicConfig(state.config)` or `isBrowserOnPublicHost()`; else `"local"`.
4. In `local` mode, `init()` calls `loadMetrics()` (`GET /api/control/metrics`), falling back to read-only `GET /api/control/status` if metrics fail. Neither endpoint mutates `services-state.json`.
5. `renderServices()` renders a **unified single card per service** across 3 sections (`AI & Agents` incl. `ComfyUI`, `Data & Search`, `Observability & Storage`), and `renderMetricsSummary()` renders 5 metric cards (incl. **ComfyUI VRAM** showing `Stopped`, `used / total` + GPU names, `CPU mode`, or `Offline`), preserving keyboard focus across refreshes via `data-toggle-group` and adding contextual `aria-label`s to Start/Stop buttons. Toolbar shows `8 controllable` optional groups.
6. **Auto-refresh & backoff**: chained `setTimeout` ticker supports `15s / 30s / 60s / Off` (`localStorage["myhub.refreshInterval"]`), pauses when `document.hidden` or `state.checking`, clamps displayed countdown to `>= 0`, and backs off exponentially up to `60s` on metrics failure (showing `stale · retry in Xs`).
7. **On-demand probes**: without `stack-control`, `refreshAll()` runs parallel `no-cors` `fetch()` probes (`2200ms` timeout) and labels responsive endpoints **`Reachable`** (never `Running`, because opaque responses cannot distinguish HTTP 200 from 4xx/5xx).
8. **Control mutations**: `runControlAction()` sends `POST /api/control/*` with header `X-MyHub-Control: 1` (`120s` timeout for single groups, `300s` for `all`), locks buttons while `state.controlBusy`, refreshes metrics, and displays a toast.

## Data touched

| Value | Where stored | Written by |
| :--- | :--- | :--- |
| UI `state` (`mode`, `config`, `filter`, `statuses`, `metrics`, `metricsFailed`, `metricsBackoff`, `controlState`, `controlBusy`) | In-memory JS object (`dashboard/app.js`) | `loadConfig()`, `loadMetrics()`, `loadOptionalControlStatus()`, `refreshAll()`, `runControlAction()`, `setMode()` |
| Theme & refresh interval | `localStorage` (`myhub.theme`, `myhub.refreshInterval`) | `toggleTheme()`, interval `<select>` handler |

## Failure modes — CONFIRMED from code

| Failure | What the code does | What the user sees |
| :--- | :--- | :--- |
| `/config.json` missing/non-200/timeout | Caught; falls back to `config={}` | Local default URLs |
| `/api/control/metrics` fails | Exponential backoff (up to `60s`), `metricsFailed=true` | Header shows `stale · retry in Xs` (no 1s retry storm or negative countdown) |
| Manual **Refresh** clicked while poll in flight | `loadMetrics()` returns `"skipped"` | `"Refresh already in progress…"` (no false failure message) |
| `POST /api/control/*` fails or times out | Caught; unlocks buttons in `finally` | Toast shows API error or timeout message |
| `no-cors` probe returns HTTP 4xx/5xx | Opaque response resolves | Labeled `Reachable` |

## What is NOT in this flow

- Does **not** persist `state.mode` or filter text across reloads.
- Does **not** read `/state/services-state.json` directly (Caddy no longer serves `/state/*`).

## Where the trace stops

Stops at browser `fetch()` boundaries (`/config.json`, `/api/control/*`, and opaque `no-cors` service probes).
