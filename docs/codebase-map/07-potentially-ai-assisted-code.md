# Potentially AI-Assisted Code

Evidence-based candidates deserving careful human review when modifying behavior.

| Location | Observable signals | Why review matters |
| :--- | :--- | :--- |
| `manage_services.py` (~1920 lines) | Very uniform docstring style, stdlib-only HTTP client + server + CLI + cross-process file lock + atomic JSON + retry loop in one large module. | Security-critical boundary (`X-Control-Token`, `Host`/CSRF checks, `docker-socket-proxy` whitelist, `localai` project label enforcement). Covered by `tests/test_manage_services.py` (including auth/CSRF, corrupt-state backup, dry-run, fast-fail health waits, and `DATA_DIR` resolution). |
| `dashboard/app.js` (~1460 lines) | Single IIFE combining static catalog, SVG paths, DOM builders, clipboard fallback, `no-cors` prober, metrics polling/backoff, and control-plane UI without automated browser tests. | Service catalog, URLs, and internal DNS list must stay manually synchronized with `docker-compose.yml` and `config/caddy/Caddyfile`. |
| `start_services.py` (~2230 lines) | Large stdlib-only orchestrator covering `.env` parsing/generation, JWT signing, `DATA_DIR` resolution & scaffolding, Supabase sparse-clone, Bifrost/Dashboard/SearXNG runtime config generation, preflight checks, and Compose lifecycle. | Well-covered for core invariants by `tests/test_stack_config.py`; end-to-end `main()` orchestration and live Docker switches remain best verified manually. |
| `tests/test_manage_services.py` & `tests/test_stack_config.py` | Broad unit and invariant test coverage (`config/bifrost/config.base.json`, `config/langfuse/clickhouse/*.xml`, `config/searxng/settings-base.yml`, `config/caddy/`, `.gitignore`, `DATA_DIR` external path containment, all 11 core exclusions, `STACK_CONTROL_TOKEN`, BOM parsing, nested Compose vars, LF output). | Consider adding a drift test comparing `SERVICE_GROUPS` container names against Compose YAML and live `docker-socket-proxy` ACL verification tests. |
