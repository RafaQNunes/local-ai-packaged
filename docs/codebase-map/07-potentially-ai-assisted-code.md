# Potentially AI-Assisted Code

Evidence-based candidates deserving careful human review when modifying behavior.

| Location | Observable signals | Why review matters |
| :--- | :--- | :--- |
| `manage_services.py` (`994` lines) | Very uniform docstring style, stdlib-only HTTP client + server + CLI + atomic JSON + retry loop in one large module. | Security-critical boundary (`docker-socket-proxy` whitelist and `localai` Compose project label enforcement). Covered by `tests/test_manage_services.py`, though `bifrost` exclusion is not yet asserted in `test_redis_and_core_services_are_excluded`. |
| `dashboard/app.js` (`1021` lines) | Single IIFE combining static catalog, SVG paths, DOM builders, clipboard fallback, `no-cors` prober, and control-plane UI without automated tests. | Service catalog, URLs, and internal DNS list must be kept manually synchronized with `docker-compose.yml` and `Caddyfile`. |
| `start_services.py:369-447` (`check_and_fix_docker_compose_for_searxng`) | Regex-based in-place mutation of `docker-compose.yml` to toggle `cap_drop: - ALL` on the `searxng` service block. | Brittle if `docker-compose.yml` indentation or comments around `searxng` change. |
| `tests/test_manage_services.py` (`324` lines) | Comprehensive fake-backend tests, but `test_redis_and_core_services_are_excluded` (`97-101`) checks `("redis", "caddy", "db")` and omits `"bifrost"`. | Bifrost (`bifrost/config.json`) and ClickHouse XML (`langfuse/clickhouse/*.xml`) configs currently have no automated tests. |
