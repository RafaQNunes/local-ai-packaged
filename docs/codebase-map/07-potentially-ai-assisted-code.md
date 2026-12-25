# Potentially AI-Assisted Code

This section notes files with characteristics that may indicate generated or AI-assisted code and deserve periodic human review. It does not claim authorship.

- **`dashboard/app.js` (708 lines)**: Very clean, verbose vanilla JS with defensive fallbacks (`file://`, `execCommand`, `AbortController`) and no automated tests. Worth reviewing when changing `SERVICE_GROUPS` or `Caddyfile` `/config.json` keys to keep them in sync.
- **`start_services.py` (585 lines)**: Contains regex-based in-place mutation of `docker-compose.yml` (`check_and_fix_docker_compose_for_searxng()`) and several defensive helpers. Worth reviewing carefully before modifying Compose indentation around the `searxng` service block.
- **`archive/n8n_pipe.py` (148 lines, git-ignored / optional)**: Relies on `__event_emitter__.__closure__` introspection (`extract_event_info()`) and has a minor typo in the initial status message (`"/Calling N8N Workflow..."`). Based on Cole Medin's upstream template with timeout/async improvements.
- **No automated test suite**: Neither `start_services.py`, `archive/n8n_pipe.py`, nor `dashboard/app.js` has unit/integration tests in the repository.
