#!/usr/bin/env python3
"""
Bootstrap and lifecycle helper for the unified MyHub (``localai``) stack.

Validates root ``.env`` settings, ensures the sparse-checked-out Supabase
directory exists, writes a scoped ``supabase/docker/.env``, ensures the unified
``data/`` layout, generates runtime configs under ``data/runtime/``, starts all
services in a single dependency-ordered Docker Compose pass, and refreshes the
optional-services dashboard snapshot.
"""


# %% [markdown]
# # `start_services.py` — MyHub (`localai`) Bootstrap & Lifecycle
#
# Validates root `.env`, manages the sparse Supabase checkout, generates runtime
# configs under `data/runtime/`, launches the unified Docker Compose stack, and
# refreshes the optional-services dashboard snapshot.

# %% 0.1 Imports
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

# %% [markdown]
# ## 1. Constants & Patterns
#
# Profiles, secret defaults, `data/` layout paths, dashboard maps, and validation regexes.

# %% 1.1 Core Stack & Profile Constants
REPO_ROOT: Path = Path(__file__).resolve().parent
DEFAULT_PROJECT_NAME: str = "localai"
VALID_PROFILES: tuple[str, ...] = ("cpu", "gpu-nvidia", "gpu-amd", "none")
CONFIRM_YES_VALUES: frozenset[str] = frozenset({"y", "yes", "s", "sim"})

OPTIONAL_SUPABASE_ONLY_KEYS: frozenset[str] = frozenset(
    {
        "CERTBOT_EMAIL",
        "COMPOSE_FILE",
        "MINIO_ROOT_USER",
        "PROXY_DOMAIN",
    }
)

# %% 1.2 Example Secret Defaults
EXAMPLE_SECRET_DEFAULTS: dict[str, frozenset[str]] = {
    "N8N_ENCRYPTION_KEY": frozenset({"super-secret-key"}),
    "N8N_USER_MANAGEMENT_JWT_SECRET": frozenset({"even-more-secret"}),
    "POSTGRES_PASSWORD": frozenset({"your-super-secret-and-long-postgres-password"}),
    "JWT_SECRET": frozenset({"your-super-secret-jwt-token-with-at-least-32-characters-long"}),
    "DASHBOARD_PASSWORD": frozenset({"this_password_is_insecure_and_should_be_updated"}),
    "POOLER_TENANT_ID": frozenset({"your-tenant-id"}),
    "PG_META_CRYPTO_KEY": frozenset({"your-encryption-key-32-chars-min"}),
    "REALTIME_DB_ENC_KEY": frozenset({"supabaserealtime"}),
    "SECRET_KEY_BASE": frozenset(
        {"UpNVntn3cDxHJpq99YMc1T1AQgQpc8kfYTuRgBiYa15BLrx8etQoXz3gZv1/u2oq"}
    ),
    "VAULT_ENC_KEY": frozenset({"your-32-character-encryption-key"}),
    "NEO4J_AUTH": frozenset({"neo4j/password"}),
    "CLICKHOUSE_PASSWORD": frozenset({"super-secret-key-1"}),
    "MINIO_ROOT_PASSWORD": frozenset({"super-secret-key-2"}),
    "LANGFUSE_SALT": frozenset({"super-secret-key-3"}),
    "NEXTAUTH_SECRET": frozenset({"super-secret-key-4"}),
    "ENCRYPTION_KEY": frozenset({"0" * 64}),
    "S3_PROTOCOL_ACCESS_KEY_ID": frozenset({"625729a08b95bf1b7ff351a663f3a23c"}),
    "S3_PROTOCOL_ACCESS_KEY_SECRET": frozenset(
        {"850181e4652dd023b7a98c58ae0d2d34bd487ee0cc3254aed6eda37307425907"}
    ),
    "ANON_KEY": frozenset(
        {
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyAgCiAgICAicm9sZSI6ICJhbm9uIiwKICAgICJpc3MiOiAic3VwYWJhc2UtZGVtbyIsCiAgICAiaWF0IjogMTY0MTc2OTIwMCwKICAgICJleHAiOiAxNzk5NTM1NjAwCn0.dc_X5iR_VP_qT0zsiyj_I_OZ2T9FtRU2BBNWN8Bu4GE"
        }
    ),
    "SERVICE_ROLE_KEY": frozenset(
        {
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyAgCiAgICAicm9sZSI6ICJzZXJ2aWNlX3JvbGUiLAogICAgImlzcyI6ICJzdXBhYmFzZS1kZW1vIiwKICAgICJpYXQiOiAxNjQxNzY5MjAwLAogICAgImV4cCI6IDE3OTk1MzU2MDAKfQ.DaYlNEoUrrEn2Ig7tqibS-PHK5vgusbcbo7X36XVt4Q"
        }
    ),
}

# %% 1.3 Data Layout & Config Paths
SUPABASE_JWT_TTL_SECONDS: int = 315_360_000  # 10 years
DEFAULT_DATA_DIR_NAME: str = "data"
DATA_SUBDIRS: tuple[str, ...] = (
    "shared/inbox",
    "shared/media",
    "shared/media/input",
    "shared/media/output",
    "shared/media/workflows",
    "shared/media/models/checkpoints",
    "shared/media/models/diffusion_models",
    "shared/media/models/loras",
    "shared/media/models/vae",
    "shared/media/models/text_encoders",
    "shared/media/models/controlnet",
    "shared/media/models/upscale_models",
    "shared/media/models/embeddings",
    "shared/projects",
    "shared/vault",
    "services/n8n/backup",
    "state",
    "runtime/bifrost",
    "runtime/searxng",
    "runtime/dashboard",
)
BIFROST_BASE_CONFIG_PATH: Path = Path("config") / "bifrost" / "config.base.json"
SEARXNG_BASE_CONFIG_PATH: Path = Path("config") / "searxng" / "settings-base.yml"
INITIALIZED_DATA_DIRS: tuple[Path, ...] = (Path("supabase") / "docker" / "volumes" / "db" / "data",)

# %% 1.4 Dashboard & Volume Mapping Constants
PUBLIC_HOSTNAME_KEYS: tuple[str, ...] = (
    "DASHBOARD_HOSTNAME",
    "N8N_HOSTNAME",
    "WEBUI_HOSTNAME",
    "LANGFLOW_HOSTNAME",
    "SUPABASE_HOSTNAME",
    "LANGFUSE_HOSTNAME",
    "NEO4J_HOSTNAME",
    "BIFROST_HOSTNAME",
    "COMFYUI_HOSTNAME",
)
DASHBOARD_CONFIG_MAP: tuple[tuple[str, str], ...] = (
    ("dashboard", "DASHBOARD_HOSTNAME"),
    ("n8n", "N8N_HOSTNAME"),
    ("webui", "WEBUI_HOSTNAME"),
    ("langflow", "LANGFLOW_HOSTNAME"),
    ("langfuse", "LANGFUSE_HOSTNAME"),
    ("supabase", "SUPABASE_HOSTNAME"),
    ("neo4j", "NEO4J_HOSTNAME"),
    ("ollama", "OLLAMA_HOSTNAME"),
    ("searxng", "SEARXNG_HOSTNAME"),
    ("bifrost", "BIFROST_HOSTNAME"),
    ("comfyui", "COMFYUI_HOSTNAME"),
)
COMMENTED_CADDY_DASHBOARD_KEYS: frozenset[str] = frozenset(
    {"ollama", "searxng", "bifrost", "comfyui"}
)
EXISTING_DATA_VOLUME_SUFFIXES: tuple[str, ...] = (
    "langfuse_postgres_data",
    "n8n_storage",
    "bifrost_data",
    "langflow",
    "open-webui",
    "neo4j_data",
    "comfyui_models",
)

# %% 1.5 Compiled Regex & Placeholder Constants
COMPOSE_VAR_PATTERN = re.compile(r"\$\{([A-Z][A-Z0-9_]+)")
COMPOSE_BARE_ENV_PATTERN = re.compile(r"^\s*-\s+([A-Z][A-Z0-9_]+)\s*$", re.MULTILINE)
PROJECT_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
HEX_64_PATTERN = re.compile(r"[0-9a-fA-F]{64}")
LANGFUSE_PUBLIC_KEY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{3,127}")
LANGFUSE_SECRET_KEY_PATTERN = re.compile(r"sk-lf-[A-Za-z0-9._-]{4,128}")
LANGFUSE_KEY_PLACEHOLDERS: tuple[str, ...] = (
    "<your-project-id>",
    "<generate-your-own>",
    "<some-key>",
    "your_public_key",
    "your_secret_key",
    "pk-lf-xxxxx",
    "sk-lf-xxxxx",
)


# %% [markdown]
# ## 2. Output & Command Helpers
#
# Stdout/stderr emitters, subprocess runner, and Docker Compose binary detection.


# %% 2.1 _emit
def _emit(message: str) -> None:
    """
    Write a single informational line to stdout.

    """
    sys.stdout.write(f"{message}\n")


# %% 2.2 _emit_error
def _emit_error(message: str) -> None:
    """
    Write a single error line to stderr.

    """
    sys.stderr.write(f"{message}\n")


