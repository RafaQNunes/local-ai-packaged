# The Spine

If you only have one hour to understand MyHub (`localai`), read these files in order:

| # | Path | Responsibility | Why it matters |
| :--- | :--- | :--- | :--- |
| 1 | `AGENTS.md` | Authoritative repo guide & port table | Summarizes dual-DB rules, guardrails, and corrections vs legacy README. |
| 2 | `start_services.py` | CLI bootstrap, upgrade, & preflight script | Shows how `.env`, Supabase sparse-clone, SearXNG first-run, and Compose startup are orchestrated. |
| 3 | `docker-compose.yml` | Core stack topology | Defines all 13 services, 12 volumes, Ollama profiles, and `include: ./supabase/docker/docker-compose.yml`. |
| 4 | `docker-compose.override.private.yml` | Localhost port bindings | Authoritative source of private `127.0.0.1` ports for local development. |
| 5 | `Caddyfile` | Reverse proxy & `/config.json` endpoint | Maps public hostnames and internal `:8001`–`:8008` blocks; exposes runtime config to the dashboard. |
| 6 | `dashboard/app.js` | Static landing portal logic | Zero-dependency UI that auto-detects Local vs Online mode and probes service reachability. |
| 7 | `searxng/settings-base.yml` | SearXNG base template | Shows the shared `redis://redis:6379/0` coupling with Langfuse. |

> **Archived / optional**: `archive/n8n_pipe.py` (git-ignored) was removed from the active spine because Open WebUI talks directly to Ollama by default; keep it in mind only if you manually enable an Open WebUI -> n8n webhook pipe.
