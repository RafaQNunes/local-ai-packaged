# Key Concepts

- **Unified Compose Project (`localai`)**: Both root `docker-compose.yml` and the sparse-cloned `supabase/docker/docker-compose.yml` run under `-p localai` so they share a single Docker network and appear together in Docker Desktop.
- **Dual-Database Split**:
  - `db` (Supabase Postgres + `pgvector`) stores Supabase schemas, n8n internal state (`DB_POSTGRESDB_HOST=db`), chat memory, and RAG tables.
  - `postgres` (`postgres:17`) is dedicated strictly to **Langfuse v3**.
  - Both read `${POSTGRES_PASSWORD}` from `.env`, which must never contain `@`, `%`, `:`, or `/`.
- **Shared Redis (`valkey:8-alpine`)**: `redis:6379` serves both Langfuse and SearXNG (`searxng/settings-base.yml:10-11`).
- **Private vs Public Environments**:
  - `--environment private` adds `docker-compose.override.private.yml` to expose `127.0.0.1` ports directly.
  - `--environment public` adds `docker-compose.override.public.yml` (and `docker-compose.override.public.supabase.yml` for Supabase), resetting Supabase ports to `null` so only Caddy (`:80`, `:443`) is exposed.
- **Internal Docker DNS**: Services inside the stack communicate using container/service names (`http://ollama:11434`, `http://n8n:5678`, `http://qdrant:6333`, `db:5432`), never `localhost`.
- **Ollama Hardware Profiles**: Selected via `--profile` (`cpu`, `gpu-nvidia`, `gpu-amd`, `none`). Each profile pairs an Ollama server with an init container (`ollama-pull-llama-*`) that pulls `gemma4:e2b` and `bge-m3`.

## Follow one real request (optional archived Open WebUI -> n8n pipe)

```text
User sends message in Open WebUI (:8080)
→ Open WebUI invokes Pipe.pipe() (if archive/n8n_pipe.py was manually installed)
→ extract_event_info() reads chat_id from __event_emitter__.__closure__
→ asyncio.to_thread(requests.post, "http://n8n:5678/webhook/...", json={sessionId, chatInput})
→ n8n workflow processes request (optionally calling ollama:11434, qdrant:6333, searxng:8080, db:5432)
→ n8n returns HTTP 200 JSON {output: "..."}
→ Pipe.pipe() appends assistant message to body["messages"] and returns response
→ Open WebUI renders assistant reply
```
