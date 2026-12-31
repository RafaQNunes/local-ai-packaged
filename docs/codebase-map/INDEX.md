# Codebase Map — MyHub (`localai`)

Evidence-based, token-economical map of **MyHub (`localai`)**: a Docker Compose self-hosted AI stack with Python CLI orchestrators, a private authenticated control API, and a static dashboard.

- **Last updated**: `2026-12-31`
- **Based on commit**: `d514abe` (+ security hardening, pinned image versions, `bifrost/config.base.json`, `dashboard/config.json`, `STACK_CONTROL_TOKEN`, English docs & update/replication guides)
- **Archetypes**: Infrastructure as Code (Docker Compose) · CLI tools (`start_services.py`, `manage_services.py`) · Private HTTP API (`stack-control`) · Static Frontend (`dashboard/`)

## Start here

- [TL;DR](./01-tldr.md) — Overview, archetypes, stores, models, and top 5 facts.
- [System Architecture](./02-system-architecture.md) — Five-tier Mermaid map, private vs. public modes, resource limits, healthchecks.
- [The Spine](./05-the-spine.md) — Core files that govern the stack.
- [Folders & Volumes Inventory](../folders-and-volumes.md) — Read-only inventory of host bind mounts, Docker named volumes, and Supabase DB schemas (English).
- [Setup, Updates & Replication Tutorial](../setup-tutorial.md) — Step-by-step setup, safe upgrades, and clean rebuild playbooks.
- [Recommended Reading Order](./06-recommended-reading-order.md) — Fast onboarding sequence.

## Architecture

- [System Architecture](./02-system-architecture.md)
- [Dependency Graph](./03-dependency-graph.md) — Directory-grouped config, script, generated runtime files, and unwired archive links.

## Data Flows

- [Flow 1 — Stack Bootstrap](./04-data-flows/stack-bootstrap.md) — `start_services.py` preflight, `STACK_CONTROL_TOKEN`, Supabase sparse-clone & scoped LF `.env`, Bifrost/Dashboard/SearXNG generation, single-pass Compose start with `--remove-orphans`.
- [Flow 2 — Bifrost AI Gateway & OTel](./04-data-flows/bifrost-gateway.md) — `bifrost/config.base.json` → gitignored `bifrost/config.json`, SQLite stores, Ollama routing, optional Langfuse v4 OTel.
- [Flow 3 — Optional Services Control](./04-data-flows/optional-services-control.md) — `manage_services.py` CLI, 7 optional groups, authenticated `stack-control` API (`X-Control-Token`, CSRF, `Host`), cross-process file lock & read-only `/status` + `/metrics`.
- [Flow 4 — Dashboard Loading & Probes](./04-data-flows/dashboard-loading.md) — Unified single-card-per-service `dashboard/`, generated `/config.json`, live polling with backoff, `X-MyHub-Control` header & light/dark theme.
- [Flow 5 — Caddy Ingress & Routing](./04-data-flows/caddy-ingress-and-routing.md) — `Caddyfile`, `(security_headers)` snippet, private token-injecting control addon, public port resets (no `/state/*` route).

## Understanding

- [Key Concepts](./08-key-concepts.md) — Data stores, models, pinned image versions, immutable secrets, Langfuse v4 RAM ceiling, security boundaries, sample request.
- [Potentially AI-Assisted Code](./07-potentially-ai-assisted-code.md) — Review candidates.
- [Open Questions & Map Edges](./09-open-questions.md) — Unknowns, developer questions, and unexplored areas.
