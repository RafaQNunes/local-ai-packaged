# Operations Runbook & Workflows (`localai`)

> Architecture, services, ports, and data flows live in [`docs/codebase-map/INDEX.md`](codebase-map/INDEX.md).  
> This document covers **workflows**, **immutable secrets**, and the **upgrade/backup runbook**.

## Workflows & Integrations (Archived Locally)

> Starter RAG workflows, standalone webhook tool workflows, `n8n_pipe.py`, `assets/n8n-demo.gif`, and `.github/ISSUE_TEMPLATE/` were moved to the git-ignored `archive/` folder because they are not required by the core stack. The empty `./n8n/backup/` directory remains in place because `docker-compose.yml` mounts it to `/backup` inside the `n8n` container for pre-upgrade exports.

### Starter n8n RAG Workflows (`archive/n8n/backup/workflows/`)

| File | Trigger / Webhook | Store | Models | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `Local_RAG_AI_Agent_n8n_Workflow.json` | Google Drive + Chat + `invoke_n8n_agent` | Qdrant + `db` Chat Memory | `llama3.1:latest`, `nomic-embed-text:latest` | Needs Google Drive OAuth2 + `ollama pull llama3.1:latest`. |
| `V1_Local_RAG_AI_Agent.json` | Same as above | Qdrant + `db` Chat Memory | `llama3.1:latest`, `nomic-embed-text:latest` | Versioned copy of V1. |
| `V2_Local_Supabase_RAG_AI_Agent.json` | `LocalFileTrigger` (`/data/shared`) + Chat + `invoke_n8n_agent` | Supabase `documents` + `db` Chat Memory | `qwen2.5:7b-instruct-q4_K_M`, `nomic-embed-text:latest` | Requires `NODES_EXCLUDE=[]` on n8n v2+. |
| `V3_Local_Agentic_RAG_AI_Agent.json` | `LocalFileTrigger` (`/data/shared`) + Chat + `bf4dd093-bb02-472c-9454-7ab9af97bd1d` | Postgres `documents_pg`, `document_metadata`, `document_rows` | `qwen2.5:14b-8k`, `nomic-embed-text:latest` | Requires `NODES_EXCLUDE=[]` and `qwen2.5:14b-8k` (or change node model). |

### n8n Webhook Tool Workflows (`archive/n8n-tool-workflows/`)

| File | Endpoint (internal DNS) | Notes |
| :--- | :--- | :--- |
| `Get_Postgres_Tables.json` | `GET http://n8n:5678/webhook/d8db9fa3-04fe-43c8-9acf-e1912463477f` | Queries `db`; supports Bearer auth. |
| `Create_Google_Doc.json` | `POST http://n8n:5678/webhook/d8db9fa3-04fe-43c8-9acf-e1912463477f` | Shares UUID with `Get_Postgres_Tables.json` (`POST` vs `GET`). Needs Google Drive OAuth2. |
| `Post_Message_to_Slack.json` | `POST http://n8n:5678/webhook/f17f77e5-51dc-4589-8b51-4c8adc23c3c0` | Needs Slack OAuth2. |
| `Summarize_Slack_Conversation.json` | `GET http://n8n:5678/webhook/66a5755c-5030-4a6b-9b5e-2e09a21456d6` | Uses OpenAI `gpt-4o-mini` + Slack OAuth2. |

## Upgrade & Backup Runbook

### 1. Immutable Secrets (Do Not Rotate After First Boot)

| Variable(s) | Bound Store | Impact if Changed |
| :--- | :--- | :--- |
| `POSTGRES_PASSWORD` | `db` + `postgres` | Auth failure (Postgres ignores env after `initdb`). Never use `@`, `%`, `:`, `/`. |
| `N8N_ENCRYPTION_KEY` | `n8n_storage` | Breaks decryption of saved n8n credentials. |
| `ENCRYPTION_KEY` | `langfuse_postgres_data` / `clickhouse` | Must be 64 hex chars; breaks encrypted Langfuse keys. |
| `LANGFUSE_SALT`, `NEXTAUTH_SECRET` | `langfuse_postgres_data` | Invalidates sessions and salted hashes. |
| `JWT_SECRET`, `ANON_KEY`, `SERVICE_ROLE_KEY` | Supabase Auth / Kong | Must be signed together; breaks API auth. |
| `VAULT_ENC_KEY`, `SECRET_KEY_BASE` | Supabase `supavisor` / Vault | Breaks Vault decryption. |

### 2. Pre-Upgrade Backups

```bash
# Export n8n workflows & decrypted credentials
docker exec n8n n8n export:workflow --all --output=/backup/pre_upgrade_workflows.json
docker exec n8n n8n export:credentials --all --decrypted --output=/backup/pre_upgrade_credentials.json

# Dump both PostgreSQL databases (verify Supabase container name via `docker compose -p localai ps`)
docker exec supabase-db pg_dumpall -U postgres > supabase_db_backup.sql
docker compose -p localai exec -T postgres pg_dumpall -U postgres > langfuse_postgres_backup.sql
```

### 3. Upgrade

```bash
python start_services.py --profile <profile> --environment private --upgrade
# Include --update-supabase to also pull upstream supabase/docker updates:
python start_services.py --profile <profile> --environment private --upgrade --update-supabase
```

- After updating `supabase/`, diff `supabase/docker/.env.example` against root `.env` and merge any new required keys (e.g., `POOLER_DB_POOL_SIZE`, `GLOBAL_S3_BUCKET`, `REGION`, `STORAGE_TENANT_ID`, `S3_PROTOCOL_ACCESS_KEY_*`).
- Unpinned `:latest` / `:main` images (`n8n`, `open-webui`, `langflow`, `neo4j`, `qdrant`, `minio`, `clickhouse`, `searxng`) can introduce breaking changes on pull.