# %% 2.3 run_command
def run_command(
    cmd: list[str],
    cwd: Path | str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """
    Execute an external command and echo it to stdout.

    Args:
        cmd: Argument vector to execute.
        cwd: Optional working directory.
        check: Whether to raise ``CalledProcessError`` on non-zero exit.

    Returns:
        Completed process metadata from ``subprocess.run``.

    """

    _emit("Running: " + " ".join(cmd))
    return subprocess.run(cmd, cwd=cwd, check=check)


# %% 2.4 get_compose_cmd
def get_compose_cmd() -> list[str]:
    """
    Detect whether ``docker compose`` (plugin) or ``docker-compose`` is available.

    Returns:
        Command prefix list for invoking Docker Compose.
    """

    try:
        result = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        if result.returncode == 0:
            return ["docker", "compose"]
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    if shutil.which("docker-compose"):
        return ["docker-compose"]

    return ["docker", "compose"]


# %% [markdown]
# ## 3. Env File Helpers
#
# Secure permission handling, inline-comment stripping, `.env` parsing, and atomic updates.


# %% 3.1 _chmod_owner_only
def _chmod_owner_only(path: Path) -> None:
    """
    Restrict file permissions to ``0o600`` on POSIX hosts (no-op on Windows).

    """

    if os.name == "nt":
        return
    with contextlib.suppress(OSError):
        path.chmod(0o600)


# %% 3.2 _strip_unquoted_inline_comment
def _strip_unquoted_inline_comment(value: str) -> str:
    """
    Remove an unquoted trailing `` # comment`` from an env value.

    """

    for idx, ch in enumerate(value):
        if ch == "#" and idx > 0 and value[idx - 1] in (" ", "\t"):
            return value[:idx].rstrip()
    return value


# %% 3.3 parse_env_file
def parse_env_file(path: Path | str = ".env") -> dict[str, str]:
    """
    Parse active ``KEY=VALUE`` pairs from an env file, stripping surrounding quotes and BOM.

    Args:
        path: Path to the env file to read.

    Returns:
        Mapping of active environment variable names to unquoted string values.

    """

    env_path = Path(path)
    values: dict[str, str] = {}
    with env_path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and (
                (value[0] == '"' and value[-1] == '"') or (value[0] == "'" and value[-1] == "'")
            ):
                value = value[1:-1]
            else:
                value = _strip_unquoted_inline_comment(value)
            values[key] = value
    return values


# %% 3.4 set_env_value
def set_env_value(
    env_path: Path | str,
    key: str,
    value: str,
    *,
    repo_root: Path | None = None,
) -> None:
    """
    Atomically set or append ``KEY=VALUE`` in an env file while preserving comments.

    Replaces the active ``KEY=...`` line (including empty ``KEY=``) in place or
    appends ``KEY=VALUE`` to the end when missing. Preserves ``0o600`` on POSIX and
    never prints other env values.

    Args:
        env_path: Path to the target ``.env`` file.
        key: Environment variable name to update.
        value: Unquoted value to write.
        repo_root: Allowed repository root directory (defaults to the script directory).

    Raises:
        FileNotFoundError: If ``env_path`` does not exist.
        ValueError: If ``env_path`` escapes the repository root or uses symlinks.

    """

    resolved = _resolve_repo_file(env_path, repo_root=repo_root)
    if not resolved.exists():
        raise FileNotFoundError(f"Env file not found: {resolved}")

    key_pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    raw_lines = resolved.read_text(encoding="utf-8-sig").splitlines()
    updated_lines: list[str] = []
    replaced = False

    for line in raw_lines:
        if not line.lstrip().startswith("#") and key_pattern.match(line):
            if not replaced:
                updated_lines.append(f"{key}={value}")
                replaced = True
            continue
        updated_lines.append(line)

    if not replaced:
        if updated_lines and updated_lines[-1].strip():
            updated_lines.append("")
        updated_lines.append(f"{key}={value}")

    temp_path = resolved.with_name(f".{resolved.name}.{os.getpid()}.tmp")
    serialized = "\n".join(updated_lines) + "\n"
    try:
        temp_path.write_text(serialized, encoding="utf-8", newline="\n")
        _chmod_owner_only(temp_path)
        temp_path.replace(resolved)
    finally:
        if temp_path.exists():
            with contextlib.suppress(OSError):
                temp_path.unlink()


# %% [markdown]
# ## 4. Hardware Profile Selection
#
# Resolves and synchronizes `STACK_PROFILE` in `.env` as the single source of truth.


# %% 4.1 _prompt_for_profile
def _prompt_for_profile(
    prompt_fn: Callable[[str], str],
) -> str:
    """
    Interactively demand the user choose one valid hardware profile.

    Args:
        prompt_fn: Input function (defaults to ``input`` in CLI usage).

    Returns:
        Selected profile name from ``VALID_PROFILES``.

    Raises:
        SystemExit: Exit code 1 if the user cancels the selection.

    """

    options_text = "\n".join(
        f"  {index}) {name}" for index, name in enumerate(VALID_PROFILES, start=1)
    )
    _emit("No STACK_PROFILE is configured in .env and --profile was not provided.")
    _emit("Choose a hardware profile to save in .env:")
    _emit(options_text)

    while True:
        try:
            answer = prompt_fn("Enter number (1-4) or profile name ('q' to cancel): ").strip()
        except EOFError:
            _emit_error("Error: Profile selection cancelled (EOF).")
            raise SystemExit(1) from None

        lowered = answer.lower()
        if lowered in {"q", "quit", "exit", "cancel"}:
            _emit_error("Operation cancelled by user.")
            raise SystemExit(1)
        if lowered in VALID_PROFILES:
            return lowered
        if lowered.isdigit():
            idx = int(lowered) - 1
            if 0 <= idx < len(VALID_PROFILES):
                return VALID_PROFILES[idx]
        _emit(f"Invalid selection '{answer}'. Choose one of: {', '.join(VALID_PROFILES)}.")


# %% 4.2 resolve_and_sync_stack_profile
def resolve_and_sync_stack_profile(
    cli_profile: str | None,
    env_path: Path | str = ".env",
    *,
    read_only: bool = False,
    interactive: bool | None = None,
    prompt_fn: Callable[[str], str] = input,
    repo_root: Path | None = None,
) -> tuple[str, str]:
    """
    Resolve the hardware profile using ``.env`` ``STACK_PROFILE`` as single source of truth.

    Behavior:
    - Invalid ``STACK_PROFILE`` in ``.env``: exits with status 1.
    - Missing/empty ``STACK_PROFILE`` in ``.env``:
      - If ``--profile`` was provided: writes it automatically to ``.env`` (unless ``read_only``).
      - If ``--profile`` was omitted: in ``read_only`` mode warns and returns ``("", "unset")``;
        in interactive mode demands the user choose a profile and writes it to ``.env``;
        in non-interactive mode exits with status 1.
    - Valid ``STACK_PROFILE=A`` in ``.env``:
      - If ``--profile`` is omitted or equals ``A``: returns ``(A, ".env")``.
      - If ``--profile B`` differs from ``A``:
        - In ``read_only`` mode: warns and returns ``(B, "cli (check)")`` without writing.
        - In non-interactive mode: exits with status 1.
        - In interactive mode: asks confirmation; declining cancels the process (exit 1)
          without modifying ``.env``; accepting updates ``STACK_PROFILE=B`` in ``.env``.

    Args:
        cli_profile: Optional explicit ``--profile`` argument value.
        env_path: Path to root ``.env``.
        read_only: When ``True`` (e.g., ``--check``), never prompt or write ``.env``.
        interactive: Override TTY detection (``None`` uses ``sys.stdin.isatty()``).
        prompt_fn: Input callable for interactive prompts.
        repo_root: Allowed repository root directory.

    Returns:
        Tuple of ``(resolved_profile, source_label)``.

    Raises:
        SystemExit: Exit code 1 on invalid profile, missing choice, or user cancellation.

    """

    if cli_profile is not None and cli_profile not in VALID_PROFILES:
        _emit_error(
            f"Error: Invalid --profile '{cli_profile}'. Valid values: {', '.join(VALID_PROFILES)}."
        )
        raise SystemExit(1)

    env_file = Path(env_path)
    env_values = parse_env_file(env_file) if env_file.exists() else {}
    env_profile = env_values.get("STACK_PROFILE", "").strip()
    is_interactive = sys.stdin.isatty() if interactive is None else interactive

    if env_profile and env_profile not in VALID_PROFILES:
        _emit_error(
            f"Error: Invalid STACK_PROFILE '{env_profile}' in {env_file}. "
            f"Valid values: {', '.join(VALID_PROFILES)}."
        )
        raise SystemExit(1)

    if not env_profile:
        if cli_profile is not None:
            if read_only:
                _emit(
                    f"Info: STACK_PROFILE is not set in {env_file} yet; "
                    f"running with --profile '{cli_profile}' would save it automatically."
                )
                return cli_profile, "cli (check)"
            if env_file.exists():
                set_env_value(env_file, "STACK_PROFILE", cli_profile, repo_root=repo_root)
                _emit(f"Saved STACK_PROFILE={cli_profile} to {env_file}.")
            return cli_profile, "cli->.env"

        if read_only:
            _emit(
                f"Warning: STACK_PROFILE is not set in {env_file} and --profile was not provided. "
                f"Set STACK_PROFILE to one of: {', '.join(VALID_PROFILES)}."
            )
            return "", "unset"

        if not is_interactive:
            _emit_error(
                f"Error: STACK_PROFILE is not set in {env_file} and --profile was not provided. "
                f"Pass --profile <{'|'.join(VALID_PROFILES)}> or set STACK_PROFILE in .env."
            )
            raise SystemExit(1)

        chosen = _prompt_for_profile(prompt_fn)
        if env_file.exists():
            set_env_value(env_file, "STACK_PROFILE", chosen, repo_root=repo_root)
            _emit(f"Saved STACK_PROFILE={chosen} to {env_file}.")
        return chosen, "prompt->.env"

    if cli_profile is None or cli_profile == env_profile:
        return env_profile, ".env"

    if read_only:
        _emit(
            f"Warning: STACK_PROFILE in {env_file} is '{env_profile}', "
            f"but '--profile {cli_profile}' was provided (--check does not modify .env)."
        )
        return cli_profile, "cli (check)"

    if not is_interactive:
        _emit_error(
            f"Error: STACK_PROFILE in {env_file} is '{env_profile}', but '--profile {cli_profile}' "
            "was requested in a non-interactive terminal. Update STACK_PROFILE in .env manually "
            "or run interactively to confirm."
        )
        raise SystemExit(1)

    try:
        answer = prompt_fn(
            f"STACK_PROFILE in {env_file.name} is set to '{env_profile}', "
            f"but '--profile {cli_profile}' was requested. "
            f"Do you want to run with '{cli_profile}' and update {env_file.name}? [y/N]: "
        ).strip()
    except EOFError:
        _emit_error("Operation cancelled (EOF).")
        raise SystemExit(1) from None

    if answer.lower() not in CONFIRM_YES_VALUES:
        _emit_error("Operation cancelled by user. .env and containers were not modified.")
        raise SystemExit(1)

    set_env_value(env_file, "STACK_PROFILE", cli_profile, repo_root=repo_root)
    _emit(f"Updated STACK_PROFILE={cli_profile} in {env_file}.")
    return cli_profile, "cli->.env"


# %% [markdown]
# ## 5. Langfuse Key Validation
#
# Validates raw Langfuse v4 public/secret key pairs without printing secret values.


# %% 5.1 validate_langfuse_key_pair
def validate_langfuse_key_pair(
    public_key: str,
    secret_key: str,
    *,
    env_prefix: str = "BIFROST_LANGFUSE",
) -> str | None:
    """
    Validate a raw Langfuse v4 public/secret key pair without exposing secret values.

    Accepts both Langfuse v4 non-``pk-lf-`` project IDs (e.g., 25-character CUIDs)
    and legacy/headless-init ``pk-lf-...`` public keys, while requiring ``sk-lf-...``
    for the secret key.

    Args:
        public_key: Raw public key / project ID value from ``.env``.
        secret_key: Raw secret key value from ``.env``.
        env_prefix: Environment variable prefix used in diagnostic messages
            (e.g., ``BIFROST_LANGFUSE`` or ``LANGFLOW_LANGFUSE``).

    Returns:
        Warning/error message if invalid, or ``None`` when both are empty or valid.

    """

    public_var = f"{env_prefix}_PUBLIC_KEY"
    secret_var = f"{env_prefix}_SECRET_KEY"
    pub = public_key.strip()
    sec = secret_key.strip()
    if not pub and not sec:
        return None
    if bool(pub) != bool(sec):
        return (
            f"Both {public_var} and {secret_var} must be set together "
            "(or leave both empty to disable tracing)."
        )

    for var_name, value in ((public_var, pub), (secret_var, sec)):
        lowered = value.lower()
        if any(marker in lowered for marker in LANGFUSE_KEY_PLACEHOLDERS):
            return (
                f"{var_name} still uses an example placeholder; paste your real key "
                "from Langfuse Settings -> API Keys."
            )
        if any(ch.isspace() or ch in "\"':" for ch in value):
            return (
                f"{var_name} contains unsupported whitespace, quotes, or ':'; "
                "paste only the raw key value."
            )

    if pub.startswith("sk-lf-"):
        return (
            f"{public_var} starts with 'sk-lf-'; it looks like a secret key. "
            f"Swap {public_var} and {secret_var}."
        )
    if not LANGFUSE_PUBLIC_KEY_PATTERN.fullmatch(pub):
        return (
            f"{public_var} has an unexpected format; paste your raw Langfuse "
            "public key / project ID from Settings -> API Keys."
        )
    if not LANGFUSE_SECRET_KEY_PATTERN.fullmatch(sec):
        return (
            f"{secret_var} must start with 'sk-lf-' (paste your raw Langfuse secret key "
            "from Settings -> API Keys)."
        )
    return None


# %% [markdown]
# ## 6. Safe Path & Data Directory Helpers
#
# Symlink/junction guards, root containment checks, `DATA_DIR` resolution, and directory creation.


# %% 6.1 _reject_symlinks_in_path
def _reject_symlinks_in_path(
    raw_path: Path, *, base: Path | None = None, raw_base: Path | None = None
) -> None:
    """
    Raise ``ValueError`` if ``raw_path`` traverses any symlink or junction.

    Args:
        raw_path: Candidate path to inspect before resolving.
        base: Resolved base directory when checking relative segments.
        raw_base: Unresolved base directory alias (optional).

    Raises:
        ValueError: If any component of ``raw_path`` is a symlink or junction.

    """

    rel_parts: tuple[str, ...] | None = None
    if base is not None:
        bases = (base, raw_base.absolute()) if raw_base is not None else (base,)
        for candidate_base in bases:
            try:
                rel_parts = raw_path.relative_to(candidate_base).parts
                break
            except ValueError:
                continue

    if rel_parts is not None and base is not None:
        current = base
        for segment in rel_parts:
            current = current / segment
            if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
                raise ValueError(f"Refusing to access symlink or junction path: {raw_path}")
        return

    for part in (raw_path, *raw_path.parents):
        if part == part.parent:
            break
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError(f"Refusing to access symlink or junction path: {raw_path}")


# %% 6.2 _resolve_repo_file
def _resolve_repo_file(path: Path | str, repo_root: Path | None = None) -> Path:
    """
    Resolve a repository-local file path and reject symlinks, junctions, or escapes.

    Args:
        path: Target file path (absolute or relative to ``repo_root``).
        repo_root: Allowed repository root directory (defaults to the script directory).

    Returns:
        Resolved ``Path`` inside ``repo_root``.

    Raises:
        ValueError: If the path traverses a symlink/junction or resolves outside ``repo_root``.

    """

    raw_root = REPO_ROOT if repo_root is None else Path(repo_root)
    root = raw_root.resolve()
    candidate = Path(path)
    raw_path = candidate if candidate.is_absolute() else root / candidate

    _reject_symlinks_in_path(raw_path, base=root, raw_base=raw_root)

    resolved = raw_path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Refusing to access path outside repository root: {resolved}") from exc
    return resolved


# %% 6.3 _resolve_allowed_file
def _resolve_allowed_file(
    path: Path | str,
    *,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
) -> Path:
    """
    Resolve a file inside ``repo_root`` or an explicitly configured ``data_dir``.

    When ``data_dir`` is ``None``, enforces strict ``repo_root`` containment via
    ``_resolve_repo_file``. Symlinks and junctions are rejected in both modes.

    Args:
        path: Target file path (absolute or relative to ``repo_root``).
        repo_root: Allowed repository root directory.
        data_dir: Optional external data root directory resolved from ``DATA_DIR``.

    Returns:
        Resolved ``Path`` contained within an allowed root.

    Raises:
        ValueError: If the path traverses a symlink/junction or escapes allowed roots.

    """

    if data_dir is None:
        return _resolve_repo_file(path, repo_root=repo_root)

    raw_root = REPO_ROOT if repo_root is None else Path(repo_root)
    root = raw_root.resolve()
    allowed_data = data_dir.resolve()
    candidate = Path(path)
    raw_path = candidate if candidate.is_absolute() else root / candidate

    _reject_symlinks_in_path(raw_path)

    resolved = raw_path.resolve()
    for allowed_base in (root, allowed_data):
        try:
            resolved.relative_to(allowed_base)
            return resolved
        except ValueError:
            continue
    raise ValueError(f"Refusing to access path outside repository root and DATA_DIR: {resolved}")


# %% 6.4 _display_path
def _display_path(target: Path, repo_root: Path | None = None) -> str:
    """
    Format ``target`` relative to ``repo_root`` when contained, else as an absolute string.

    Args:
        target: Resolved file or directory path.
        repo_root: Repository root directory for relative formatting.

    Returns:
        Display-friendly path string.

    """

    root = (REPO_ROOT if repo_root is None else Path(repo_root)).resolve()
    try:
        return target.relative_to(root).as_posix()
    except ValueError:
        return str(target)


# %% 6.5 resolve_project_name
def resolve_project_name(
    env_path: Path | str = ".env",
    *,
    repo_root: Path | None = None,
) -> str:
    """
    Resolve and validate the Docker Compose project name from ``COMPOSE_PROJECT_NAME``.

    Precedence matches Docker Compose: shell environment variable > root ``.env``
    > ``DEFAULT_PROJECT_NAME`` (``localai``).

    Args:
        env_path: Path to root ``.env``.
        repo_root: Repository root directory (defaults to ``REPO_ROOT``).

    Returns:
        Validated Compose project name.

    Raises:
        ValueError: If ``COMPOSE_PROJECT_NAME`` does not match ``^[a-z0-9][a-z0-9_-]*$``.

    """

    root = (REPO_ROOT if repo_root is None else Path(repo_root)).resolve()
    env_candidate = Path(env_path)
    resolved_env = env_candidate if env_candidate.is_absolute() else root / env_candidate
    raw_value = os.environ.get("COMPOSE_PROJECT_NAME", "").strip()
    if not raw_value and resolved_env.exists():
        raw_value = parse_env_file(resolved_env).get("COMPOSE_PROJECT_NAME", "").strip()
    if not raw_value:
        return DEFAULT_PROJECT_NAME
    if not PROJECT_NAME_PATTERN.fullmatch(raw_value):
        raise ValueError(
            f"Invalid COMPOSE_PROJECT_NAME '{raw_value}': must match "
            "'^[a-z0-9][a-z0-9_-]*$' (lowercase letters, digits, hyphens, or underscores; "
            "must start with a letter or digit)."
        )
    return raw_value


# %% 6.6 resolve_data_dir
def resolve_data_dir(
    env_path: Path | str = ".env",
    *,
    repo_root: Path | None = None,
) -> Path:
    """
    Resolve the unified host data root directory from ``DATA_DIR`` (env > ``.env`` > ``./data``).

    Matches Docker Compose variable precedence. Relative values are resolved
    strictly inside ``repo_root``; absolute values are allowed for external
    drives. Tilde paths (``~``) and symlinks/junctions are always rejected.

    Args:
        env_path: Path to root ``.env``.
        repo_root: Repository root directory (defaults to ``REPO_ROOT``).

    Returns:
        Resolved ``Path`` to the unified data root directory.

    Raises:
        ValueError: If ``DATA_DIR`` uses ``~``, escapes ``repo_root`` when relative,
            or traverses a symlink or junction.

    """

    root = (REPO_ROOT if repo_root is None else Path(repo_root)).resolve()
    env_candidate = Path(env_path)
    resolved_env = env_candidate if env_candidate.is_absolute() else root / env_candidate
    raw_value = os.environ.get("DATA_DIR", "").strip()
    if not raw_value and resolved_env.exists():
        raw_value = parse_env_file(resolved_env).get("DATA_DIR", "").strip()
    if not raw_value:
        raw_value = DEFAULT_DATA_DIR_NAME

    if raw_value == "~" or raw_value.startswith(("~/", "~\\")):
        raise ValueError(
            "DATA_DIR cannot use '~' because Docker Compose does not expand tilde paths; "
            "use a relative path (e.g., './data') or an explicit absolute path."
        )

    candidate = Path(raw_value)
    if candidate.is_absolute():
        _reject_symlinks_in_path(candidate)
        return candidate.resolve()
    return _resolve_repo_file(candidate, repo_root=root)


# %% 6.6 bifrost_runtime_config_path
def bifrost_runtime_config_path(data_dir: Path) -> Path:
    """Return the generated Bifrost runtime config path inside ``data_dir``."""
    return data_dir / "runtime" / "bifrost" / "config.json"


# %% 6.7 searxng_runtime_settings_path
def searxng_runtime_settings_path(data_dir: Path) -> Path:
    """Return the generated SearXNG runtime settings path inside ``data_dir``."""
    return data_dir / "runtime" / "searxng" / "settings.yml"


# %% 6.8 dashboard_runtime_config_path
def dashboard_runtime_config_path(data_dir: Path) -> Path:
    """Return the generated dashboard ``config.json`` path inside ``data_dir``."""
    return data_dir / "runtime" / "dashboard" / "config.json"


# %% 6.9 ensure_data_directories
def ensure_data_directories(
    data_dir: Path,
    *,
    check_only: bool = False,
    repo_root: Path | None = None,
) -> list[Path]:
    """
    Ensure the unified ``data/`` directory hierarchy exists without overwriting files.

    Args:
        data_dir: Resolved unified host data root directory.
        check_only: When ``True``, report missing directories without creating them.
        repo_root: Repository root used for concise log formatting.

    Returns:
        List of missing (in ``check_only`` mode) or newly created directory paths.

    """

    missing: list[Path] = []
    for rel_dir in DATA_SUBDIRS:
        target = data_dir / rel_dir
        if not target.is_dir():
            missing.append(target)

    if not missing:
        return []

    label = _display_path(data_dir, repo_root=repo_root)
    if check_only:
        _emit(
            f"Data directories not created yet under {label} "
            f"({len(missing)} missing; will be created on start)."
        )
        return missing

    for target in missing:
        target.mkdir(parents=True, exist_ok=True)
    _emit(f"Ensured {len(missing)} data directory(ies) under {label}.")
    return missing


# %% [markdown]
# ## 7. Runtime Config Generation
#
# Generates gitignored runtime configs for Bifrost, `STACK_CONTROL_TOKEN`, and the dashboard.


# %% 7.1 ensure_bifrost_config
def ensure_bifrost_config(
    config_path: Path | str = "data/runtime/bifrost/config.json",
    base_path: Path | str = BIFROST_BASE_CONFIG_PATH,
    *,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
    check_only: bool = False,
) -> bool:
    """
    Ensure runtime Bifrost ``config.json`` exists by copying ``config/bifrost/config.base.json``.

    Args:
        config_path: Destination runtime Bifrost config path (gitignored under ``data/``).
        base_path: Tracked base template path.
        repo_root: Allowed repository root directory.
        data_dir: Optional resolved ``DATA_DIR`` root allowed for runtime output.
        check_only: When ``True``, report status without creating the file.

    Returns:
        ``True`` if ``config_path`` exists (or was created), else ``False``.

    """

    target = _resolve_allowed_file(config_path, repo_root=repo_root, data_dir=data_dir)
    template = _resolve_repo_file(base_path, repo_root=repo_root)
    if target.exists():
        return True
    if not template.exists():
        _emit(f"Warning: Bifrost base template not found at {template}.")
        return False
    if check_only:
        _emit(
            f"Bifrost runtime config not created yet (will be generated from {template.name} on start)."
        )
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template, target)
    _emit(f"Created {_display_path(target, repo_root=repo_root)} from {template.name}.")
    return True


