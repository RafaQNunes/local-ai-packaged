# Codebase Map — MyHub (`localai`)

Persistent, evidence-based map of the **MyHub (`localai`)** repository: a Docker Compose-orchestrated self-hosted AI stack with a Python CLI bootstrapper and a zero-dependency static dashboard.

- **Last generated**: `2026-12-24`
- **Commit**: `7c8ac53`
- **Archetypes**: Infrastructure as Code (Docker Compose) · CLI tool (`start_services.py`) · Static Frontend (`dashboard/`)

## Start here

- [TL;DR](./01-tldr.md) — Overview, archetypes, data stores, external services, and top 5 facts.
- [System Architecture](./02-system-architecture.md) — Deployment-boundary Mermaid diagram, private vs. public modes, resource limits, and healthchecks.
- [The Spine](./05-the-spine.md) — The 10 most central files in the repository.
- [Recommended Reading Order](./06-recommended-reading-order.md) — 10-step onboarding sequence.

## Architecture

- [System Architecture](./02-system-architecture.md)
- [Dependency Graph](./03-dependency-graph.md) — Directory-grouped configuration, bootstrap, and unwired archive couplings.

## Data Flows

- [Flow 1 — Stack Bootstrap (`start_services.py`)](./04-data-flows/stack-bootstrap.md) — CLI parsing, `.env` validation, Supabase sparse-clone, SearXNG prep, two-stage Compose startup, and `ollama-pull-llama-*`.
- [Flow 2 — Dashboard Loading & Status Probing (`dashboard/`)](./04-data-flows/dashboard-loading.md) — Static render, `/config.json` fetch, mode auto-detection, `no-cors` probes, filter, and clipboard fallback.
- [Flow 3 — Caddy Ingress & Routing (`Caddyfile`)](./04-data-flows/caddy-ingress-and-routing.md) — Host listeners, `/config.json` responder, active vs. commented reverse proxies, `caddy-addon/*.conf`, and public port resets.

## Understanding

- [Key Concepts](./08-key-concepts.md) — Dual Postgres + SQLite, immutable secrets, shared Redis, internal DNS, `NODES_EXCLUDE=[]`, doc-vs-code conflicts, and `Follow one real request`.
- [Potentially AI-Assisted Code](./07-potentially-ai-assisted-code.md) — Evidence-based review candidates.
- [Open Questions & What Was Not Explored](./09-open-questions.md) — Confirmed unknowns, questions for the developer, and explicit map edges.
