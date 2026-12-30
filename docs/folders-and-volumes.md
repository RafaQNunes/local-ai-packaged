# Pastas e Volumes do MyHub (`localai`)

Levantamento somente leitura realizado em `2026-12-30` com `docker inspect` (mounts reais dos containers), `docker system df -v` (tamanhos), `docker exec ... ls/du` e `psql` (somente consultas).

> **Manutenção / revisão do repositório**: Sempre que adicionar/remover bind mounts, named volumes, serviços com persistência ou schemas principais, atualize este documento junto com `docs/codebase-map/` (`codebase-map update`).

Existem dois tipos de armazenamento:

- **Bind mount (pasta no host)**: uma pasta do repositório (`./...`) aparece dentro do container. Você vê e edita pelo explorador de arquivos do host.
- **Named volume (volume Docker)**: fica no disco virtual do Docker Engine (no Windows, dentro de `docker-data/DockerDesktopWSL/disk`). Você não vê pelo Explorer; inspeciona via `docker exec` ou `docker run -v`.

> **Nota**: "Compartilhado" significa **montado em mais de um container**. Quase tudo na stack é exclusivo de um container; existem apenas 4 compartilhamentos reais entre containers ativos hoje (mais `./shared`, que atualmente está montada apenas no `n8n`).

---

## 1. Pastas do Host (Bind Mounts)

### Dados de usuário, bancos e integrações

| Pasta no host | Container → caminho interno | Modo | Compartilhada? | Conteúdo observado | Função |
| :--- | :--- | :--- | :--- | :--- | :--- |
| [`shared/`](../shared) | `n8n` → `/data/shared` | `rw` | Não (só `n8n`) | **Vazia** (0 arquivos) | Pensada para troca de arquivos (nós `LocalFileTrigger` / `Read/Write File` do n8n). Ignorada pelo Git. |
| [`n8n/backup/`](../n8n/backup) | `n8n` → `/backup` | `rw` | Não | **Vazia** | Destino de export/import de workflows (`n8n export:workflow --output=/backup`). Arquivos `*.json` ignorados pelo Git. |
| `neo4j/data/` | `localai-neo4j-1` → `/data` | `rw` | Não | `databases/`, `transactions/`, `dbms/`, `server_id` (~520 MB somando logs) | Banco de grafos do Neo4j. Não editar com o container ligado. |
| `neo4j/logs/` | `localai-neo4j-1` → `/logs` | `rw` | Não | `debug.log`, `neo4j.log`, `query.log`, `http.log`, `security.log` | Logs do Neo4j. Boa parte dos ~520 MB da pasta `neo4j/`. |
| `neo4j/config/` / `neo4j/plugins/` | `localai-neo4j-1` → `/config`, `/plugins` | `rw` | Não | Vazias | Ponto para `neo4j.conf` customizado e plugins (APOC, GDS). |
| `supabase/docker/volumes/db/data/` | `supabase-db` → `/var/lib/postgresql/data` | `rw` | Não | PGDATA do Postgres 17 (~96 MB) | **Banco principal** (Supabase + n8n). Nunca editar à mão. |
| `supabase/docker/volumes/storage/` | `supabase-storage`, `supabase-imgproxy` → `/var/lib/storage` | `rw` | **Sim** | Só `stub/` (vazio) + `.gitkeep` | Binários do Supabase Storage (buckets). `stub` = `GLOBAL_S3_BUCKET`. O `imgproxy` lê os mesmos arquivos para gerar thumbnails. |
| `supabase/docker/volumes/functions/` | `supabase-edge-functions` → `/home/deno/functions` (`rw`); `supabase-studio` → `/app/edge-functions` (`ro`) | `rw`/`ro` | **Sim** | `main/` (roteador), `hello/` (exemplo), `deno.jsonc` | Código das Edge Functions (Deno). O Studio só lê para exibir. |
| `supabase/docker/volumes/snippets/` | `supabase-studio` → `/app/snippets` | `rw` | Não | Vazia | Snippets SQL salvos no SQL Editor do Studio. |

### Configuração e código montados nos containers

