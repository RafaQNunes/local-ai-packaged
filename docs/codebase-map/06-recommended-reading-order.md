# Recommended Reading Order

1. **`AGENTS.md`** — Learn the authoritative port map, dual-database split, and "do not break" secret/upgrade rules.
2. **`docker-compose.yml`** — Understand the full service graph, named volumes, healthchecks, and Ollama GPU/CPU/AMD profiles.
3. **`docker-compose.override.private.yml` & `docker-compose.override.public.yml`** — Compare how ports are bound locally vs reset for Caddy public routing.
4. **`start_services.py`** — Trace how `--check`, default start, `--upgrade`, and `--update-supabase` work before running any Docker commands.
5. **`Caddyfile`** — See how TLS, reverse proxying, commented authless services (`ollama`, `searxng`), and `/config.json` work.
6. **`dashboard/index.html` & `dashboard/app.js`** — Understand the landing portal and its offline/online auto-detection.
7. **`searxng/settings-base.yml`** — Verify Redis coupling and `ultrasecretkey` replacement.
8. **`docs/APPLICATION_MAP.md`** — Read for detailed runbooks, backup procedures, and operational notes.
9. *(Optional)* **`archive/n8n_pipe.py`** *(git-ignored, local only)* — Reference if you want to bridge Open WebUI chats to n8n webhooks over `http://n8n:5678`.
