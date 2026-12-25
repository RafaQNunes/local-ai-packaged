# Potentially AI-Assisted Code

These sections exhibit patterns that deserve extra human review — whether AI-assisted, adapted from templates, or organically accumulated over time. This document distinguishes **observed evidence** from **interpretation** and does not assert authorship.

## 1. Regex-based in-place YAML mutation — `start_services.py:364-442`

- **Evidence**: `check_and_fix_docker_compose_for_searxng()` extracts the `  searxng:` block using a multiline regex (`start_services.py:384-387`) and matches exact 4- and 6-space indentation (`start_services.py:394-398`) to comment/uncomment `cap_drop: - ALL`. Any exception is caught and printed without failing (`start_services.py:441-442`).
- **Why review**: Formatting changes in `docker-compose.yml` silently disable the toggle. Because `searxng/uwsgi.ini` does not currently exist, `searxng` stays without `cap_drop: - ALL`.

## 2. Identical duplicate public override files — `docker-compose.override.public.yml:1-9`, `docker-compose.override.public.supabase.yml:1-9`

- **Evidence**: Both 9-line files contain the exact same `ports: !reset null` declarations for `analytics`, `kong`, and `supavisor`.
- **Why review**: Maintaining two identical copies creates drift risk if another Supabase service ever exposes a host port.

## 3. False-positive `no-cors` health probes & legacy clipboard fallback — `dashboard/app.js:535-564,598-613`

- **Evidence**: `probeUrl()` treats any resolved `fetch(url, { mode: "no-cors" })` as `true` (including HTTP 4xx/5xx opaque responses). `copyText()` includes a hidden `<textarea>` + deprecated `document.execCommand("copy")` fallback alongside `navigator.clipboard.writeText`.
- **Why review**: The `no-cors` fallback is pragmatic for cross-origin local ports without CORS headers, but can mislead operators during outages (e.g., Caddy returning `502 Bad Gateway` still displays `"Reachable"`).

## 4. Redundant two-stage Compose boot — `docker-compose.yml:1-2`, `start_services.py:262-308,561-568`

- **Evidence**: `docker-compose.yml:1-2` already has `include: - ./supabase/docker/docker-compose.yml`, yet `start_services.py` invokes `docker compose up -d` on Supabase separately, sleeps `10` seconds (`time.sleep(10)`), and then invokes `docker compose up -d` on `docker-compose.yml` (which includes Supabase again).
- **Why review**: Unclear whether the 10-second sleep is still needed when `depends_on` healthchecks could be used instead.

## 5. Archived Open WebUI pipe quirks — `archive/n8n_pipe.py` (unwired)

- **Evidence**: Unused `pass` in `__init__` (`archive/n8n_pipe.py:50`), stray leading slash in status message `"/Calling N8N Workflow..."` (`archive/n8n_pipe.py:88`), and return type annotation `-> Optional[dict]` (`archive/n8n_pipe.py:80-86`) while returning `n8n_response` (typically a string, line `148`).
- **Why review**: Only relevant if someone re-imports this archived function into Open WebUI.
