# Codebase Map — MyHub (`localai`)

Evidence-based, token-economical map of **MyHub (`localai`)**: a Docker Compose self-hosted AI stack with Python CLI orchestrators, a private control API, and a static dashboard.

- **Last updated**: `2026-12-30`
- **Commit**: `5f3e4d0` (+ `STACK_PROFILE`, 7 optional groups, `/api/control/metrics`, unified dashboard)
- **Archetypes**: Infrastructure as Code (Docker Compose) · CLI tools (`start_services.py`, `manage_services.py`) · Private HTTP API (`stack-control`) · Static Frontend (`dashboard/`)

## Start here

- [TL;DR](./01-tldr.md) — Overview, archetypes, stores, models, and top 5 facts.
- [System Architecture](./02-system-architecture.md) — Five-tier Mermaid map, private vs. public modes, resource limits, healthchecks.
- [The Spine](./05-the-spine.md) — Core files that govern the stack.
- [Folders & Volumes Inventory](../folders-and-volumes.md) — Read-only inventory of host bind mounts, Docker named volumes, and Supabase DB schemas.
- [Recommended Reading Order](./06-recommended-reading-order.md) — Fast onboarding sequence.

## Architecture

- [System Architecture](./02-system-architecture.md)
- [Dependency Graph](./03-dependency-graph.md) — Directory-grouped config, script, and unwired archive links.

## Data Flows

- [Flow 1 — Stack Bootstrap](./04-data-flows/stack-bootstrap.md) — `start_services.py` preflight, Supabase sparse-clone & scoped `.env`, SearXNG setup, single-pass Compose start.
- [Flow 2 — Bifrost AI Gateway & OTel](./04-data-flows/bifrost-gateway.md) — `bifrost/config.json`, SQLite stores, Ollama routing, optional Langfuse v4 OTel.
- [Flow 3 — Optional Services Control](./04-data-flows/optional-services-control.md) — `manage_services.py` CLI, 7 optional groups, `stack-control` API & read-only `/metrics` via `docker-socket-proxy`.
- [Flow 4 — Dashboard Loading & Probes](./04-data-flows/dashboard-loading.md) — Unified single-card-per-service `dashboard/`, `/config.json` `stack_profile`, live polling & light/dark theme.
- [Flow 5 — Caddy Ingress & Routing](./04-data-flows/caddy-ingress-and-routing.md) — `Caddyfile`, private control addon, public port resets.

## Understanding

- [Key Concepts](./08-key-concepts.md) — Data stores, models, immutable secrets, Langfuse v4 RAM ceiling, doc-vs-code conflicts, sample request.
- [Potentially AI-Assisted Code](./07-potentially-ai-assisted-code.md) — Review candidates.
- [Open Questions & Map Edges](./09-open-questions.md) — Unknowns, developer questions, and unexplored areas.
