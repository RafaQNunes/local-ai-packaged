#!/bin/sh
set -eu

if [ -z "${POSTGRES_PASSWORD:-}" ] || [ -z "${LITELLM_DB_PASSWORD:-}" ]; then
  echo "Error: POSTGRES_PASSWORD and LITELLM_DB_PASSWORD must be set." >&2
  exit 1
fi

export PGPASSWORD="${POSTGRES_PASSWORD}"

psql -v ON_ERROR_STOP=1 \
  --host="${POSTGRES_HOST:-db}" \
  --port="${POSTGRES_PORT:-5432}" \
  --username="${POSTGRES_USER:-postgres}" \
  --dbname="${POSTGRES_DB:-postgres}" \
  -v litellm_pass="${LITELLM_DB_PASSWORD}" <<'SQL'
SELECT CASE
  WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'litellm_app') THEN
    format(
      'ALTER ROLE litellm_app WITH LOGIN PASSWORD %L NOCREATEDB NOCREATEROLE NOINHERIT',
      :'litellm_pass'
    )
  ELSE
    format(
      'CREATE ROLE litellm_app WITH LOGIN PASSWORD %L NOCREATEDB NOCREATEROLE NOINHERIT',
      :'litellm_pass'
    )
END
\gexec

SELECT format('GRANT litellm_app TO %I WITH SET TRUE, INHERIT FALSE', current_user)
\gexec

CREATE SCHEMA IF NOT EXISTS litellm AUTHORIZATION litellm_app;
ALTER SCHEMA litellm OWNER TO litellm_app;
ALTER ROLE litellm_app SET search_path TO litellm;

SELECT format('GRANT CONNECT ON DATABASE %I TO litellm_app', current_database())
\gexec
GRANT ALL ON SCHEMA litellm TO litellm_app;

REVOKE ALL ON SCHEMA litellm FROM PUBLIC;
DO $$
DECLARE
  r text;
  s text;
BEGIN
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('REVOKE ALL ON SCHEMA litellm FROM %I', r);
    END IF;
  END LOOP;

  FOREACH s IN ARRAY ARRAY['public', 'auth', 'storage', 'realtime', '_realtime', 'vault'] LOOP
    IF EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = s) THEN
      EXECUTE format('REVOKE ALL ON SCHEMA %I FROM litellm_app', s);
      EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM litellm_app', s);
      EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM litellm_app', s);
    END IF;
  END LOOP;
END
$$;
SQL

echo "LiteLLM database role (litellm_app) and schema (litellm) initialized successfully."
