#!/usr/bin/env python3
"""Backup, restore, and export utility for LiteLLM stored in Supabase Postgres.

This standalone CLI (stdlib-only) manages the dedicated ``litellm`` schema inside
the ``supabase-db`` container without leaking secrets on the command line or
committing dumps to git:

- ``backup``: runs ``pg_dump --schema=litellm`` into ``litellm/backups/``.
- ``restore``: restores a SQL dump into ``supabase-db`` (requires ``--confirm``).
- ``export-keys``: exports models, provider credentials, and virtual key metadata
  as JSON or YAML into ``litellm/exports/``. Provider secrets are masked by
  default and decrypted on demand via ``--include-secrets`` using LiteLLM's own
  ``decrypt_value_helper`` inside the running ``litellm`` container.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env"
DEFAULT_BACKUPS_DIR = REPO_ROOT / "litellm" / "backups"
DEFAULT_EXPORTS_DIR = REPO_ROOT / "litellm" / "exports"
DEFAULT_DB_CONTAINER = "supabase-db"
DEFAULT_LITELLM_CONTAINER = "litellm"
DEFAULT_SCHEMA_NAME = "litellm"
DEFAULT_COMMAND_TIMEOUT_SECONDS = 120.0
REDACTED_VALUE = "***REDACTED***"

SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "api_key",
    "secret",
    "token",
    "password",
    "credential",
    "private_key",
    "access_key",
    "authorization",
)

DECRYPT_HELPER_SNIPPET = r"""
import json
import sys

def _load_decrypt_fn():
    candidates = [
        ("litellm.proxy.common.encrypt_decrypt_utils", "decrypt_value_helper"),
        ("litellm.proxy.utils", "decrypt_value_helper"),
        ("litellm.proxy.common.utils", "decrypt_value_helper"),
    ]
    for module_name, attr_name in candidates:
        try:
            module = __import__(module_name, fromlist=[attr_name])
            fn = getattr(module, attr_name, None)
            if callable(fn):
                return fn
        except Exception:
            continue
    raise RuntimeError(
        "Could not locate LiteLLM decrypt_value_helper inside container."
    )

decrypt_fn = _load_decrypt_fn()

