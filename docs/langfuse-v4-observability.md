# Langfuse v4 Observability & Low-RAM Guide

This guide covers running **Langfuse v4** (`langfuse/langfuse:4` + `langfuse/langfuse-worker:4` + `clickhouse/clickhouse-server:26.8-alpine`) on MyHub (`localai`) with a constrained **`4.25G` total RAM ceiling**, clean-start cutover steps, and opt-in tracing integrations for **LiteLLM**, **Langflow**, **Open WebUI**, and **n8n**.

---

## 1. Low-RAM Architecture (`4.25G` Ceiling)

By default, Langfuse and ClickHouse expect production-scale memory. In MyHub, the optional `langfuse` group is tuned for local single-host labs:

| Service | Image | CPU Limit | Memory Limit | Tuning Applied |
| :--- | :--- | :--- | :--- | :--- |
| `langfuse-web` | `langfuse/langfuse:4` | `1.0` | `1G` | Stateless Next.js UI & OTLP ingestion API |
| `langfuse-worker` | `langfuse/langfuse-worker:4` | `1.0` | `1G` | `LANGFUSE_OBSERVATION_FIELD_OVERFLOW_ENABLED=true` (offloads payloads `> 2 MiB` to MinIO) |
| `clickhouse` | `clickhouse/clickhouse-server:26.8-alpine` | `1.0` | `1536M` | `config.d/low-memory.xml`, `config.d/disable-logs.xml`, `users.d/low-memory-profile.xml`, BusyBox `wget` healthcheck |
| `postgres` | `postgres:17` | `0.50` | `512M` | Dedicated transactional DB for Langfuse |
| `minio` | `pgsty/minio:latest` | `0.50` | `256M` | Stores raw events, media uploads, and >2 MiB overflow fields |

ClickHouse XML overrides live in:

- [`langfuse/clickhouse/config.d/low-memory.xml`](../langfuse/clickhouse/config.d/low-memory.xml) — caps `max_server_memory_usage_to_ram_ratio` (`0.75`), mark/uncompressed caches, and background pools.
- [`langfuse/clickhouse/config.d/disable-logs.xml`](../langfuse/clickhouse/config.d/disable-logs.xml) — disables internal ClickHouse system log tables (`query_log`, `trace_log`, `metric_log`, etc.).
- [`langfuse/clickhouse/users.d/low-memory-profile.xml`](../langfuse/clickhouse/users.d/low-memory-profile.xml) — sets `max_threads=2` and spills `GROUP BY` / `SORT` operations over `256 MiB` to disk.

### On-Demand Lifecycle (`0` Extra RAM When Idle)

Because `langfuse` is an optional group in [`manage_services.py`](../manage_services.py), you can keep it stopped during daily work and start it only when inspecting traces, prompts, or evals:

```powershell
python manage_services.py stop langfuse
python manage_services.py start langfuse
python manage_services.py status
```

---

## 2. Clean Start Cutover (`v3` -> `v4`)

If you are resetting existing Langfuse v3 lab data for a clean start on v4 (preserving Supabase, n8n, Ollama, Open WebUI, Langflow, Qdrant, Neo4j, and Valkey):

1. **Stop and remove only the Langfuse containers and `localai_langfuse_*` volumes:**

   ```powershell
   python manage_services.py stop langfuse
   docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml rm -f langfuse-web langfuse-worker clickhouse minio postgres
   docker volume rm localai_langfuse_postgres_data localai_langfuse_clickhouse_data localai_langfuse_clickhouse_logs localai_langfuse_minio_data
   ```

2. **Pull Langfuse v4 + ClickHouse `26.8-alpine` and start the group:**

   ```powershell
   docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml pull langfuse-web langfuse-worker clickhouse minio postgres
   docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml up -d postgres clickhouse minio langfuse-web langfuse-worker
   ```

3. **Verify health, ClickHouse version, and memory usage:**

   ```powershell
   docker ps --filter "name=langfuse" --format "table {{.Names}}\t{{.Image}}\t{{.Status}}"
   docker exec langfuse-clickhouse clickhouse-client --query "SELECT version()"
   docker stats --no-stream langfuse-web langfuse-worker langfuse-clickhouse langfuse-minio langfuse-postgres
   ```

