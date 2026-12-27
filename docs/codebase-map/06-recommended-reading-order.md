# Recommended Reading Order

Minimal sequence to onboard in under 30 minutes without random browsing.

1. **`README.md`** — High-level stack overview, setup commands, and quick start.
2. **`AGENTS.md`** — Operational guardrails, ports, internal DNS, and commands.
3. **`.env.example`** — Required secrets, public hostnames, default Ollama models (`DEFAULT_CHAT_MODEL`, `DEFAULT_EMBEDDING_MODEL`), and Bifrost/Langfuse env vars.
4. **`docker-compose.yml`** — Service topology, volumes, profiles, resource limits, and healthchecks.
5. **`docker-compose.override.private.yml`** & **`docker-compose.override.public.yml`** — How private loopback + control plane differ from public edge-only exposure.
6. **`start_services.py`** — Bootstrap order, `.env` checks, Supabase sparse-clone, SearXNG self-heal, and `--check`/`--upgrade`.
7. **`bifrost/config.json`** & **`Caddyfile`** — Gateway routing/OTel config and edge ingress / `/config.json` generation.
8. **`manage_services.py`**, **`tests/test_manage_services.py`**, and **`dashboard/app.js`** — Optional-group lifecycle, Docker socket proxy guardrails, and dashboard UI wiring.