# %% 7.2 ensure_stack_control_token
def ensure_stack_control_token(
    env_path: Path | str = ".env",
    *,
    repo_root: Path | None = None,
    read_only: bool = False,
) -> bool:
    """
    Auto-generate and persist ``STACK_CONTROL_TOKEN`` in ``.env`` if missing or empty.

    Never echoes the token value.

    Args:
        env_path: Path to root ``.env``.
        repo_root: Allowed repository root directory.
        read_only: When ``True``, only warn without modifying ``.env``.

    Returns:
        ``True`` if a non-empty token is present (or was written), else ``False``.

    """

    resolved = _resolve_repo_file(env_path, repo_root=repo_root)
    if not resolved.exists():
        return False
    env = parse_env_file(resolved)
    if env.get("STACK_CONTROL_TOKEN", "").strip():
        return True
    if read_only:
        _emit(
            "Warning: STACK_CONTROL_TOKEN is missing in .env "
            "(will be auto-generated automatically on next start)."
        )
        return False
    set_env_value(resolved, "STACK_CONTROL_TOKEN", secrets.token_hex(32), repo_root=repo_root)
    _emit("Generated and saved STACK_CONTROL_TOKEN in .env (value hidden).")
    return True


# %% 7.3 generate_dashboard_config
def generate_dashboard_config(
    *,
    environment: str = "private",
    env_path: Path | str = ".env",
    output_path: Path | str = "data/runtime/dashboard/config.json",
    repo_root: Path | None = None,
    data_dir: Path | None = None,
    project_name: str | None = None,
) -> Path:
    """
    Write runtime dashboard ``config.json`` using proper JSON serialization.

    In ``public`` mode, omits ``project_name``, ``stack_profile``, commented-out
    Caddy services, and unset/port-only fallback values so internal topology is
    not leaked.

    Args:
        environment: Target deployment environment (``private`` or ``public``).
        env_path: Path to root ``.env``.
        output_path: Destination JSON file served at ``/config.json``.
        repo_root: Allowed repository root directory.
        data_dir: Optional resolved ``DATA_DIR`` root allowed for runtime output.
        project_name: Optional pre-resolved Compose project name override.

    Returns:
        Resolved path to the generated ``config.json`` file.

    """

    env_file = _resolve_repo_file(env_path, repo_root=repo_root)
    target = _resolve_allowed_file(output_path, repo_root=repo_root, data_dir=data_dir)
    env = parse_env_file(env_file) if env_file.exists() else {}

    payload: dict[str, str] = {}
    for json_key, env_key in DASHBOARD_CONFIG_MAP:
        raw_value = env.get(env_key, "").strip()
        if environment == "public":
            if json_key in COMMENTED_CADDY_DASHBOARD_KEYS:
                continue
            if not raw_value or raw_value.startswith(":"):
                continue
        payload[json_key] = raw_value

    if environment != "public":
        payload["stack_profile"] = env.get("STACK_PROFILE", "").strip()
        payload["project_name"] = (
            resolve_project_name(env_file, repo_root=repo_root)
            if project_name is None
            else project_name
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        temp_path.replace(target)
    finally:
        if temp_path.exists():
            with contextlib.suppress(OSError):
                temp_path.unlink()
    _emit(f"Generated {_display_path(target, repo_root=repo_root)} ({environment} mode).")
    return target


# %% [markdown]
# ## 8. Bifrost OTel & Langfuse Integration
#
# Reads/toggles Bifrost's `otel` plugin config, checks container state, and recreates `bifrost`.


# %% 8.1 get_bifrost_otel_enabled
def get_bifrost_otel_enabled(
    config_path: Path | str = "data/runtime/bifrost/config.json",
    *,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
) -> bool | None:
    """
    Read the current ``enabled`` flag of the ``otel`` plugin in Bifrost's runtime ``config.json``.

    Args:
        config_path: Path to Bifrost's runtime ``config.json``.
        repo_root: Allowed repository root directory.
        data_dir: Optional resolved ``DATA_DIR`` root allowed for runtime input.

    Returns:
        Boolean enabled state when present, or ``None`` if unavailable or missing.

    """

    try:
        resolved = _resolve_allowed_file(config_path, repo_root=repo_root, data_dir=data_dir)
        if not resolved.exists():
            return None
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None

    plugins = data.get("plugins")
    if not isinstance(plugins, list):
        return None
    for plugin in plugins:
        if isinstance(plugin, dict) and plugin.get("name") == "otel":
            return bool(plugin.get("enabled", False))
    return None


# %% 8.2 get_bifrost_otel_collector_url
def get_bifrost_otel_collector_url(
    config_path: Path | str = "data/runtime/bifrost/config.json",
    *,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
) -> str | None:
    """
    Read the ``collector_url`` of the ``otel`` plugin in Bifrost's runtime ``config.json``.

    Args:
        config_path: Path to Bifrost's runtime ``config.json``.
        repo_root: Allowed repository root directory.
        data_dir: Optional resolved ``DATA_DIR`` root allowed for runtime input.

    Returns:
        Configured collector URL string when present, or ``None`` if unavailable.

    """

    try:
        resolved = _resolve_allowed_file(config_path, repo_root=repo_root, data_dir=data_dir)
        if not resolved.exists():
            return None
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None

    plugins = data.get("plugins")
    if not isinstance(plugins, list):
        return None
    for plugin in plugins:
        if isinstance(plugin, dict) and plugin.get("name") == "otel":
            plugin_cfg = plugin.get("config")
            if isinstance(plugin_cfg, dict):
                raw_url = plugin_cfg.get("collector_url")
                if isinstance(raw_url, str):
                    return raw_url.strip()
    return None


# %% 8.3 _normalize_langfuse_otel_collector_url
def _normalize_langfuse_otel_collector_url(url: str) -> str:
    """
    Ensure a Langfuse OTel HTTP ``collector_url`` includes the required ``/v1/traces`` suffix.

    Bifrost's HTTP OTel exporter POSTs directly to ``collector_url`` without appending
    ``/v1/traces``, whereas Langfuse v4 serves OTLP trace ingestion at
    ``/api/public/otel/v1/traces``.

    Args:
        url: Existing ``collector_url`` string from Bifrost's runtime ``config.json``.

    Returns:
        Normalized collector URL with ``/v1/traces`` appended when targeting ``/api/public/otel``.

    """

    stripped = url.strip().rstrip("/")
    if stripped.endswith("/api/public/otel"):
        return f"{stripped}/v1/traces"
    return url


# %% 8.4 set_bifrost_otel_enabled
def set_bifrost_otel_enabled(
    config_path: Path | str = "data/runtime/bifrost/config.json",
    *,
    enabled: bool,
    dry_run: bool = False,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
) -> bool:
    """
    Sync the ``otel`` plugin ``enabled`` flag and Langfuse trace endpoint in Bifrost's ``config.json``.

    Args:
        config_path: Path to Bifrost's runtime ``config.json``.
        enabled: Desired boolean value for ``otel.enabled``.
        dry_run: When ``True``, log planned changes without writing to disk.
        repo_root: Allowed repository root directory.
        data_dir: Optional resolved ``DATA_DIR`` root allowed for runtime output.

    Returns:
        ``True`` if ``config.json`` changed (or would change in ``dry_run`` mode), else ``False``.

    Raises:
        FileNotFoundError: If ``config_path`` does not exist.
        ValueError: If ``config_path`` escapes allowed roots or lacks an ``otel`` plugin entry.

    """

    resolved = _resolve_allowed_file(config_path, repo_root=repo_root, data_dir=data_dir)
    if not resolved.exists():
        raise FileNotFoundError(f"Bifrost config not found at {resolved}.")

    data = json.loads(resolved.read_text(encoding="utf-8"))
    plugins = data.get("plugins")
    if not isinstance(plugins, list):
        raise ValueError(f"Invalid 'plugins' list in {resolved}.")

    target_plugin: dict[str, object] | None = None
    for plugin in plugins:
        if isinstance(plugin, dict) and plugin.get("name") == "otel":
            target_plugin = plugin
            break

    if target_plugin is None:
        raise ValueError(f"Could not find 'otel' plugin entry in {resolved}.")

    current_enabled = bool(target_plugin.get("enabled", False))
    enabled_changed = current_enabled != enabled

    plugin_cfg = target_plugin.get("config")
    url_changed = False
    normalized_url = ""
    if isinstance(plugin_cfg, dict) and isinstance(plugin_cfg.get("collector_url"), str):
        current_url = str(plugin_cfg["collector_url"])
        normalized_url = _normalize_langfuse_otel_collector_url(current_url)
        url_changed = normalized_url != current_url

    if not enabled_changed and not url_changed:
        return False

    if dry_run:
        if enabled_changed:
            _emit(f"[dry-run] Would set otel.enabled={str(enabled).lower()} in {resolved}.")
        if url_changed:
            _emit(
                f"[dry-run] Would update otel.config.collector_url={normalized_url} in {resolved}."
            )
        return True

    target_plugin["enabled"] = enabled
    if url_changed and isinstance(plugin_cfg, dict):
        plugin_cfg["collector_url"] = normalized_url
    resolved.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return True


# %% 8.5 _is_docker_daemon_running
def _is_docker_daemon_running() -> bool:
    """
    Return ``True`` when the Docker daemon responds to ``docker info``.

    """

    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# %% 8.6 _container_exists
def _container_exists(container_name: str) -> bool:
    """
    Return ``True`` when a Docker container with ``container_name`` exists.

    """

    try:
        result = subprocess.run(
            ["docker", "container", "inspect", container_name],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# %% 8.7 _is_container_running
def _is_container_running(container_name: str) -> bool:
    """
    Return ``True`` when ``container_name`` exists and is currently running.

    """

    try:
        result = subprocess.run(
            ["docker", "container", "inspect", "-f", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        return result.returncode == 0 and result.stdout.strip().lower() == "true"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# %% 8.8 apply_bifrost_langfuse_config
def apply_bifrost_langfuse_config(
    *,
    environment: str = "private",
    env_path: Path | str = ".env",
    config_path: Path | str = "data/runtime/bifrost/config.json",
    base_config_path: Path | str = BIFROST_BASE_CONFIG_PATH,
    recreate_container: bool = True,
    strict: bool = True,
    dry_run: bool = False,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
) -> int:
    """
    Generate runtime Bifrost ``config.json`` if needed and sync OTel state with Langfuse v4 keys.

    When ``recreate_container`` is ``True`` and Docker/``bifrost`` are available,
    recreates only the ``bifrost`` container so updated environment variables and
    ``config.json`` take effect without touching other services.

    Args:
        environment: Target deployment environment (``private`` or ``public``).
        env_path: Path to root ``.env``.
        config_path: Path to runtime Bifrost ``config.json``.
        base_config_path: Path to tracked ``config/bifrost/config.base.json``.
        recreate_container: Recreate ``bifrost`` if running after syncing config.
        strict: When ``False``, warn on invalid key pairs and keep OTel disabled instead of aborting.
        dry_run: Preview actions without modifying files or containers.
        repo_root: Allowed repository root directory.
        data_dir: Optional resolved ``DATA_DIR`` root allowed for runtime output.

    Returns:
        Exit code (``0`` on success, ``1`` on validation/config error).

    """

    try:
        env_file = _resolve_repo_file(env_path, repo_root=repo_root)
        config_file = _resolve_allowed_file(config_path, repo_root=repo_root, data_dir=data_dir)
    except ValueError as exc:
        _emit_error(f"Error: {exc}")
        return 1

    if not env_file.exists():
        _emit_error(f"Error: {env_file} not found.")
        return 1

    env = parse_env_file(env_file)
    if env.get("BIFROST_LANGFUSE_AUTH", "").strip():
        _emit(
            "Warning: BIFROST_LANGFUSE_AUTH is deprecated and no longer used; "
            "replace it with BIFROST_LANGFUSE_PUBLIC_KEY and BIFROST_LANGFUSE_SECRET_KEY."
        )

    public_key = env.get("BIFROST_LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = env.get("BIFROST_LANGFUSE_SECRET_KEY", "").strip()
    key_error = validate_langfuse_key_pair(public_key, secret_key)
    if key_error:
        if strict:
            _emit_error(f"Error: {key_error}")
            return 1
        _emit(f"Warning: {key_error} Keeping Bifrost OTel disabled for this start.")
        desired_enabled = False
    else:
        desired_enabled = bool(public_key and secret_key)

    config_label = _display_path(config_file, repo_root=repo_root)
    if not config_file.exists():
        try:
            base_file = _resolve_repo_file(base_config_path, repo_root=repo_root)
        except ValueError as exc:
            _emit_error(f"Error: {exc}")
            return 1
        if base_file.exists():
            if dry_run:
                _emit(f"[dry-run] Would create {config_label} from {base_file.name}.")
                return 0
            ensure_bifrost_config(
                config_file,
                base_file,
                repo_root=repo_root,
                data_dir=data_dir,
            )
        elif not recreate_container:
            return 0

    try:
        changed = set_bifrost_otel_enabled(
            config_file,
            enabled=desired_enabled,
            dry_run=dry_run,
            repo_root=repo_root,
            data_dir=data_dir,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        _emit_error(f"Error: Failed to update Bifrost OTel config: {exc}")
        return 1

    state_label = "enabled" if desired_enabled else "disabled"
    if changed and not dry_run:
        _emit(f"Updated {config_label}: otel.enabled={str(desired_enabled).lower()}.")
    elif not changed:
        _emit(f"Bifrost OTel is already {state_label} in {config_label}.")

    if not recreate_container:
        return 0

    project_name = resolve_project_name(env_file, repo_root=repo_root)
    recreate_cmd = [
        *_build_compose_base_cmd(environment=environment, project_name=project_name),
        "up",
        "-d",
        "--no-deps",
        "--force-recreate",
        "bifrost",
    ]
    if dry_run:
        _emit("[dry-run] Would run: " + " ".join(recreate_cmd))
        return 0

    if not _is_docker_daemon_running():
        _emit(f"Docker daemon is not running; {config_label} is ready for the next stack start.")
        return 0

    if not _container_exists("bifrost"):
        _emit(
            "Container 'bifrost' has not been created yet; "
            f"{config_label} is ready for the next stack start."
        )
        return 0

    run_command(recreate_cmd, cwd=REPO_ROOT if repo_root is None else Path(repo_root))
    if desired_enabled and not _is_container_running("langfuse-web"):
        _emit(
            "Tip: langfuse-web is not currently running. "
            "Start it with 'python manage_services.py start langfuse' to receive traces."
        )
    return 0


# %% [markdown]
# ## 9. Secret Generation & `.env` Initialization
#
# Signs Supabase HS256 JWTs, generates fresh stack secrets, initializes `.env`, and validates invariants.


# %% 9.1 _base64url_encode
def _base64url_encode(raw: bytes) -> str:
    """
    Encode raw bytes using unpadded URL-safe Base64 for JWT segments.

    Args:
        raw: Bytes to encode.

    Returns:
        Unpadded URL-safe Base64 ASCII string.

    """

    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


# %% 9.2 sign_supabase_jwt
def sign_supabase_jwt(
    jwt_secret: str,
    role: str,
    *,
    issued_at: int | None = None,
    ttl_seconds: int = SUPABASE_JWT_TTL_SECONDS,
) -> str:
    """
    Sign a legacy HS256 Supabase API key JWT with the given ``JWT_SECRET``.

    Args:
        jwt_secret: Symmetric HS256 signing secret matching ``JWT_SECRET``.
        role: Supabase role claim (``anon`` or ``service_role``).
        issued_at: Optional Unix epoch timestamp; defaults to current time.
        ttl_seconds: Token lifetime in seconds (default: 10 years).

    Returns:
        Compact HS256 JWT string.

    """

    iat = int(time.time()) if issued_at is None else issued_at
    header_json = json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
    payload_json = json.dumps(
        {"role": role, "iss": "supabase", "iat": iat, "exp": iat + ttl_seconds},
        separators=(",", ":"),
    ).encode("utf-8")
    signing_input = f"{_base64url_encode(header_json)}.{_base64url_encode(payload_json)}"
    signature = hmac.new(
        jwt_secret.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_base64url_encode(signature)}"


# %% 9.3 generate_env_secrets
def generate_env_secrets() -> dict[str, str]:
    """
    Generate a fresh, format-valid mapping of stack secrets and paired Supabase JWTs.

    Returns:
        Dictionary mapping environment variable names to freshly generated values.

    """

    jwt_secret = secrets.token_hex(32)
    return {
        "N8N_ENCRYPTION_KEY": secrets.token_hex(32),
        "N8N_USER_MANAGEMENT_JWT_SECRET": secrets.token_hex(32),
        "POSTGRES_PASSWORD": secrets.token_hex(24),
        "JWT_SECRET": jwt_secret,
        "ANON_KEY": sign_supabase_jwt(jwt_secret, "anon"),
        "SERVICE_ROLE_KEY": sign_supabase_jwt(jwt_secret, "service_role"),
        "DASHBOARD_PASSWORD": secrets.token_urlsafe(24),
        "POOLER_TENANT_ID": str(1000 + secrets.randbelow(9000)),
        "PG_META_CRYPTO_KEY": secrets.token_hex(24),
        "REALTIME_DB_ENC_KEY": secrets.token_hex(8),
        "SECRET_KEY_BASE": secrets.token_hex(32),
        "VAULT_ENC_KEY": secrets.token_hex(16),
        "NEO4J_AUTH": f"neo4j/{secrets.token_hex(16)}",
        "CLICKHOUSE_PASSWORD": secrets.token_hex(16),
        "MINIO_ROOT_PASSWORD": secrets.token_hex(16),
        "LANGFUSE_SALT": secrets.token_hex(16),
        "NEXTAUTH_SECRET": secrets.token_hex(16),
        "ENCRYPTION_KEY": secrets.token_hex(32),
        "BIFROST_ENCRYPTION_KEY": secrets.token_hex(32),
        "BIFROST_SETUP_TOKEN": secrets.token_hex(32),
        "LOGFLARE_PUBLIC_ACCESS_TOKEN": secrets.token_hex(24),
        "LOGFLARE_PRIVATE_ACCESS_TOKEN": secrets.token_hex(24),
        "S3_PROTOCOL_ACCESS_KEY_ID": secrets.token_hex(16),
        "S3_PROTOCOL_ACCESS_KEY_SECRET": secrets.token_hex(32),
        "STACK_CONTROL_TOKEN": secrets.token_hex(32),
    }


# %% 9.4 _find_existing_docker_volumes
def _find_existing_docker_volumes(project_name: str | None = None) -> list[str]:
    """
    Return existing ``<project>_*`` data volumes if Docker is reachable.

    Args:
        project_name: Optional Compose project name override.

    Returns:
        List of matching Docker named volume names currently present.

    """

    resolved_project = resolve_project_name() if project_name is None else project_name
    try:
        result = subprocess.run(
            ["docker", "volume", "ls", "--format", "{{.Name}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    existing = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    expected = [f"{resolved_project}_{suffix}" for suffix in EXISTING_DATA_VOLUME_SUFFIXES]
    return [name for name in expected if name in existing]


# %% 9.5 find_initialized_data_dirs
def find_initialized_data_dirs(repo_root: Path | str = ".") -> list[Path]:
    """
    Find persistent database directories that already contain initialized data.

    Args:
        repo_root: Repository root path to inspect.

    Returns:
        List of non-empty initialized data directory paths.

    """

    base = Path(repo_root).resolve()
    found: list[Path] = []
    for relative_dir in INITIALIZED_DATA_DIRS:
        candidate = (base / relative_dir).resolve()
        if candidate.is_dir() and any(candidate.iterdir()):
            found.append(relative_dir)
    return found


# %% 9.6 init_env_file
def init_env_file(
    template_path: Path | str = ".env.example",
    output_path: Path | str = ".env",
) -> list[str]:
    """
    Create root ``.env`` from ``.env.example`` populated with freshly generated secrets.

    Refuses to overwrite an existing ``.env`` or run when persistent database
    directories already contain data so immutable secrets cannot be clobbered.
    Secret values are never printed to stdout or stderr.

    Args:
        template_path: Path to the source ``.env.example`` template.
        output_path: Destination path for the newly created ``.env`` file.

    Returns:
        List of environment variable names populated with generated values.

    """

    template_file = Path(template_path).resolve()
    output_file = Path(output_path).resolve()

    if not template_file.exists():
        _emit_error(f"Error: Template file not found at {template_file}.")
        sys.exit(1)

    if output_file.exists():
        _emit_error(
            f"Error: {output_file.name} already exists at {output_file}; refusing to overwrite it."
        )
        _emit_error(
            "Back up or remove it manually only if you are performing a fresh, uninitialized setup."
        )
        sys.exit(1)

    initialized_dirs = find_initialized_data_dirs(output_file.parent)
    if initialized_dirs:
        joined = ", ".join(str(path) for path in initialized_dirs)
        _emit_error(
            f"Error: Found initialized data directories ({joined}). "
            "Refusing to generate new immutable secrets against existing databases."
        )
        sys.exit(1)

    existing_volumes = _find_existing_docker_volumes()
    if existing_volumes:
        _emit(
            "Warning: Detected existing Docker named volume(s): "
            + ", ".join(existing_volumes)
            + ". Generating new immutable secrets will break decryption/auth for existing data."
        )

    generated = generate_env_secrets()
    updated_lines: list[str] = []
    populated_keys: list[str] = []

    with template_file.open(encoding="utf-8-sig") as handle:
        for raw_line in handle:
            line = raw_line.rstrip("\r\n")
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in line:
                key = line.split("=", 1)[0].strip()
                if key in generated:
                    updated_lines.append(f"{key}={generated[key]}")
                    populated_keys.append(key)
                    continue
            updated_lines.append(line)

    output_file.write_text("\n".join(updated_lines) + "\n", encoding="utf-8", newline="\n")
    _chmod_owner_only(output_file)
    _emit(
        f"Created {output_file.name} from {template_file.name} with "
        f"{len(populated_keys)} generated secret(s) and paired Supabase HS256 JWTs."
    )
    _emit("Populated keys: " + ", ".join(populated_keys))
    _emit(
        "IMPORTANT: Back up .env in a password manager before first boot. "
        "Do NOT rotate immutable secrets after databases are initialized."
    )
    return populated_keys


# %% 9.7 validate_env_file
def validate_env_file(environment: str = "private", env_path: Path | str = ".env") -> None:
    """
    Validate that root ``.env`` exists and check critical secret/config invariants.

    Hard errors exit with status 1 before touching containers. Non-breaking
    issues (placeholder defaults, optional tracing key format, public-mode
    hardening reminders) emit warnings without printing secret values.

    Args:
        environment: Target deployment environment (``private`` or ``public``).
        env_path: Path to the root ``.env`` file.

    """

    root_env = Path(env_path)
    if not root_env.exists():
        _emit_error("Error: .env file not found in repository root.")
        _emit_error(
            "Copy .env.example to .env and configure your secrets before starting services."
        )
        sys.exit(1)
    _emit("Found root .env file.")

    env = parse_env_file(root_env)

    encryption_key = env.get("ENCRYPTION_KEY", "")
    if not HEX_64_PATTERN.fullmatch(encryption_key):
        _emit_error(
            "Error: ENCRYPTION_KEY in .env must be a 64-character hex string (32 bytes).\n"
            'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
        )
        sys.exit(1)

    pg_password = env.get("POSTGRES_PASSWORD", "")
    bad_chars = [char for char in "@%:/$?#& \t" if char in pg_password]
    if bad_chars:
        rendered_chars = ", ".join(repr(c) for c in bad_chars)
        _emit_error(
            f"Error: POSTGRES_PASSWORD in .env contains unsupported URI/interpolation characters "
            f"({rendered_chars}). Use hex or alphanumeric characters to avoid breaking "
            "DATABASE_URL parsing and Compose interpolation."
        )
        sys.exit(1)

    if "CUDA_VISIBLE_DEVICES" in env and env["CUDA_VISIBLE_DEVICES"].strip() == "":
        _emit_error(
            'Error: CUDA_VISIBLE_DEVICES is set to an empty string ("") in .env, which hides all '
            "GPUs from Ollama. Comment it out to use all GPUs or pass explicit device indices."
        )
        sys.exit(1)

    default_keys = [
        key for key, defaults in sorted(EXAMPLE_SECRET_DEFAULTS.items()) if env.get(key) in defaults
    ]
    if default_keys:
        _emit(
            "Warning: The following keys in .env still match .env.example default values: "
            + ", ".join(default_keys)
            + ". Replace them before first boot (do NOT rotate immutable secrets after initialization)."
        )

    if env.get("BIFROST_LANGFUSE_AUTH", "").strip():
        _emit(
            "Warning: BIFROST_LANGFUSE_AUTH in .env is deprecated and no longer used; "
            "replace it with BIFROST_LANGFUSE_PUBLIC_KEY and BIFROST_LANGFUSE_SECRET_KEY, "
            "then run 'python start_services.py --apply-langfuse'."
        )

    bifrost_key_warning = validate_langfuse_key_pair(
        env.get("BIFROST_LANGFUSE_PUBLIC_KEY", ""),
        env.get("BIFROST_LANGFUSE_SECRET_KEY", ""),
        env_prefix="BIFROST_LANGFUSE",
    )
    if bifrost_key_warning:
        _emit(f"Warning: {bifrost_key_warning}")

    langflow_key_warning = validate_langfuse_key_pair(
        env.get("LANGFLOW_LANGFUSE_PUBLIC_KEY", ""),
        env.get("LANGFLOW_LANGFUSE_SECRET_KEY", ""),
        env_prefix="LANGFLOW_LANGFUSE",
    )
    if langflow_key_warning:
        _emit(f"Warning: {langflow_key_warning}")

    bifrost_key = env.get("BIFROST_ENCRYPTION_KEY", "").strip()
    if bifrost_key and len(bifrost_key) < 32:
        _emit(
            "Warning: BIFROST_ENCRYPTION_KEY in .env is shorter than 32 characters; "
            'generate a 64-hex key with: python -c "import secrets; print(secrets.token_hex(32))"'
        )

    langfuse_base_url = env.get("LANGFUSE_BASE_URL", "").strip()
    if langfuse_base_url.startswith(("http://localhost", "http://127.0.0.1")):
        _emit(
            "Warning: LANGFUSE_BASE_URL in .env points to localhost; inside containers it must "
            "use internal DNS (http://langfuse-web:3000) or remain unset."
        )

    if environment == "public":
        if env.get("LANGFLOW_AUTO_LOGIN", "false").lower() != "false":
            _emit(
                "Warning: LANGFLOW_AUTO_LOGIN is set to true in .env; "
                "Langflow will be exposed without authentication in --environment public."
            )
        for lf_key in ("LANGFLOW_SUPERUSER", "LANGFLOW_SUPERUSER_PASSWORD", "LANGFLOW_SECRET_KEY"):
            if not env.get(lf_key, "").strip():
                _emit(
                    f"Warning: {lf_key} is empty in .env; configure it before exposing Langflow "
                    "in --environment public."
                )
        nextauth_url = env.get("NEXTAUTH_URL", "http://localhost:3000")
        if nextauth_url.startswith(("http://localhost", "http://127.0.0.1")):
            _emit(
                "Warning: NEXTAUTH_URL in .env still points to localhost; set it to your public "
                "Langfuse URL (e.g., https://langfuse.yourdomain.com) for --environment public."
            )
        elif not nextauth_url.startswith("https://"):
            _emit("Warning: NEXTAUTH_URL in .env should use https:// in --environment public.")
        hostnames_set = any(env.get(key) for key in PUBLIC_HOSTNAME_KEYS)
        email = env.get("LETSENCRYPT_EMAIL", "internal")
        if hostnames_set and (email == "internal" or "@" not in email):
            _emit(
                "Warning: LETSENCRYPT_EMAIL in .env is missing or set to 'internal'; "
                "Let's Encrypt / ZeroSSL requires a valid email address for public domains."
            )


# %% [markdown]
# ## 10. Supabase Repository & Scoped Env
#
# Manages sparse Supabase checkout, Windows LF normalization, and scoped `supabase/docker/.env` output.


# %% 10.1 _rmtree_remove_readonly
def _rmtree_remove_readonly(
    func: Callable[..., object],
    path: str,
    _exc: BaseException,
) -> None:
    """
    Clear read-only attributes (e.g. Windows ``.git/objects/pack/*``) and retry unlink.

    """

    Path(path).chmod(stat.S_IWRITE)
    func(path)


# %% 10.2 clone_supabase_repo
def clone_supabase_repo(update_supabase: bool = False, *, repo_root: Path | None = None) -> None:
    """
    Clone the Supabase repository using sparse checkout if not already present.

    Refuses to delete an incomplete ``supabase/`` directory if initialized Postgres
    data already exists under ``supabase/docker/volumes/db/data``. Only pulls
    upstream changes when ``--update-supabase`` is explicitly passed.

    Args:
        update_supabase: When ``True``, reset ``pooler.exs`` and run ``git pull``.
        repo_root: Optional repository root directory (defaults to ``REPO_ROOT``).

    """

    base = REPO_ROOT if repo_root is None else Path(repo_root).resolve()
    supabase_dir = base / "supabase"
    compose_path = supabase_dir / "docker" / "docker-compose.yml"
    db_data_dir = supabase_dir / "docker" / "volumes" / "db" / "data"

    if not compose_path.exists():
        if supabase_dir.exists():
            if db_data_dir.is_dir() and any(db_data_dir.iterdir()):
                _emit_error(
                    f"Error: {compose_path} is missing, but initialized Postgres data exists "
                    f"at {db_data_dir}. Refusing to delete supabase/; restore the checkout "
                    "manually to protect your database."
                )
                sys.exit(1)
            _emit("Incomplete Supabase checkout detected; cleaning up before re-cloning...")
            shutil.rmtree(supabase_dir, onexc=_rmtree_remove_readonly)

        _emit("Cloning the Supabase repository...")
        run_command(
            [
                "git",
                "clone",
                "--filter=blob:none",
                "--no-checkout",
                "https://github.com/supabase/supabase.git",
            ],
            cwd=base,
        )
        run_command(["git", "sparse-checkout", "init", "--cone"], cwd=supabase_dir)
        run_command(["git", "sparse-checkout", "set", "docker"], cwd=supabase_dir)
        run_command(["git", "checkout", "master"], cwd=supabase_dir)
    elif update_supabase:
        _emit("Updating Supabase repository (--update-supabase)...")
        pooler_rel = Path("docker") / "volumes" / "pooler" / "pooler.exs"
        run_command(["git", "checkout", "--", pooler_rel.as_posix()], cwd=supabase_dir, check=False)
        run_command(["git", "pull"], cwd=supabase_dir)
    else:
        _emit(
            "Supabase repository already exists (skipping git pull; pass --update-supabase to update)."
        )


# %% 10.3 fix_windows_line_endings
def fix_windows_line_endings() -> None:
    """
    Normalize CRLF line endings to LF in mounted Supabase config files on Windows.

    """

    if platform.system() != "Windows":
        return

    targets = (REPO_ROOT / "supabase" / "docker" / "volumes" / "pooler" / "pooler.exs",)
    for target_path in targets:
        if not target_path.exists():
            continue

        _emit(f"Fixing Windows line endings in {target_path}...")
        try:
            content = target_path.read_bytes()
            if b"\r\n" in content:
                target_path.write_bytes(content.replace(b"\r\n", b"\n"))
                _emit(f"Fixed line endings in {target_path}")
            else:
                _emit(f"{target_path} already uses LF line endings.")
        except OSError as exc:
            _emit(f"Warning: Could not fix line endings in {target_path}: {exc}")


# %% 10.4 check_supabase_env_sync
def check_supabase_env_sync(
    env_path: Path | str = ".env",
    supabase_example_path: Path | str = "supabase/docker/.env.example",
) -> list[str]:
    """
    Warn if ``supabase/docker/.env.example`` defines active keys missing from root ``.env``.

    Keys belonging exclusively to optional Supabase overrides (such as ``CERTBOT_EMAIL``,
    ``COMPOSE_FILE``, ``MINIO_ROOT_USER``, and ``PROXY_DOMAIN``) are ignored.

    Args:
        env_path: Path to the root ``.env`` file.
        supabase_example_path: Path to Supabase's upstream ``.env.example``.

    Returns:
        Sorted list of missing active key names.

    """

    root_env = Path(env_path)
    supa_example = Path(supabase_example_path)
    if not supa_example.exists() or not root_env.exists():
        return []

    root_keys = set(parse_env_file(root_env))
    supa_keys = set(parse_env_file(supa_example))
    missing = sorted(supa_keys - root_keys - OPTIONAL_SUPABASE_ONLY_KEYS)
    if missing:
        _emit(
            "Warning: The following keys in supabase/docker/.env.example are missing from .env: "
            + ", ".join(missing)
        )
    return missing


# %% 10.5 collect_supabase_compose_keys
def collect_supabase_compose_keys(supabase_docker_dir: Path) -> set[str]:
    """
    Collect all environment variable names referenced by Supabase Compose files.

    Args:
        supabase_docker_dir: Path to ``supabase/docker``.

    Returns:
        Set of variable names interpolated in base or optional Supabase Compose YAML files.

    """

    keys: set[str] = set()
    compose_files = sorted(supabase_docker_dir.glob("docker-compose*.yml"))
    for compose_file in compose_files:
        text = compose_file.read_text(encoding="utf-8")
        keys.update(COMPOSE_VAR_PATTERN.findall(text))
        keys.update(COMPOSE_BARE_ENV_PATTERN.findall(text))
    return keys


# %% 10.6 prepare_supabase_env
def prepare_supabase_env(
    env_path: Path | str = ".env",
    supabase_docker_dir: Path | str = "supabase/docker",
) -> list[str]:
    """
    Write a scoped ``supabase/docker/.env`` containing only Supabase-referenced keys.

    Avoids duplicating non-Supabase secrets (n8n, Neo4j, Langfuse, Bifrost) and
    personal comments into the gitignored Supabase checkout directory.

    Args:
        env_path: Path to the root ``.env`` file.
        supabase_docker_dir: Path to ``supabase/docker``.

    Returns:
        List of environment variable names written to ``supabase/docker/.env``.

    """

    target_dir = Path(supabase_docker_dir)
    if not target_dir.is_dir():
        _emit(f"Warning: {target_dir} directory not found; skipping Supabase .env generation.")
        return []

    root_env = Path(env_path)
    allowed_keys = collect_supabase_compose_keys(target_dir)
    supa_example = target_dir / ".env.example"
    if supa_example.exists():
        allowed_keys.update(parse_env_file(supa_example))
    allowed_keys -= OPTIONAL_SUPABASE_ONLY_KEYS

    lines_out = [
        "# Auto-generated by start_services.py (Supabase-scoped keys only).",
        "# Edit root .env instead; this file is regenerated on every start.",
    ]
    written_keys: list[str] = []

    with root_env.open(encoding="utf-8-sig") as handle:
        for raw_line in handle:
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key = stripped.split("=", 1)[0].strip()
            if key in allowed_keys:
                lines_out.append(raw_line.rstrip("\r\n"))
                written_keys.append(key)

    target_env = target_dir / ".env"
    _emit(f"Writing scoped Supabase env ({len(written_keys)} keys) to {target_env}...")
    temp_path = target_env.with_name(f".{target_env.name}.{os.getpid()}.tmp")
    try:
        temp_path.write_text("\n".join(lines_out) + "\n", encoding="utf-8", newline="\n")
        _chmod_owner_only(temp_path)
        temp_path.replace(target_env)
    finally:
        if temp_path.exists():
            with contextlib.suppress(OSError):
                temp_path.unlink()
    return written_keys


# %% [markdown]
# ## 11. Docker Compose Lifecycle
#
# Builds the Compose command prefix and handles pull, stop, and start passes.


# %% 11.1 _build_compose_base_cmd
def _build_compose_base_cmd(
    profile: str | None = None,
    environment: str | None = None,
    project_name: str | None = None,
) -> list[str]:
    """
    Build the common ``docker compose`` command prefix for the configured project.

    Args:
        profile: Hardware profile (``cpu``, ``gpu-nvidia``, ``gpu-amd``, or ``none``).
        environment: Deployment environment (``private`` or ``public``).
        project_name: Optional Compose project name override.

    Returns:
        Command list prefix starting with the Compose CLI and ``-p <project>``.

    """

    resolved_project = DEFAULT_PROJECT_NAME if project_name is None else project_name
    cmd = [*get_compose_cmd(), "-p", resolved_project]
    if profile and profile != "none":
        cmd.extend(["--profile", profile])
    cmd.extend(["-f", "docker-compose.yml"])
    if environment == "private":
        cmd.extend(["-f", "docker-compose.override.private.yml"])
    elif environment == "public":
        cmd.extend(["-f", "docker-compose.override.public.yml"])
    return cmd


# %% 11.2 pull_images
def pull_images(
    profile: str | None = None,
    environment: str | None = None,
    project_name: str | None = None,
) -> None:
    """
    Pull the latest container images for both local AI and included Supabase services.

    Args:
        profile: Hardware profile (``cpu``, ``gpu-nvidia``, ``gpu-amd``, or ``none``).
        environment: Deployment environment (``private`` or ``public``).
        project_name: Optional Compose project name override.

    """

    resolved_project = DEFAULT_PROJECT_NAME if project_name is None else project_name
    _emit(f"Pulling latest container images for project '{resolved_project}'...")
    cmd = [*_build_compose_base_cmd(profile, environment, resolved_project), "pull"]
    run_command(cmd, cwd=REPO_ROOT)


# %% 11.3 stop_existing_containers
def stop_existing_containers(
    profile: str | None = None,
    environment: str | None = None,
    project_name: str | None = None,
) -> None:
    """
    Stop and remove existing containers (including orphans) for the unified project.

    Args:
        profile: Hardware profile (``cpu``, ``gpu-nvidia``, ``gpu-amd``, or ``none``).
        environment: Deployment environment (``private`` or ``public``).
        project_name: Optional Compose project name override.

    """

    resolved_project = DEFAULT_PROJECT_NAME if project_name is None else project_name
    _emit(
        f"Stopping and removing existing containers for the unified project '{resolved_project}'..."
    )
    cmd = [
        *_build_compose_base_cmd(profile, environment, resolved_project),
        "down",
        "--remove-orphans",
    ]
    run_command(cmd, cwd=REPO_ROOT)


# %% 11.4 start_local_ai
def start_local_ai(
    profile: str | None = None,
    environment: str | None = None,
    project_name: str | None = None,
) -> None:
    """
    Start the unified Supabase and local AI stack in a single Compose pass.

    Compose enforces health-based ordering (``db`` -> Supabase/``n8n``, ``redis`` ->
    ``searxng``/Langfuse) and applies environment port overrides from the first
    moment containers bind.

    Args:
        profile: Hardware profile (``cpu``, ``gpu-nvidia``, ``gpu-amd``, or ``none``).
        environment: Deployment environment (``private`` or ``public``).
        project_name: Optional Compose project name override.

    """

    resolved_project = DEFAULT_PROJECT_NAME if project_name is None else project_name
    _emit(f"Starting unified '{resolved_project}' stack (Supabase + local AI services)...")
    cmd = [
        *_build_compose_base_cmd(profile, environment, resolved_project),
        "up",
        "-d",
        "--remove-orphans",
    ]
    run_command(cmd, cwd=REPO_ROOT)


# %% [markdown]
# ## 12. SearXNG Settings & Preflight Checks
#
# Generates SearXNG runtime settings, runs `--check` preflight validation, and refreshes state snapshot.


# %% 12.1 generate_searxng_secret_key
def generate_searxng_secret_key(
    check_only: bool = False,
    *,
    data_dir: Path | None = None,
    repo_root: Path | None = None,
) -> None:
    """
    Ensure runtime SearXNG ``settings.yml`` exists and replaces the placeholder secret key.

    Args:
        check_only: When ``True``, inspect state without creating or modifying files.
        data_dir: Optional resolved ``DATA_DIR`` root for runtime settings output.
        repo_root: Allowed repository root directory (defaults to ``REPO_ROOT``).

    """

    _emit("Checking SearXNG settings...")

    root = (REPO_ROOT if repo_root is None else Path(repo_root)).resolve()
    resolved_data_dir = (
        resolve_data_dir(root / ".env", repo_root=root) if data_dir is None else data_dir
    )
    settings_path = _resolve_allowed_file(
        searxng_runtime_settings_path(resolved_data_dir),
        repo_root=root,
        data_dir=resolved_data_dir,
    )
    settings_base_path = _resolve_repo_file(SEARXNG_BASE_CONFIG_PATH, repo_root=root)

    if not settings_base_path.exists():
        _emit(f"Warning: SearXNG base settings file not found at {settings_base_path}")
        return

    settings_label = _display_path(settings_path, repo_root=root)
    if not settings_path.exists():
        if check_only:
            _emit(
                f"SearXNG settings.yml not created yet (will be generated from {settings_base_path} on start)."
            )
            return
        _emit(f"SearXNG settings.yml not found. Creating from {settings_base_path}...")
        try:
            settings_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(settings_base_path, settings_path)
            _emit(f"Created {settings_label} from {SEARXNG_BASE_CONFIG_PATH.as_posix()}")
        except OSError as exc:
            _emit(f"Error creating settings.yml: {exc}")
            return
    else:
        _emit(f"SearXNG settings.yml already exists at {settings_label}")

    try:
        content = settings_path.read_text(encoding="utf-8")
        if "ultrasecretkey" in content:
            if check_only:
                _emit(
                    "SearXNG settings.yml still uses placeholder secret key (will be generated on start)."
                )
                return
            _emit("Generating SearXNG secret key...")
            random_key = secrets.token_hex(32)
            updated = content.replace("ultrasecretkey", random_key)
            settings_path.write_text(updated, encoding="utf-8", newline="\n")
            _emit("SearXNG secret key generated successfully.")
        else:
            _emit("SearXNG secret key is already configured.")
        if re.search(r"^\s*redis:\s*$", content, re.MULTILINE):
            _emit(
                f"Warning: {settings_label} still uses deprecated 'redis:' key; "
                f"update it to 'valkey:' (matching {SEARXNG_BASE_CONFIG_PATH.as_posix()})."
            )
    except OSError as exc:
        _emit(f"Error checking/generating SearXNG secret key: {exc}")


# %% 12.2 run_preflight_checks
def run_preflight_checks(environment: str = "private") -> None:
    """
    Validate prerequisites without cloning Supabase, modifying configs, or starting containers.

    Args:
        environment: Target deployment environment (``private`` or ``public``).

    """

    _emit("Running preflight prerequisite checks (--check)...")
    hard_error = False

    env_file = REPO_ROOT / ".env"
    validate_env_file(environment=environment, env_path=env_file)
    project_name = resolve_project_name(env_file, repo_root=REPO_ROOT)
    _emit(f"Compose project name: {project_name}")
    ensure_stack_control_token(env_file, repo_root=REPO_ROOT, read_only=True)
    data_dir = resolve_data_dir(env_file, repo_root=REPO_ROOT)
    ensure_data_directories(data_dir, check_only=True, repo_root=REPO_ROOT)
    check_supabase_env_sync(
        env_path=env_file,
        supabase_example_path=REPO_ROOT / "supabase" / "docker" / ".env.example",
    )
    bifrost_cfg = bifrost_runtime_config_path(data_dir)
    bifrost_label = _display_path(bifrost_cfg, repo_root=REPO_ROOT)
    ensure_bifrost_config(
        bifrost_cfg,
        REPO_ROOT / BIFROST_BASE_CONFIG_PATH,
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        check_only=True,
    )
    generate_searxng_secret_key(check_only=True, data_dir=data_dir, repo_root=REPO_ROOT)

    env = parse_env_file(env_file)
    bifrost_pub = env.get("BIFROST_LANGFUSE_PUBLIC_KEY", "").strip()
    bifrost_sec = env.get("BIFROST_LANGFUSE_SECRET_KEY", "").strip()
    bifrost_keys_valid = bool(bifrost_pub and bifrost_sec) and (
        validate_langfuse_key_pair(bifrost_pub, bifrost_sec) is None
    )
    otel_enabled = get_bifrost_otel_enabled(
        bifrost_cfg,
        repo_root=REPO_ROOT,
        data_dir=data_dir,
    )
    if otel_enabled is True and not bifrost_keys_valid:
        _emit(
            f"Warning: {bifrost_label} has otel.enabled=true, but valid "
            "BIFROST_LANGFUSE_PUBLIC_KEY and BIFROST_LANGFUSE_SECRET_KEY are not set in .env. "
            "Run 'python start_services.py --apply-langfuse' after updating .env."
        )
    elif otel_enabled is False and bifrost_keys_valid:
        _emit(
            "Warning: Valid BIFROST_LANGFUSE_PUBLIC_KEY and BIFROST_LANGFUSE_SECRET_KEY are set "
            f"in .env, but {bifrost_label} has otel.enabled=false. "
            "Run 'python start_services.py --apply-langfuse' to enable Bifrost OTel."
        )

    collector_url = get_bifrost_otel_collector_url(
        bifrost_cfg,
        repo_root=REPO_ROOT,
        data_dir=data_dir,
    )
    if collector_url and _normalize_langfuse_otel_collector_url(collector_url) != collector_url:
        _emit(
            f"Warning: {bifrost_label} has otel.config.collector_url missing '/v1/traces' "
            f"({collector_url}). Run 'python start_services.py --apply-langfuse' to fix it."
        )

    git_path = shutil.which("git")
    if git_path:
        _emit(f"Git found: {git_path}")
    else:
        _emit_error("Error: git CLI not found on PATH.")
        hard_error = True

    docker_path = shutil.which("docker")
    if docker_path:
        _emit(f"Docker CLI found: {docker_path}")
    else:
        _emit_error("Error: docker CLI not found on PATH.")
        hard_error = True

    compose_cmd = get_compose_cmd()
    try:
        compose_check = subprocess.run(
            [*compose_cmd, "version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        if compose_check.returncode == 0:
            _emit(f"Compose CLI ready ({' '.join(compose_cmd)}): {compose_check.stdout.strip()}")
        else:
            _emit_error(f"Error: Compose CLI unavailable ({' '.join(compose_cmd)}).")
            hard_error = True
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        _emit_error(f"Error: Compose CLI check failed ({' '.join(compose_cmd)}): {exc}")
        hard_error = True

    if docker_path:
        try:
            daemon_check = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=15,
            )
            if daemon_check.returncode == 0:
                _emit("Docker daemon is running and reachable.")
            else:
                _emit(
                    "Warning: Docker daemon is not running yet (start Docker Desktop before launching containers)."
                )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            _emit(f"Warning: Docker daemon check timed out or failed: {exc}")

    supabase_compose = REPO_ROOT / "supabase" / "docker" / "docker-compose.yml"
    if supabase_compose.exists():
        _emit(f"Supabase checkout present: {supabase_compose}")
    else:
        _emit("Supabase checkout not yet cloned (will be sparse-cloned on first start).")

    if hard_error:
        sys.exit(1)
    _emit("Preflight checks completed.")


# %% 12.3 refresh_optional_services_state
def refresh_optional_services_state(environment: str = "private") -> None:
    """
    Refresh or reconcile ``data/state/services-state.json`` without blocking bootstrap.

    In ``private`` mode, ``stack-control`` reconciles desired state on boot, so this
    only refreshes the snapshot. In ``public`` mode (no ``stack-control`` container),
    it passes ``--apply-desired`` so desired-off groups (such as ``comfyui``) stay stopped.

    Args:
        environment: Target deployment environment (``private`` or ``public``).

    """

    script_path = Path(__file__).resolve().parent / "manage_services.py"
    if not script_path.exists():
        return
    command = [sys.executable, str(script_path), "sync"]
    if environment == "public":
        command.append("--apply-desired")
    command.extend(["--updated-by", "start_services"])
    # Public mode runs sync --apply-desired sequentially across up to 17 containers
    # (15s stop grace each = 255s worst case, or two 90s health waits + stop).
    timeout_seconds = 300 if environment == "public" else 30
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=timeout_seconds,
        )
        if result.returncode == 0:
            action_label = "Applied" if environment == "public" else "Refreshed"
            _emit(f"{action_label} optional services state snapshot for dashboard.")
        else:
            detail = (result.stderr or result.stdout).strip()
            _emit(f"Warning: Could not refresh optional services state snapshot: {detail}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        _emit(f"Warning: Could not refresh optional services state snapshot: {exc}")


# %% [markdown]
# ## 13. CLI & Entrypoint
#
# Argument parser, main workflow dispatcher, and script execution guard.


# %% 13.1 build_parser
def build_parser() -> argparse.ArgumentParser:
    """
    Build the CLI argument parser for ``start_services.py``.

    Returns:
        Configured ``ArgumentParser`` instance.

    """

    parser = argparse.ArgumentParser(
        description="Start the local AI and Supabase services.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--profile",
        choices=list(VALID_PROFILES),
        default=None,
        help="Hardware profile override (defaults to STACK_PROFILE in .env; prompts if missing or mismatched)",
    )
    parser.add_argument(
        "--environment",
        choices=["private", "public"],
        default="private",
        help="Environment to use for Docker Compose",
    )
    parser.add_argument(
        "--update-supabase",
        action="store_true",
        help="Pull latest upstream changes in ./supabase when it already exists",
    )
    parser.add_argument(
        "--upgrade",
        action="store_true",
        help="Pull latest container images before restarting the stack",
    )
    parser.add_argument(
        "--init-env",
        action="store_true",
        help="Create .env from .env.example with fresh secrets and paired Supabase JWTs (refuses to overwrite existing .env or initialized data)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate .env, SearXNG settings, and host prerequisites without cloning or starting containers",
    )
    parser.add_argument(
        "--apply-langfuse",
        action="store_true",
        help="Validate raw Bifrost Langfuse v4 keys in .env, sync otel.enabled in runtime Bifrost config.json, and recreate only bifrost if running",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without modifying files or recreating containers (used with --apply-langfuse)",
    )
    return parser


# %% 13.2 main
def main(argv: list[str] | None = None) -> int:
    """
    Initialize ``.env``, run preflight checks, apply Langfuse config, or bootstrap ``localai``.

    Args:
        argv: Optional argument list; defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code (``0`` on success).

    """

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.dry_run and not args.apply_langfuse:
        _emit_error("Error: --dry-run is only supported together with --apply-langfuse.")
        return 1

    if args.init_env:
        init_env_file(
            template_path=REPO_ROOT / ".env.example",
            output_path=REPO_ROOT / ".env",
        )
        data_dir = resolve_data_dir(REPO_ROOT / ".env", repo_root=REPO_ROOT)
        ensure_data_directories(data_dir, check_only=False, repo_root=REPO_ROOT)
        if not args.check:
            next_profile = args.profile or "<cpu|gpu-nvidia|gpu-amd|none>"
            _emit(
                f"Next step: review optional settings in .env, then run "
                f"'python start_services.py --profile {next_profile} --check'."
            )
            return 0

    if args.apply_langfuse:
        env_file = REPO_ROOT / ".env"
        data_dir = resolve_data_dir(env_file, repo_root=REPO_ROOT)
        ensure_data_directories(data_dir, check_only=False, repo_root=REPO_ROOT)
        return apply_bifrost_langfuse_config(
            environment=args.environment,
            env_path=env_file,
            config_path=bifrost_runtime_config_path(data_dir),
            base_config_path=REPO_ROOT / BIFROST_BASE_CONFIG_PATH,
            recreate_container=True,
            strict=True,
            dry_run=args.dry_run,
            repo_root=REPO_ROOT,
            data_dir=data_dir,
        )

    env_file = REPO_ROOT / ".env"
    if args.check:
        resolved_profile, profile_source = resolve_and_sync_stack_profile(
            args.profile,
            env_path=env_file,
            read_only=True,
        )
        if resolved_profile:
            _emit(f"Stack profile: {resolved_profile} (source: {profile_source})")
        run_preflight_checks(environment=args.environment)
        return 0

    validate_env_file(environment=args.environment, env_path=env_file)
    project_name = resolve_project_name(env_file, repo_root=REPO_ROOT)
    _emit(f"Using Compose project name: {project_name}")
    ensure_stack_control_token(env_file, repo_root=REPO_ROOT, read_only=False)
    data_dir = resolve_data_dir(env_file, repo_root=REPO_ROOT)
    ensure_data_directories(data_dir, check_only=False, repo_root=REPO_ROOT)
    profile, profile_source = resolve_and_sync_stack_profile(
        args.profile,
        env_path=env_file,
        read_only=False,
    )
    _emit(f"Using stack profile: {profile} (source: {profile_source})")
    sync_status = apply_bifrost_langfuse_config(
        environment=args.environment,
        env_path=env_file,
        config_path=bifrost_runtime_config_path(data_dir),
        base_config_path=REPO_ROOT / BIFROST_BASE_CONFIG_PATH,
        recreate_container=False,
        strict=False,
        repo_root=REPO_ROOT,
        data_dir=data_dir,
    )
    if sync_status != 0:
        return sync_status
    clone_supabase_repo(update_supabase=args.update_supabase, repo_root=REPO_ROOT)
    fix_windows_line_endings()
    check_supabase_env_sync(
        env_path=env_file,
        supabase_example_path=REPO_ROOT / "supabase" / "docker" / ".env.example",
    )
    prepare_supabase_env(env_path=env_file, supabase_docker_dir=REPO_ROOT / "supabase" / "docker")
    generate_dashboard_config(
        environment=args.environment,
        env_path=env_file,
        output_path=dashboard_runtime_config_path(data_dir),
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        project_name=project_name,
    )

    generate_searxng_secret_key(data_dir=data_dir, repo_root=REPO_ROOT)

    if args.upgrade:
        pull_images(profile, args.environment, project_name)

    stop_existing_containers(profile, args.environment, project_name)
    start_local_ai(profile, args.environment, project_name)
    refresh_optional_services_state(environment=args.environment)

    env = parse_env_file(env_file)
    dashboard_host = env.get("DASHBOARD_HOSTNAME", "").strip()
    dashboard_port = env.get("DASHBOARD_PORT", "8090").strip() or "8090"
    if args.environment == "public" and dashboard_host:
        dashboard_url = (
            dashboard_host
            if dashboard_host.startswith(("http://", "https://"))
            else f"https://{dashboard_host}"
        )
    else:
        dashboard_url = f"http://localhost:{dashboard_port}"
    _emit(f"Dashboard available at: {dashboard_url}")
    return 0


# %% 13.3 Script Entrypoint
if __name__ == "__main__":
    raise SystemExit(main())