4. **Create your initial organization, project, and API keys** at <http://localhost:3000>.

---

## 3. Integrating MyHub Services with Langfuse v4

> [!TIP]
> **Avoid duplicate traces:** When **Langflow** calls models through **LiteLLM**, enabling tracing on both services against the **same** Langfuse project records both the outer Langflow trace and a separate LiteLLM trace per model call. Use separate Langfuse projects (separate `LITELLM_LANGFUSE_*` and `LANGFLOW_LANGFUSE_*` keys in `.env`) or enable only one tracer at a time.

### A. LiteLLM Gateway (`langfuse_otel`)

`docker-compose.yml` pre-configures `litellm` with:

- `LANGFUSE_OTEL_HOST=http://langfuse-web:3000`
- `LITELLM_OTEL_V2=true`
- `LITELLM_OTEL_LANGFUSE_SPAN_SCOPE=llm_only` (prevents internal proxy/Redis/DB spans from flooding Langfuse)
- `LANGFUSE_PUBLIC_KEY=${LITELLM_LANGFUSE_PUBLIC_KEY:-}`
- `LANGFUSE_SECRET_KEY=${LITELLM_LANGFUSE_SECRET_KEY:-}`

To enable tracing:

1. Create a project in <http://localhost:3000> and copy `pk-lf-...` / `sk-lf-...` into `LITELLM_LANGFUSE_PUBLIC_KEY` and `LITELLM_LANGFUSE_SECRET_KEY` in `.env`.
2. Uncomment `callbacks: ["langfuse_otel"]` under `litellm_settings` in [`litellm/config.yaml`](../litellm/config.yaml) (or enable it via the LiteLLM Admin UI under **Logging & Alerts**).
3. Recreate `litellm`:

   ```powershell
   docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml up -d litellm
   ```

> [!NOTE]
> If you stop the `langfuse` group via `manage_services.py stop langfuse` while `langfuse_otel` is enabled, LiteLLM logs background OTLP export connection warnings without blocking LLM responses.

### B. Langflow (Native Tracer)

`docker-compose.yml` injects `LANGFUSE_BASE_URL=http://langfuse-web:3000` and optional keys (`LANGFLOW_LANGFUSE_PUBLIC_KEY`, `LANGFLOW_LANGFUSE_SECRET_KEY`) into `langflow`.

1. Set `LANGFLOW_LANGFUSE_PUBLIC_KEY` and `LANGFLOW_LANGFUSE_SECRET_KEY` in `.env`.
2. Recreate `langflow`:

   ```powershell
   docker compose -p localai -f docker-compose.yml -f docker-compose.override.private.yml up -d langflow
   ```

Langflow automatically emits full flow execution trees (retriever steps, tool calls, and generations) to `http://langfuse-web:3000`.

### C. Open WebUI

You have two options:

1. **Zero-config via LiteLLM (recommended):** When `OPEN_WEBUI_LITELLM_KEY` is configured and `langfuse_otel` is active in LiteLLM, every Open WebUI chat request routed through `http://litellm:4000/v1` is automatically traced in Langfuse.
2. **Open WebUI Filter Function (sessions, user IDs, tags):** In Open WebUI (**Workspace -> Functions** or **Admin Panel -> Functions**), install a Langfuse v4-compatible filter function, point `LANGFUSE_HOST` (or `LANGFUSE_BASE_URL`) to `http://langfuse-web:3000`, set your project keys, and enable **Usage** on your Open WebUI model/connection settings so streaming token counts are captured.

### D. n8n

1. **Model-level tracing via LiteLLM:** Configure your OpenAI-compatible credential in n8n to use Base URL `http://litellm:4000/v1` with a dedicated LiteLLM Virtual Key; calls are traced via `langfuse_otel`.
2. **Prompt Management in workflows:** Install the community node `@langfuse/n8n-nodes-langfuse` in n8n and point its base URL to `http://langfuse-web:3000`.
3. **Full workflow OTLP tracing:** Use an external shipper (such as `n8n-langfuse-shipper`) or custom OTLP HTTP export targeting:
   - Endpoint: `http://langfuse-web:3000/api/public/otel/v1/traces`
   - Auth: HTTP Basic Auth (`<pk-lf-...>:<sk-lf-...>`)
   - Required v4 header: `x-langfuse-ingestion-version: 4`