| Pasta / arquivo | Container → caminho interno | Modo | Função |
| :--- | :--- | :--- | :--- |
| [`dashboard/`](../dashboard) | `caddy` → `/srv/dashboard` | `ro` | Site estático do Dashboard (`index.html`, `app.js`, `styles.css`). |
| [`dashboard/state/`](../dashboard/state) | `stack-control` → `/state` (`rw`); `caddy` lê via `/srv/dashboard/state` | `rw`/`ro` | **Compartilhada.** `services-state.json`: estado desejado/real dos grupos opcionais. |
| [`manage_services.py`](../manage_services.py) | `stack-control` → `/app/manage_services.py` | `ro` | Código da CLI e da API privada de controle + métricas. |
| [`Caddyfile`](../Caddyfile), [`caddy-addon/`](../caddy-addon) | `caddy` → `/etc/caddy/...` | `ro` | Rotas do proxy; `private-control.caddy` substitui `dashboard-api/control.conf` apenas no modo `private`. |
| [`bifrost/`](../bifrost) | `bifrost` → `/app/bifrost` (`ro`) e `config.json` → `/app/data/config.json` (`ro`) | `ro` | `config.json` = provedores e plugin OTel; `datasheet.json` / `model-parameters.json` = catálogos locais (ignorados pelo Git). |
| [`searxng/`](../searxng) | `searxng` → `/etc/searxng` | `rw` | `settings-base.yml` (modelo versionado) → `settings.yml` (gerado com secret, ignorado pelo Git). |
| [`langfuse/clickhouse/`](../langfuse/clickhouse) | `langfuse-clickhouse` → `/etc/clickhouse-server/...` | `ro` | 3 XMLs de tuning de memória e desativação de system logs. |
| `supabase/docker/volumes/db/*.sql` | `supabase-db` → `/docker-entrypoint-initdb.d/...` | `rw` (`:Z`) | Scripts de **primeira inicialização** (roles, jwt, webhooks, realtime, `_supabase`, pooler). Só rodam com PGDATA vazio. |
| `supabase/docker/volumes/pooler/pooler.exs` | `supabase-pooler` | `ro` | Cria o tenant do Supavisor. |
| `supabase/docker/volumes/realtime/docker-entrypoint.sh` | `realtime-dev.supabase-realtime` | `ro` | Entrypoint customizado do Realtime. |
| `supabase/docker/volumes/api/envoy/*` | `supabase-envoy` | `ro` | Config do gateway Envoy (aliases `kong`/`envoy`). `kong.yml` existe mas não é usado (Envoy é o padrão). |
| `supabase/docker/volumes/logs/vector.yml`, `db/init/data.sql`, `proxy/*` | nenhum | — | **Não montados** no compose atual (pertencem a overrides opcionais do Supabase). |

---

## 2. Volumes Docker (Named Volumes)

Todos com prefixo `localai_`. Tamanhos reais observados via `docker system df -v` em `2026-12-30`.

| Volume | Container → caminho interno | Tamanho | Compartilhado? | O que tem dentro | Função |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `ollama_storage` | `ollama`, `ollama-pull-llama` → `/root/.ollama` | **83,8 GB** | **Sim** (servidor + init) | `models/` com 6 modelos: `bge-m3` 1,2 GB, `gemma4:e2b` 4,6 GB, `gemma-4-12b Q8` 12 GB, `muse-glimmer-1.5:30b` 19 GB, `Qwen4-35B-A3B Q4` 36 GB, `gemma-4-E4B Q8` 9 GB; `id_ed25519` | Pesos dos modelos. O init container só baixa os 2 padrões (`DEFAULT_CHAT_MODEL`, `DEFAULT_EMBEDDING_MODEL`). |
| `open-webui` | `open-webui` → `/app/backend/data` | 1,12 GB | Não | `cache/` **1,1 GB** (modelos de embedding/whisper/tokenizers), `webui.db` 3,8 MB (usuários, chats, config), `vector_db/` 2,5 MB (Chroma interno), `uploads/` 728 KB, `workspace/` | Estado completo do Open WebUI. |
| `langfuse_clickhouse_logs` | `langfuse-clickhouse` → `/var/log/clickhouse-server` | 133 MB | Não | Logs de texto do ClickHouse | Pode ser podado; não afeta traces. |
| `langfuse_postgres_data` | `langfuse-postgres` → `/var/lib/postgresql/data` | 68 MB | Não | PGDATA do Postgres 17 do Langfuse | Projetos, usuários, prompts, API keys do Langfuse. |
| `bifrost_data` | `bifrost` → `/app/data` | 61 MB | Não | `config.db` 39 MB (+WAL), `logs.db` 6 MB (+WAL), `logs/` | Config do gateway (chaves de provedores, virtual keys) e log de requisições. |
| `langflow` | `langflow` → `/app/langflow` | 13 MB | Não | `langflow.db` (SQLite) + cache | Flows, componentes e variáveis do Langflow. |
| `langfuse_minio_data` | `langfuse-minio` → `/data` | 1,7 MB | Não | Bucket `langfuse/` (`events/`, `media/`, `exports/`) | Payloads de eventos e mídia do Langfuse (overflow `> 2 MiB`). |
| `langfuse_clickhouse_data` | `langfuse-clickhouse` → `/var/lib/clickhouse` | 1,1 MB | Não | Tabelas de traces/observações | Quase vazio enquanto Langfuse não recebe volume alto. |
| `deno-cache` | `supabase-edge-functions` → `/root/.cache/deno` | 527 KB | Não | Cache de módulos Deno | Descartável. |
| `valkey-data` | `redis` → `/data` | 312 KB | Não (volume), mas **o serviço** é compartilhado por Langfuse e SearXNG | `dump.rdb` (snapshot a cada 30 s) | Filas do Langfuse e cache do SearXNG (DB `/0`). |
| `db-config` | `supabase-db` → `/etc/postgresql-custom` | 18 KB | Não | Chave do `pgsodium` | **Crítico.** Sem ela, segredos do Vault ficam ilegíveis. |
| `n8n_storage` | `n8n` → `/home/node/.n8n` | 2 KB | Não | `config` (cópia da encryption key), event logs, `nodes/` (community nodes), `storage/` | Workflows **não** ficam aqui; ficam no Postgres do Supabase (`db`). |
| `caddy-data` / `caddy-config` | `caddy` → `/data`, `/config` | ~2 KB | Não | Certificados TLS (vazio no modo `private`) e autosave | Relevante apenas no modo `public`. |
| `qdrant_storage` | `qdrant` → `/qdrant/storage` | 354 B | Não | Vazio (nenhuma coleção) | Banco vetorial ainda sem uso. |
| 17 volumes anônimos (hash) | 1 em uso pelo `searxng` → `/var/cache/searxng`; 16 sem uso | 0 B | — | Vazios | Sobras de recriações. |

