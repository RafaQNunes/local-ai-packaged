# Recommended Reading Order

Minimal sequence to onboard in under 30 minutes without random browsing.

1. **`README.md`** — High-level stack overview, 3-bucket directory layout, and quick start.
2. **`AGENTS.md`** — Operational guardrails, ports, internal DNS, WSL2 storage rule, and commands.
3. **`docs/folders-and-volumes.md`** — Complete `config/` + `data/` tree, Docker named volumes, Supabase schemas, and future container conventions.
4. **`.env.example`** — Required secrets, `DATA_DIR` / future overrides, public hostnames, default Ollama models, and Bifrost/Langfuse env vars.
5. **`docker-compose.yml`** — Service topology, named volumes, `${DATA_DIR:-./data}` bind mounts, profiles, resource limits, and healthchecks.
6. **`docker-compose.override.private.yml`** & **`docker-compose.override.public.yml`** — How private loopback + control plane differ from public edge-only exposure.
7. **`start_services.py`** — Bootstrap order, `resolve_data_dir()` / `ensure_data_directories()`, `.env` checks, Supabase sparse-clone, runtime config generation, and `--check`/`--upgrade`.
8. **`config/bifrost/config.base.json`** & **`config/caddy/Caddyfile`** — Gateway routing/OTel template and edge ingress / `/srv/runtime/dashboard/config.json` serving.
9. **`manage_services.py`**, **`tests/test_manage_services.py`**, and **`dashboard/app.js`** — Optional-group lifecycle, Docker socket proxy guardrails, and pure static dashboard UI wiring.
