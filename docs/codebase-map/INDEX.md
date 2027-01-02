# Codebase Map — MyHub (`localai`)

Evidence-based, token-economical map of **MyHub (`localai`)**: a Docker Compose self-hosted AI stack with Python CLI orchestrators, a private authenticated control API, and a pure static dashboard organized into a 3-bucket layout (`config/`, `data/`, `dashboard/`).

- **Last updated**: `2027-01-02`
- **Based on commit**: `28772a0` (+ ComfyUI multi-profile integration, `config/comfyui/`, dual-layer model storage, Open WebUI image-gen wiring, `manage_services.py` 8th optional group & `/system_stats` VRAM metrics, Dashboard 5th metric card & service card)
- **Archetypes**: Infrastructure as Code (Docker Compose) · CLI tools (`start_services.py`, `manage_services.py`) · Private HTTP API (`stack-control`) · Static Frontend (`dashboard/`)

## Start here

- [TL;DR](./01-tldr.md) — Overview, archetypes, stores, models, and top 5 facts.
- [System Architecture](./02-system-architecture.md) — Five-tier Mermaid map, private vs. public modes, resource limits, healthchecks.
- [The Spine](./05-the-spine.md) — Core files that govern the stack.
- [Folders & Volumes Inventory](../folders-and-volumes.md) — 3-bucket tree, host bind mounts, Docker named volumes, Supabase schemas & future container storage guide.
- [Setup, Updates & Replication Tutorial](../setup-tutorial.md) — Step-by-step setup, safe upgrades, and clean rebuild playbooks.
- [Recommended Reading Order](./06-recommended-reading-order.md) — Fast onboarding sequence.

## Architecture

- [System Architecture](./02-system-architecture.md)
- [Dependency Graph](./03-dependency-graph.md) — Directory-grouped `config/`, `data/`, `dashboard/`, scripts, and unwired `archive/` links.

## Data Flows

- [Flow 1 — Stack Bootstrap](./04-data-flows/stack-bootstrap.md) — `start_services.py` preflight, `STACK_CONTROL_TOKEN`, `resolve_data_dir()` / `ensure_data_directories()`, Supabase sparse-clone & scoped LF `.env`, `config/` → `data/runtime/` generation, single-pass Compose start.
- [Flow 2 — Bifrost AI Gateway & OTel](./04-data-flows/bifrost-gateway.md) — `config/bifrost/config.base.json` → `data/runtime/bifrost/config.json`, SQLite stores, Ollama routing, optional Langfuse v4 OTel.
- [Flow 3 — Optional Services Control](./04-data-flows/optional-services-control.md) — `manage_services.py` CLI (`DATA_DIR`-aware default state path), 8 optional groups (incl. profile-scoped `comfyui`, stopped by default), authenticated `stack-control` API, atomic `data/state/services-state.json`.
- [Flow 4 — Dashboard Loading & Probes](./04-data-flows/dashboard-loading.md) — Pure static `dashboard/`, `/config.json` served from `data/runtime/dashboard/`, live polling with backoff, `X-MyHub-Control` header & light/dark theme.
- [Flow 5 — Caddy Ingress & Routing](./04-data-flows/caddy-ingress-and-routing.md) — `config/caddy/Caddyfile`, `(security_headers)` snippet, private token-injecting addon, `/srv/runtime/dashboard` config route (no `/state/*` mount or route).

## Understanding

- [Key Concepts](./08-key-concepts.md) — 3-bucket layout, WSL2 storage rules, data stores, models, pinned image versions, immutable secrets, Langfuse v4 RAM ceiling, security boundaries, sample request.
- [Potentially AI-Assisted Code](./07-potentially-ai-assisted-code.md) — Review candidates.
- [Open Questions & Map Edges](./09-open-questions.md) — Unknowns, developer questions, and unexplored areas.