---

## 3. Bancos dentro do Supabase Postgres (`supabase-db`)

| Database | Tamanho | Uso |
| :--- | ---: | :--- |
| `postgres` | 40 MB | Principal: tabelas de aplicação, n8n, Auth, Storage, Realtime |
| `_supabase` | 7,8 MB | Interno: metadados do Supavisor (pooler) |

Schemas de `postgres` por número de tabelas:

| Schema | Tabelas | Dono / função |
| :--- | ---: | :--- |
| `public` | 212 | **n8n** (workflows, execuções, credenciais) + tabelas criadas via Studio/PostgREST (`PGRST_DB_SCHEMAS=public,graphql_public`). |
| `litellm` | 131 | **Sobra do LiteLLM**, substituído pelo Bifrost. Não é mais usado pela stack atual. |
| `auth` | 27 | GoTrue (usuários, sessões, MFA). |
| `storage` | 12 | Metadados de buckets e objetos (binários ficam em `supabase/docker/volumes/storage`). |
| `realtime` / `_realtime` | 9 / 4 | Canais e tenants do Realtime. |
| `net`, `supabase_functions` | 2 / 2 | Webhooks de banco (`pg_net`). |
| `vault` | 1 | Segredos criptografados (chave em `db-config`). |

---

## 4. Resumo do que é Compartilhado Hoje

```mermaid
flowchart LR
  shared["./shared"] --> n8n
  st["supabase/docker/volumes/storage"] --> storage[supabase-storage]
  st --> imgproxy[supabase-imgproxy]
  fn["supabase/docker/volumes/functions"] --> edge[supabase-edge-functions]
  fn -. ro .-> studio[supabase-studio]
  state["dashboard/state"] --> sc[stack-control]
  state -. ro .-> caddy
  ol[("ollama_storage")] --> ollama
  ol --> pull[ollama-pull-llama]
```

1. `supabase/docker/volumes/storage`: `supabase-storage` + `supabase-imgproxy`
2. `supabase/docker/volumes/functions`: `supabase-edge-functions` (`rw`) + `supabase-studio` (`ro`)
3. `dashboard/state`: `stack-control` (`rw`) + `caddy` (`ro`)
4. `ollama_storage`: `ollama` + `ollama-pull-llama`
5. `./shared`: **hoje apenas `n8n`**, portanto ainda não é compartilhada na prática.

---

## 5. Pontos de Atenção Observados

- **Schema `litellm` órfão** (131 tabelas) no banco principal do Supabase (`db`). Planejar remoção (`DROP SCHEMA litellm CASCADE`) apenas após backup explícito.
- **`public` com 212 tabelas** é maior do que o n8n costuma criar; vale auditar se há tabelas legadas.
- **`./shared` e `n8n/backup`** estão vazias: não há backup de workflows do n8n fora do Postgres.
- **`ollama_storage` ocupa ~83,8 GB**, sendo ~36 GB de um único modelo (`Qwen4-35B-A3B`).
- **16 volumes anônimos sem uso** (`0 B`) acumulados de recriações anteriores.
