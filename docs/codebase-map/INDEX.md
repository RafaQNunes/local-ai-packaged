# Codebase Map — MyHub (`localai`)

Persistent, evidence-based map of the **MyHub (`localai`)** repository: a Docker Compose-orchestrated self-hosted AI stack with a Python CLI bootstrapper and a zero-dependency static dashboard.

- **Last generated**: `2026-12-26`
- **Commit**: `a603c9d` (+ LiteLLM & Langfuse v4 integration)
- **Archetypes**: Infrastructure as Code (Docker Compose) · CLI tools (`start_services.py`, `manage_services.py`, `manage_litellm.py`) · Private HTTP Control API (`stack-control`) · Static Frontend (`dashboard/`)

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
- [Flow 3 — Caddy Ingress & Routing (`Caddyfile`)](./04-data-flows/caddy-ingress-and-routing.md) — Host listeners, `/config.json` responder, `/state/*` and `/api/control/*` private wiring, active vs. commented reverse proxies, `caddy-addon/*.conf`, and public port resets.
- [Flow 4 — Optional Services Control (`manage_services.py` & `stack-control`)](./04-data-flows/optional-services-control.md) — Independent CLI + private HTTP API (`docker-socket-proxy`), staged `langfuse` lifecycle, `redis` exclusion, and synchronized gitignored state JSON.
- [Flow 5 — LiteLLM Gateway & Key Management (`litellm/` & `manage_litellm.py`)](./04-data-flows/litellm-gateway-and-keys.md) — Least-privilege Supabase schema `litellm`, wildcard Ollama routing, Redis DB `/1` cache, Open WebUI virtual key integration, opt-in `langfuse_otel` v4 tracing, backup/restore, and masked vs. decrypted key export.
- [Langfuse v4 Observability & Low-RAM Guide](../langfuse-v4-observability.md) — Clean-start v4 cutover, `4.25G` RAM tuning (`langfuse/clickhouse/*.xml`), and LiteLLM / Langflow / Open WebUI / n8n tracing setup.

## Understanding

- [Key Concepts](./08-key-concepts.md) — Dual Postgres + SQLite, immutable secrets, shared Redis, internal DNS, `NODES_EXCLUDE=[]`, doc-vs-code conflicts, and `Follow one real request`.
- [Potentially AI-Assisted Code](./07-potentially-ai-assisted-code.md) — Evidence-based review candidates.
- [Open Questions & What Was Not Explored](./09-open-questions.md) — Confirmed unknowns, questions for the developer, and explicit map edges.