def _decrypt_node(value, key_name=""):
    if isinstance(value, dict):
        return {k: _decrypt_node(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_decrypt_node(item, key_name) for item in value]
    if isinstance(value, str) and value:
        try:
            return decrypt_fn(value=value, key=key_name)
        except TypeError:
            try:
                return decrypt_fn(value)
            except Exception:
                return value
        except Exception:
            return value
    return value

payload = json.loads(sys.stdin.read())
decrypted = _decrypt_node(payload)
sys.stdout.write(json.dumps(decrypted, ensure_ascii=False))
"""

EXPORT_SQL = """
SELECT json_build_object(
  'models', COALESCE((
    SELECT json_agg(json_build_object(
      'model_id', model_id,
      'model_name', model_name,
      'litellm_params', litellm_params,
      'model_info', model_info,
      'blocked', blocked,
      'created_at', created_at,
      'updated_at', updated_at
    ) ORDER BY model_name, model_id)
    FROM litellm."LiteLLM_ProxyModelTable"
  ), '[]'::json),
  'credentials', COALESCE((
    SELECT json_agg(json_build_object(
      'credential_id', credential_id,
      'credential_name', credential_name,
      'credential_values', credential_values,
      'credential_info', credential_info,
      'created_at', created_at,
      'updated_at', updated_at
    ) ORDER BY credential_name, credential_id)
    FROM litellm."LiteLLM_CredentialsTable"
  ), '[]'::json),
  'virtual_keys', COALESCE((
    SELECT json_agg(json_build_object(
      'key_id', key_id,
      'token_hash', token,
      'key_name', key_name,
      'key_alias', key_alias,
      'models', models,
      'max_budget', max_budget,
      'spend', spend,
      'expires', expires,
      'user_id', user_id,
      'team_id', team_id,
      'metadata', metadata
    ) ORDER BY key_alias NULLS LAST, key_id NULLS LAST)
    FROM litellm."LiteLLM_VerificationToken"
  ), '[]'::json)
)::text;
""".strip()


class LiteLLMToolError(RuntimeError):
    """Raised when a LiteLLM backup, restore, or export operation fails."""


def _utc_stamp() -> str:
    """Return a filesystem-safe UTC timestamp string."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _utc_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def parse_env_file(env_path: Path) -> dict[str, str]:
    """Parse ``KEY=VALUE`` pairs from a dotenv file using UTF-8 encoding.

    Args:
        env_path: Path to the ``.env`` file to parse.

    Returns:
        Dictionary of parsed environment keys and values with outer quotes stripped.
    """
    resolved = env_path.resolve()
    if not resolved.exists():
        raise LiteLLMToolError(f"Environment file not found: {resolved}")
    values: dict[str, str] = {}
    for raw_line in resolved.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and (
            (value[0] == '"' and value[-1] == '"') or (value[0] == "'" and value[-1] == "'")
        ):
            value = value[1:-1]
        values[key] = value
    return values


def resolve_output_path(raw_path: Path | None, default_dir: Path, filename: str) -> Path:
    """Resolve an output file path cleanly without mutating the filesystem.

    Args:
        raw_path: Optional user-provided output path.
        default_dir: Default directory used when ``raw_path`` is omitted.
        filename: Default filename used when ``raw_path`` is omitted.

    Returns:
        Absolute resolved ``Path`` for the target output file.
    """
    candidate = raw_path if raw_path is not None else default_dir / filename
    return candidate.expanduser().resolve()


def is_sensitive_key(key_name: str) -> bool:
    """Return whether a JSON field name likely stores a sensitive secret.

    Args:
        key_name: Dictionary key name to inspect.

    Returns:
        ``True`` if the key matches known secret naming patterns.
    """
    normalized = key_name.strip().lower()
    return any(token in normalized for token in SENSITIVE_KEY_TOKENS)


def mask_sensitive_values(value: Any, *, key_name: str = "") -> Any:
    """Recursively mask sensitive string fields inside nested JSON structures.

    Args:
        value: Arbitrary JSON-compatible value to sanitize.
        key_name: Enclosing dictionary key name used for sensitivity matching.

    Returns:
        Copy of ``value`` with sensitive scalar values replaced by ``***REDACTED***``.
    """
    if isinstance(value, dict):
        return {k: mask_sensitive_values(v, key_name=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_sensitive_values(item, key_name=key_name) for item in value]
    if isinstance(value, str) and value and is_sensitive_key(key_name):
        return REDACTED_VALUE
    return value


def _format_yaml_scalar(value: Any) -> str:
    """Format a scalar JSON value safely for YAML output."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "":
        return '""'
    needs_quotes = (
        text != text.strip()
        or "\n" in text
        or text.lower() in {"true", "false", "null", "yes", "no", "on", "off", "~"}
        or re.fullmatch(r"[-+]?[0-9]+(\.[0-9]+)?", text) is not None
        or any(ch in text for ch in ":#{}[]&*!|>'\"%@`,?")
    )
    if needs_quotes:
        return json.dumps(text, ensure_ascii=False)
    return text


def serialize_yaml(value: Any, *, indent: int = 0) -> str:
    """Serialize a JSON-compatible object to readable YAML using only stdlib.

    Args:
        value: JSON-compatible value to render.
        indent: Current indentation width in spaces.

    Returns:
        YAML representation ending with a single newline at top level.
    """
    prefix = " " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines: list[str] = []
        for key, item in value.items():
            key_str = _format_yaml_scalar(str(key))
            if (isinstance(item, dict) and item) or (isinstance(item, list) and item):
                lines.append(f"{prefix}{key_str}:")
                lines.append(serialize_yaml(item, indent=indent + 2))
            else:
                lines.append(f"{prefix}{key_str}: {_format_yaml_scalar(item)}")
        rendered = "\n".join(lines)
        return rendered + ("\n" if indent == 0 else "")

    if isinstance(value, list):
        if not value:
            return "[]"
        lines = []
        for item in value:
            if isinstance(item, dict) and item:
                nested = serialize_yaml(item, indent=indent + 2).splitlines()
                first = nested[0].lstrip()
                lines.append(f"{prefix}- {first}")
                lines.extend(nested[1:])
            elif isinstance(item, list) and item:
                lines.append(f"{prefix}-")
                lines.append(serialize_yaml(item, indent=indent + 2))
            else:
                lines.append(f"{prefix}- {_format_yaml_scalar(item)}")
        rendered = "\n".join(lines)
        return rendered + ("\n" if indent == 0 else "")

    rendered = f"{prefix}{_format_yaml_scalar(value)}"
    return rendered + ("\n" if indent == 0 else "")


def _run_docker(
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
    input_bytes: bytes | None = None,
    timeout_seconds: float = DEFAULT_COMMAND_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[bytes]:
    """Run a ``docker`` subprocess with explicit timeout and safe env forwarding."""
    cmd = ["docker", *args]
    run_env = os.environ.copy()
    if env_overrides:
        run_env.update(env_overrides)
    try:
        return subprocess.run(
            cmd,
            input=input_bytes,
            capture_output=True,
            check=False,
            env=run_env,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise LiteLLMToolError("Docker CLI ('docker') not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise LiteLLMToolError(f"Docker command timed out: {' '.join(cmd)}") from exc


def _resolve_postgres_credentials(env_path: Path) -> tuple[str, str, str]:
    """Return ``(pg_user, pg_db, pg_password)`` from ``.env`` or fail cleanly."""
    env = parse_env_file(env_path)
    pg_password = env.get("POSTGRES_PASSWORD", "")
    if not pg_password:
        raise LiteLLMToolError(f"POSTGRES_PASSWORD is missing or empty in {env_path.resolve()}.")
    pg_user = env.get("POSTGRES_USER", "postgres") or "postgres"
    pg_db = env.get("POSTGRES_DB", "postgres") or "postgres"
    return pg_user, pg_db, pg_password


def run_backup(
    *,
    env_path: Path,
    db_container: str,
    output_path: Path | None,
    dry_run: bool,
) -> dict[str, Any]:
    """Dump the ``litellm`` Postgres schema from ``supabase-db`` to a local SQL file.

    Args:
        env_path: Path to root ``.env`` containing Postgres settings.
        db_container: Docker container name for Supabase Postgres.
        output_path: Optional destination SQL file path.
        dry_run: When ``True``, only report the planned command and target path.

    Returns:
        Result dictionary describing the backup command and output path.
    """
    target_path = resolve_output_path(
        output_path, DEFAULT_BACKUPS_DIR, f"litellm-schema-{_utc_stamp()}.sql"
    )
    pg_user, pg_db, pg_password = _resolve_postgres_credentials(env_path)
    docker_args = [
        "exec",
        "-e",
        "PGPASSWORD",
        db_container,
        "pg_dump",
        "-U",
        pg_user,
        "-d",
        pg_db,
        f"--schema={DEFAULT_SCHEMA_NAME}",
        "--no-owner",
        "--no-privileges",
        "--clean",
        "--if-exists",
    ]
    if dry_run:
        return {
            "dry_run": True,
            "action": "backup",
            "container": db_container,
            "schema": DEFAULT_SCHEMA_NAME,
            "output_path": str(target_path),
            "command": ["docker", *docker_args],
        }

    result = _run_docker(docker_args, env_overrides={"PGPASSWORD": pg_password})
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise LiteLLMToolError(f"pg_dump failed: {detail or 'unknown error'}")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(result.stdout)
    return {
        "dry_run": False,
        "action": "backup",
        "container": db_container,
        "schema": DEFAULT_SCHEMA_NAME,
        "output_path": str(target_path),
        "bytes_written": len(result.stdout),
    }


def run_restore(
    *,
    env_path: Path,
    db_container: str,
    input_path: Path,
    confirm: bool,
    dry_run: bool,
) -> dict[str, Any]:
    """Restore a ``litellm`` schema SQL dump into ``supabase-db``.

    Args:
        env_path: Path to root ``.env`` containing Postgres settings.
        db_container: Docker container name for Supabase Postgres.
        input_path: Path to the SQL dump file to restore.
        confirm: Explicit safety flag required for destructive restores.
        dry_run: When ``True``, validate inputs and print planned action only.

    Returns:
        Result dictionary describing the restore operation.
    """
    resolved_input = input_path.expanduser().resolve()
    if not resolved_input.exists() or not resolved_input.is_file():
        raise LiteLLMToolError(f"Backup file not found: {resolved_input}")

    pg_user, pg_db, pg_password = _resolve_postgres_credentials(env_path)
    docker_args = [
        "exec",
        "-i",
        "-e",
        "PGPASSWORD",
        db_container,
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        pg_user,
        "-d",
        pg_db,
    ]
    if dry_run:
        return {
            "dry_run": True,
            "action": "restore",
            "container": db_container,
            "input_path": str(resolved_input),
            "command": ["docker", *docker_args],
        }

    if not confirm:
        raise LiteLLMToolError(
            "Restore modifies the live 'litellm' schema. Re-run with --confirm (or preview with --dry-run)."
        )

    sql_bytes = resolved_input.read_bytes()
    result = _run_docker(
        docker_args,
        env_overrides={"PGPASSWORD": pg_password},
        input_bytes=sql_bytes,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise LiteLLMToolError(f"psql restore failed: {detail or 'unknown error'}")

    return {
        "dry_run": False,
        "action": "restore",
        "container": db_container,
        "input_path": str(resolved_input),
        "bytes_read": len(sql_bytes),
    }


def _fetch_litellm_tables(
    *,
    env_path: Path,
    db_container: str,
) -> dict[str, Any]:
    """Query LiteLLM model, credential, and virtual-key tables as JSON from Postgres."""
    pg_user, pg_db, pg_password = _resolve_postgres_credentials(env_path)
    docker_args = [
        "exec",
        "-e",
        "PGPASSWORD",
        db_container,
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-t",
        "-A",
        "-U",
        pg_user,
        "-d",
        pg_db,
        "-c",
        EXPORT_SQL,
    ]
    result = _run_docker(docker_args, env_overrides={"PGPASSWORD": pg_password})
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise LiteLLMToolError(f"Failed to query LiteLLM tables: {detail or 'unknown error'}")

    raw_output = result.stdout.decode("utf-8", errors="replace").strip()
    try:
        parsed = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        raise LiteLLMToolError(
            "Postgres returned invalid JSON while exporting LiteLLM data."
        ) from exc
    if not isinstance(parsed, dict):
        raise LiteLLMToolError("Unexpected payload structure returned from Postgres.")
    return parsed


def _decrypt_provider_secrets(
    payload: dict[str, Any],
    *,
    litellm_container: str,
) -> dict[str, Any]:
    """Decrypt ``litellm_params`` and ``credential_values`` inside the LiteLLM container."""
    to_decrypt = {
        "models": [item.get("litellm_params") for item in payload.get("models", [])],
        "credentials": [item.get("credential_values") for item in payload.get("credentials", [])],
    }
    docker_args = ["exec", "-i", litellm_container, "python3", "-c", DECRYPT_HELPER_SNIPPET]
    result = _run_docker(
        docker_args,
        input_bytes=json.dumps(to_decrypt, ensure_ascii=False).encode("utf-8"),
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise LiteLLMToolError(
            f"Failed to decrypt secrets inside '{litellm_container}': {detail or 'unknown error'}"
        )

    try:
        decrypted = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LiteLLMToolError(
            f"Invalid JSON returned while decrypting secrets in '{litellm_container}'."
        ) from exc

    updated = {
        "models": [dict(item) for item in payload.get("models", [])],
        "credentials": [dict(item) for item in payload.get("credentials", [])],
        "virtual_keys": [dict(item) for item in payload.get("virtual_keys", [])],
    }
    for model_entry, dec_params in zip(
        updated["models"], decrypted.get("models", []), strict=False
    ):
        model_entry["litellm_params"] = dec_params
    for cred_entry, dec_values in zip(
        updated["credentials"], decrypted.get("credentials", []), strict=False
    ):
        cred_entry["credential_values"] = dec_values
    return updated


def build_export_document(
    raw_tables: dict[str, Any],
    *,
    include_secrets: bool,
    litellm_container: str = DEFAULT_LITELLM_CONTAINER,
) -> dict[str, Any]:
    """Build the final export payload with masked or decrypted provider secrets.

    Args:
        raw_tables: Raw JSON dictionary fetched from the ``litellm`` schema.
        include_secrets: When ``True``, decrypt provider credentials via LiteLLM container.
        litellm_container: Running LiteLLM container name used for decryption.

    Returns:
        Structured export document ready for JSON or YAML serialization.
    """
    processed = (
        _decrypt_provider_secrets(raw_tables, litellm_container=litellm_container)
        if include_secrets
        else {
            "models": mask_sensitive_values(raw_tables.get("models", [])),
            "credentials": mask_sensitive_values(raw_tables.get("credentials", [])),
            "virtual_keys": raw_tables.get("virtual_keys", []),
        }
    )

    return {
        "exported_at": _utc_iso(),
        "schema": DEFAULT_SCHEMA_NAME,
        "secrets_included": include_secrets,
        "virtual_keys_note": (
            "Virtual key tokens are stored as SHA-256 hashes and cannot be reversed. "
            "Use 'manage_litellm.py backup' to preserve active virtual keys."
        ),
        "models": processed.get("models", []),
        "credentials": processed.get("credentials", []),
        "virtual_keys": processed.get("virtual_keys", []),
    }


def run_export_keys(
    *,
    env_path: Path,
    db_container: str,
    litellm_container: str,
    output_path: Path | None,
    output_format: str,
    include_secrets: bool,
    dry_run: bool,
) -> dict[str, Any]:
    """Export LiteLLM models, provider credentials, and virtual key metadata.

    Args:
        env_path: Path to root ``.env`` containing Postgres settings.
        db_container: Docker container name for Supabase Postgres.
        litellm_container: Docker container name for LiteLLM proxy.
        output_path: Optional destination file path.
        output_format: Output format (``json`` or ``yaml``).
        include_secrets: Decrypt provider API keys when ``True``; mask otherwise.
        dry_run: Preview planned export without executing Docker or writing files.

    Returns:
        Result dictionary describing the export operation.
    """
    ext = "yaml" if output_format == "yaml" else "json"
    target_path = resolve_output_path(
        output_path, DEFAULT_EXPORTS_DIR, f"litellm-keys-{_utc_stamp()}.{ext}"
    )
    if dry_run:
        return {
            "dry_run": True,
            "action": "export-keys",
            "db_container": db_container,
            "litellm_container": litellm_container,
            "format": output_format,
            "include_secrets": include_secrets,
            "output_path": str(target_path),
        }

    raw_tables = _fetch_litellm_tables(env_path=env_path, db_container=db_container)
    document = build_export_document(
        raw_tables,
        include_secrets=include_secrets,
        litellm_container=litellm_container,
    )
    rendered = (
        serialize_yaml(document)
        if output_format == "yaml"
        else json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(rendered, encoding="utf-8")
    return {
        "dry_run": False,
        "action": "export-keys",
        "format": output_format,
        "include_secrets": include_secrets,
        "output_path": str(target_path),
        "model_count": len(document["models"]),
        "credential_count": len(document["credentials"]),
        "virtual_key_count": len(document["virtual_keys"]),
    }


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``manage_litellm.py``."""
    parser = argparse.ArgumentParser(
        description="Backup, restore, and export LiteLLM schema data from Postgres."
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=DEFAULT_ENV_FILE,
        help="Path to the repository .env file (default: ./.env).",
    )
    parser.add_argument(
        "--db-container",
        default=DEFAULT_DB_CONTAINER,
        help=f"Supabase Postgres container name (default: {DEFAULT_DB_CONTAINER}).",
    )
    parser.add_argument(
        "--litellm-container",
        default=DEFAULT_LITELLM_CONTAINER,
        help=f"LiteLLM proxy container name (default: {DEFAULT_LITELLM_CONTAINER}).",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    backup_parser = subparsers.add_parser(
        "backup",
        help="Dump the 'litellm' schema from supabase-db to a local SQL file.",
    )
    backup_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Destination SQL dump path (default: ./litellm/backups/litellm-schema-<UTC>.sql).",
    )
    backup_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the planned pg_dump command and output path without running.",
    )

    restore_parser = subparsers.add_parser(
        "restore",
        help="Restore a 'litellm' schema SQL dump into supabase-db.",
    )
    restore_parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to the SQL dump file to restore.",
    )
    restore_parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm overwriting the live 'litellm' schema.",
    )
    restore_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the input path and show the planned restore command without running.",
    )

    export_parser = subparsers.add_parser(
        "export-keys",
        help="Export models, provider credentials, and virtual key metadata (masked by default).",
    )
    export_parser.add_argument(
        "--include-secrets",
        action="store_true",
        help="Decrypt provider API keys using the active LITELLM_SALT_KEY inside the litellm container.",
    )
    export_parser.add_argument(
        "--format",
        choices=["json", "yaml"],
        default="json",
        dest="output_format",
        help="Export file format (default: json).",
    )
    export_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Destination export path (default: ./litellm/exports/litellm-keys-<UTC>.<ext>).",
    )
    export_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned export settings and output path without executing.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the ``manage_litellm.py`` CLI entry point.

    Args:
        argv: Optional list of CLI arguments for testing.

    Returns:
        Process exit code (``0`` on success, ``1`` on error).
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "backup":
            result = run_backup(
                env_path=args.env_file,
                db_container=args.db_container,
                output_path=args.output,
                dry_run=args.dry_run,
            )
            sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            if not result["dry_run"]:
                sys.stderr.write(
                    "Reminder: store LITELLM_SALT_KEY securely alongside this backup — "
                    "provider API keys in the dump cannot be decrypted without it.\n"
                )
            return 0

        if args.command == "restore":
            result = run_restore(
                env_path=args.env_file,
                db_container=args.db_container,
                input_path=args.input,
                confirm=args.confirm,
                dry_run=args.dry_run,
            )
            sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            return 0

        if args.command == "export-keys":
            result = run_export_keys(
                env_path=args.env_file,
                db_container=args.db_container,
                litellm_container=args.litellm_container,
                output_path=args.output,
                output_format=args.output_format,
                include_secrets=args.include_secrets,
                dry_run=args.dry_run,
            )
            sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            if not result["dry_run"] and result["include_secrets"]:
                sys.stderr.write(
                    "Warning: exported file contains decrypted provider API keys. "
                    "Store it securely and never commit it to git.\n"
                )
            return 0
    except LiteLLMToolError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
