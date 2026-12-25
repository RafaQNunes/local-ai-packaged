# Recommended Reading Order

Follow this sequence to build a complete mental model without random browsing:

1. **[AGENTS.md](../../AGENTS.md)** — Operational guardrails, ports table, and CLI commands.
   - *Why*: Fast orientation on dual Postgres, immutable secrets, and container DNS rules.
   - *Teaches*: What not to break before touching anything.
2. **[README.md](../../README.md)** — User-facing setup, modes (`private` / `public`), GPU profiles, and troubleshooting.
   - *Why*: Establishes intended workflows (note the doc-vs-code drift recorded in [08-key-concepts.md](./08-key-concepts.md)).
   - *Teaches*: How operators install, upgrade, and troubleshoot the stack.
3. **[.env.example](../../.env.example)** — All environment variables and defaults.
   - *Why*: Every service and Caddy route is parameterized here.
   - *Teaches*: Separation between n8n, Supabase, Storage S3 stub, Neo4j, Langfuse, Caddy, Ollama, and Langflow config.
4. **[start_services.py](../../start_services.py)** — Full bootstrapper lifecycle.
   - *Why*: Shows exact validation rules, file side effects, and subprocess Compose commands.
   - *Teaches*: Why running bare `docker compose up` skips required setup steps.
5. **[docker-compose.yml](../../docker-compose.yml)** — Service definitions, profiles, limits, healthchecks, and anchors.
   - *Why*: Ground truth for images, mounted paths, resource caps, and `include:` coupling to Supabase.
   - *Teaches*: The dual-Postgres split, `ollama-pull-llama-*`, `NODES_EXCLUDE=[]`, and Langflow SQLite storage.
6. **[docker-compose.override.private.yml](../../docker-compose.override.private.yml)** — Host port mappings in private mode.
   - *Why*: Shows which ports hit `127.0.0.1` locally (and notices `8001`–`8008` are absent).
   - *Teaches*: How private access differs from Caddy routing.
7. **[docker-compose.override.public.yml](../../docker-compose.override.public.yml)** & **[docker-compose.override.public.supabase.yml](../../docker-compose.override.public.supabase.yml)** — Public port resets.
   - *Why*: Confirms what `--environment public` actually removes (`analytics`, `kong`, `supavisor`).
   - *Teaches*: The duplicated override pattern and `!reset null`.
8. **[Caddyfile](../../Caddyfile)** — Reverse proxy routes and `/config.json`.
   - *Why*: Explains TLS, active vs. commented-out routes (`ollama`, `searxng`), and `caddy-addon/*.conf`.
   - *Teaches*: How public hostnames flow from `.env` to browser.
9. **[dashboard/index.html](../../dashboard/index.html)** & **[dashboard/app.js](../../dashboard/app.js)** — Landing page and probes.
   - *Why*: Shows the exact `/config.json` contract, Local/Online switching, and `no-cors` probe semantics.
   - *Teaches*: Why green `"Reachable"` chips do not guarantee healthy backends.
10. **[searxng/settings-base.yml](../../searxng/settings-base.yml)** — Shared Redis and secret placeholder.
    - *Why*: Smallest config file with one of the easiest footguns (enabling Redis auth breaks SearXNG unless updated here too).
    - *Teaches*: Cross-service secret/cache coupling.
