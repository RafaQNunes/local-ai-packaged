#!/usr/bin/env python3
"""
start_services.py

This script starts the Supabase stack first, waits for it to initialize, and then starts
the local AI stack. Both stacks use the same Docker Compose project name ("localai")
so they appear together in Docker Desktop.

"""

import argparse
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import time


def run_command(cmd, cwd=None, check=True):
    """
    Run a shell command and print it.

    """
    print("Running:", " ".join(cmd))
    return subprocess.run(cmd, cwd=cwd, check=check)


def get_compose_cmd():
    """
    Detect whether `docker compose` (plugin) or standalone `docker-compose` is available.

    """
    try:
        res = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return ["docker", "compose"]
    except FileNotFoundError:
        pass

    if shutil.which("docker-compose"):
        return ["docker-compose"]

    return ["docker", "compose"]


def parse_env_file(path=".env"):
    """
    Parse KEY=VALUE pairs from an env file (stripping surrounding quotes).

    """
    values = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
                v = v[1:-1]
            values[k] = v
    return values


def validate_env_file(environment="private"):
    """
    Ensure root .env exists and validate critical secret/config formats before starting containers.

    """
    if not os.path.exists(".env"):
        print("Error: .env file not found in repository root.")
        print("Copy .env.example to .env and configure your secrets before starting services.")
        sys.exit(1)
    print("Found root .env file.")

    env = parse_env_file(".env")

    encryption_key = env.get("ENCRYPTION_KEY", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", encryption_key):
        print(
            "Error: ENCRYPTION_KEY in .env must be a 64-character hex string (32 bytes).\n"
            'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
        )
        sys.exit(1)

    pg_password = env.get("POSTGRES_PASSWORD", "")
    bad_chars = [c for c in "@%:/" if c in pg_password]
    if bad_chars:
        print(
            f"Error: POSTGRES_PASSWORD in .env contains unsupported URI characters ({', '.join(bad_chars)}). "
            "Remove @, %, :, and / to avoid breaking DATABASE_URL parsing across Langfuse, Supavisor, and n8n."
        )
        sys.exit(1)

    litellm_master_key = env.get("LITELLM_MASTER_KEY", "")
    if (
        not litellm_master_key
        or not litellm_master_key.startswith("sk-")
        or "change-me" in litellm_master_key.lower()
    ):
        print(
            "Error: LITELLM_MASTER_KEY in .env must be set, start with 'sk-', and not use a placeholder value.\n"
            "Generate one with: python -c \"import secrets; print('sk-' + secrets.token_hex(32))\""
        )
        sys.exit(1)

    litellm_salt_key = env.get("LITELLM_SALT_KEY", "")
    if (
        not litellm_salt_key
        or len(litellm_salt_key) < 32
        or "change-me" in litellm_salt_key.lower()
    ):
        print(
            "Error: LITELLM_SALT_KEY in .env must be set, at least 32 characters long, and not use a placeholder value.\n"
            "Generate one with: python -c \"import secrets; print('sk-' + secrets.token_hex(32))\""
        )
        sys.exit(1)

    litellm_db_password = env.get("LITELLM_DB_PASSWORD", "")
    if not litellm_db_password or "change-me" in litellm_db_password.lower():
        print("Error: LITELLM_DB_PASSWORD in .env must be set and not use a placeholder value.")
        sys.exit(1)
    litellm_bad_chars = [c for c in "@%:/" if c in litellm_db_password]
    if litellm_bad_chars:
        print(
            f"Error: LITELLM_DB_PASSWORD in .env contains unsupported URI characters ({', '.join(litellm_bad_chars)}). "
            "Remove @, %, :, and / to avoid breaking LiteLLM DATABASE_URL parsing."
        )
        sys.exit(1)

    litellm_master_key = env.get("LITELLM_MASTER_KEY", "")
    if (
        not litellm_master_key
        or not litellm_master_key.startswith("sk-")
        or "change-me" in litellm_master_key.lower()
    ):
        print(
            "Error: LITELLM_MASTER_KEY in .env must be set, start with 'sk-', and not use a placeholder value.\n"
            'Generate one with: python -c "import secrets; print(\'sk-\' + secrets.token_hex(32))"'
        )
        sys.exit(1)

    litellm_salt_key = env.get("LITELLM_SALT_KEY", "")
    if (
        not litellm_salt_key
        or len(litellm_salt_key) < 32
        or "change-me" in litellm_salt_key.lower()
    ):
        print(
            "Error: LITELLM_SALT_KEY in .env must be set, at least 32 characters long, and not use a placeholder value.\n"
            'Generate one with: python -c "import secrets; print(\'sk-\' + secrets.token_hex(32))"'
        )
        sys.exit(1)

    litellm_db_password = env.get("LITELLM_DB_PASSWORD", "")
    if not litellm_db_password or "change-me" in litellm_db_password.lower():
        print(
            "Error: LITELLM_DB_PASSWORD in .env must be set and not use a placeholder value."
        )
        sys.exit(1)
    litellm_bad_chars = [c for c in "@%:/" if c in litellm_db_password]
    if litellm_bad_chars:
        print(
            f"Error: LITELLM_DB_PASSWORD in .env contains unsupported URI characters ({', '.join(litellm_bad_chars)}). "
            "Remove @, %, :, and / to avoid breaking LiteLLM DATABASE_URL parsing."
        )
        sys.exit(1)

    if environment == "public":
        if env.get("LANGFLOW_AUTO_LOGIN", "true").lower() != "false":
            print(
                "Warning: LANGFLOW_AUTO_LOGIN is not set to 'false' in .env; "
                "Langflow will be exposed without authentication in --environment public."
            )
        nextauth_url = env.get("NEXTAUTH_URL", "http://localhost:3000")
        if nextauth_url.startswith("http://localhost"):
            print(
                "Warning: NEXTAUTH_URL in .env still points to localhost; "
                "set it to your public Langfuse URL (e.g., https://langfuse.yourdomain.com) for --environment public."
            )
        litellm_host = env.get("LITELLM_HOSTNAME", "").strip()
        litellm_ui_password = env.get("LITELLM_UI_PASSWORD", "").strip()
        if litellm_host and (not litellm_ui_password or "change-me" in litellm_ui_password.lower()):
            print(
                "Warning: LITELLM_HOSTNAME is set in .env, but LITELLM_UI_PASSWORD is missing or still uses a placeholder; "
                "set a strong LITELLM_UI_PASSWORD before exposing LiteLLM publicly."
            )
        litellm_host = env.get("LITELLM_HOSTNAME", "").strip()
        litellm_ui_password = env.get("LITELLM_UI_PASSWORD", "").strip()
        if litellm_host and (
            not litellm_ui_password or "change-me" in litellm_ui_password.lower()
        ):
            print(
                "Warning: LITELLM_HOSTNAME is set in .env, but LITELLM_UI_PASSWORD is missing or still uses a placeholder; "
                "set a strong LITELLM_UI_PASSWORD before exposing LiteLLM publicly."
            )
        hostnames_set = any(
            env.get(k)
            for k in (
                "DASHBOARD_HOSTNAME",
                "N8N_HOSTNAME",
                "WEBUI_HOSTNAME",
                "LANGFLOW_HOSTNAME",
                "SUPABASE_HOSTNAME",
                "LANGFUSE_HOSTNAME",
                "NEO4J_HOSTNAME",
                "LITELLM_HOSTNAME",
            )
        )
        email = env.get("LETSENCRYPT_EMAIL", "internal")
        if hostnames_set and (email == "internal" or "@" not in email):
            print(
                "Warning: LETSENCRYPT_EMAIL in .env is missing or set to 'internal'; "
                "Let's Encrypt / ZeroSSL requires a valid email address for public domains."
            )


def clone_supabase_repo(update_supabase=False):
    """
    Clone the Supabase repository using sparse checkout if not already present.
    Only pulls upstream changes when --update-supabase is explicitly passed.

    """
    compose_path = os.path.join("supabase", "docker", "docker-compose.yml")

    if not os.path.exists(compose_path):
        if os.path.exists("supabase"):
            print("Incomplete Supabase checkout detected; cleaning up before re-cloning...")
            shutil.rmtree("supabase")

        print("Cloning the Supabase repository...")
        run_command(
            [
                "git",
                "clone",
                "--filter=blob:none",
                "--no-checkout",
                "https://github.com/supabase/supabase.git",
            ]
        )
        run_command(["git", "sparse-checkout", "init", "--cone"], cwd="supabase")
        run_command(["git", "sparse-checkout", "set", "docker"], cwd="supabase")
        run_command(["git", "checkout", "master"], cwd="supabase")
    elif update_supabase:
        print("Updating Supabase repository (--update-supabase)...")
        pooler_rel = os.path.join("docker", "volumes", "pooler", "pooler.exs")
        run_command(["git", "checkout", "--", pooler_rel], cwd="supabase", check=False)
        run_command(["git", "pull"], cwd="supabase")
    else:
        print(
            "Supabase repository already exists (skipping git pull; pass --update-supabase to update)."
        )


def fix_windows_line_endings():
    """
    Fix CRLF line endings in mounted shell and Supabase config files on Windows.

    """
    if platform.system() != "Windows":
        return

    targets = [
        os.path.join("supabase", "docker", "volumes", "pooler", "pooler.exs"),
        os.path.join("litellm", "init-db.sh"),
    ]
    for target_path in targets:
        if not os.path.exists(target_path):
            continue

        print(f"Fixing Windows line endings in {target_path}...")
        try:
            with open(target_path, "rb") as f:
                content = f.read()
            if b"\r\n" in content:
                content = content.replace(b"\r\n", b"\n")
                with open(target_path, "wb") as f:
                    f.write(content)
                print(f"Fixed line endings in {target_path}")
            else:
                print(f"{target_path} already uses LF line endings.")
        except Exception as e:
            print(f"Warning: Could not fix line endings in {target_path}: {e}")


def check_supabase_env_sync():
    """
    Warn if supabase/docker/.env.example defines active keys missing from root .env.

    """
    supa_example = os.path.join("supabase", "docker", ".env.example")
    if not os.path.exists(supa_example) or not os.path.exists(".env"):
        return

    def parse_keys(path):
        keys = set()
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    keys.add(s.split("=", 1)[0].strip())
        return keys

    root_keys = parse_keys(".env")
    supa_keys = parse_keys(supa_example)
    missing = sorted(supa_keys - root_keys)
    if missing:
        print(
            "Warning: The following keys in supabase/docker/.env.example are missing from .env: "
            + ", ".join(missing)
        )


def prepare_supabase_env():
    """
    Copy .env to .env in supabase/docker.

    """
    supabase_docker_dir = os.path.join("supabase", "docker")
    if not os.path.isdir(supabase_docker_dir):
        print(f"Warning: {supabase_docker_dir} directory not found; skipping Supabase .env copy.")
        return

    env_path = os.path.join(supabase_docker_dir, ".env")
    env_example_path = ".env"
    print("Copying .env in root to .env in supabase/docker...")
    shutil.copyfile(env_example_path, env_path)


def pull_images(profile=None, environment=None):
    """
    Pull the latest container images for both local AI and included Supabase services.

    """
    print("Pulling latest container images for project 'localai'...")
    cmd = [*get_compose_cmd(), "-p", "localai"]
    if profile and profile != "none":
        cmd.extend(["--profile", profile])
    cmd.extend(["-f", "docker-compose.yml"])
    if environment == "private":
        cmd.extend(["-f", "docker-compose.override.private.yml"])
    elif environment == "public":
        cmd.extend(["-f", "docker-compose.override.public.yml"])
    cmd.append("pull")
    run_command(cmd)


def stop_existing_containers(profile=None, environment=None):
    """
    Stop existing containers for the unified project 'localai'.

    """
    print("Stopping and removing existing containers for the unified project 'localai'...")
    cmd = [*get_compose_cmd(), "-p", "localai"]
    if profile and profile != "none":
        cmd.extend(["--profile", profile])
    cmd.extend(["-f", "docker-compose.yml"])
    if environment == "private":
        cmd.extend(["-f", "docker-compose.override.private.yml"])
    elif environment == "public":
        cmd.extend(["-f", "docker-compose.override.public.yml"])
    cmd.append("down")
    run_command(cmd)


def start_supabase(environment=None):
    """
    Start the Supabase services (using its compose file).

    """
    print("Starting Supabase services...")
    cmd = [*get_compose_cmd(), "-p", "localai", "-f", "supabase/docker/docker-compose.yml"]
    if environment and environment == "public":
        cmd.extend(["-f", "docker-compose.override.public.supabase.yml"])
    cmd.extend(["up", "-d"])
    run_command(cmd)


def start_local_ai(profile=None, environment=None):
    """
    Start the local AI services (using its compose file).

    """
    print("Starting local AI services...")
    cmd = [*get_compose_cmd(), "-p", "localai"]
    if profile and profile != "none":
        cmd.extend(["--profile", profile])
    cmd.extend(["-f", "docker-compose.yml"])
    if environment and environment == "private":
        cmd.extend(["-f", "docker-compose.override.private.yml"])
    if environment and environment == "public":
        cmd.extend(["-f", "docker-compose.override.public.yml"])
    cmd.extend(["up", "-d"])
    run_command(cmd)


def generate_searxng_secret_key(check_only=False):
    """
    Ensure searxng/settings.yml exists and replace the placeholder secret key using Python secrets.
    When check_only=True, only inspects state without modifying files.

    """
    print("Checking SearXNG settings...")

    settings_path = os.path.join("searxng", "settings.yml")
    settings_base_path = os.path.join("searxng", "settings-base.yml")

    if not os.path.exists(settings_base_path):
        print(f"Warning: SearXNG base settings file not found at {settings_base_path}")
        return

    if not os.path.exists(settings_path):
        if check_only:
            print(
                f"SearXNG settings.yml not created yet (will be generated from {settings_base_path} on start)."
            )
            return
        print(f"SearXNG settings.yml not found. Creating from {settings_base_path}...")
        try:
            shutil.copyfile(settings_base_path, settings_path)
            print(f"Created {settings_path} from {settings_base_path}")
        except Exception as e:
            print(f"Error creating settings.yml: {e}")
            return
    else:
        print(f"SearXNG settings.yml already exists at {settings_path}")

    try:
        with open(settings_path, encoding="utf-8") as f:
            content = f.read()

        if "ultrasecretkey" in content:
            if check_only:
                print(
                    "SearXNG settings.yml still uses placeholder secret key (will be generated on start)."
                )
                return
            print("Generating SearXNG secret key...")
            random_key = secrets.token_hex(32)
            updated = content.replace("ultrasecretkey", random_key)
            with open(settings_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(updated)
            print("SearXNG secret key generated successfully.")
        else:
            print("SearXNG secret key is already configured.")
    except Exception as e:
        print(f"Error checking/generating SearXNG secret key: {e}")


def check_and_fix_docker_compose_for_searxng(check_only=False):
    """
    Check and toggle SearXNG's cap_drop directive in docker-compose.yml based on
    whether searxng/uwsgi.ini has been generated yet.

    """
    docker_compose_path = "docker-compose.yml"
    if not os.path.exists(docker_compose_path):
        print(f"Warning: Docker Compose file not found at {docker_compose_path}")
        return

    try:
        with open(docker_compose_path, "rb") as raw_file:
            raw_bytes = raw_file.read()
        line_sep = "\r\n" if b"\r\n" in raw_bytes else "\n"
        content = raw_bytes.decode("utf-8")

        uwsgi_path = os.path.join("searxng", "uwsgi.ini")
        is_first_run = not os.path.exists(uwsgi_path)

        searxng_block_re = re.compile(
            r"(^  searxng:\r?\n(?:^(?!  [a-zA-Z0-9_-]+:).*(?:\r?\n|$))*)",
            re.MULTILINE,
        )
        match = searxng_block_re.search(content)
        if not match:
            print("Warning: Could not locate searxng service block in docker-compose.yml.")
            return

        block = match.group(1)
        active_cap_re = re.compile(r"^    cap_drop:\r?\n      - ALL", re.MULTILINE)
        commented_cap_re = re.compile(
            r"^    # cap_drop: # Temporarily commented out for SearXNG first run\r?\n    #   - ALL",
            re.MULTILINE,
        )

        if check_only:
            state = (
                "first run (no searxng/uwsgi.ini)"
                if is_first_run
                else "initialized (searxng/uwsgi.ini present)"
            )
            cap_state = (
                "active"
                if active_cap_re.search(block)
                else ("commented" if commented_cap_re.search(block) else "custom")
            )
            print(f"SearXNG state: {state}; cap_drop: {cap_state}.")
            return

        new_block = block
        if is_first_run and active_cap_re.search(block):
            print(
                "First run detected for SearXNG (searxng/uwsgi.ini missing). Temporarily commenting out SearXNG 'cap_drop: - ALL'..."
            )
            new_block = active_cap_re.sub(
                f"    # cap_drop: # Temporarily commented out for SearXNG first run{line_sep}    #   - ALL",
                block,
                count=1,
            )
            print(
                "Note: After the first run generates searxng/uwsgi.ini, re-running start_services.py will re-enable 'cap_drop'."
            )
        elif not is_first_run and commented_cap_re.search(block):
            print(
                "SearXNG has been initialized (searxng/uwsgi.ini found). Re-enabling SearXNG 'cap_drop: - ALL'..."
            )
            new_block = commented_cap_re.sub(
                f"    cap_drop:{line_sep}      - ALL",
                block,
                count=1,
            )

        if new_block != block:
            modified_content = content[: match.start(1)] + new_block + content[match.end(1) :]
            with open(docker_compose_path, "wb") as file:
                file.write(modified_content.encode("utf-8"))
    except Exception as e:
        print(f"Error checking/modifying docker-compose.yml for SearXNG: {e}")


def run_preflight_checks(environment="private"):
    """
    Validate prerequisites without cloning Supabase, modifying configs, or starting any containers.

    """
    print("Running preflight prerequisite checks (--check)...")
    hard_error = False

    validate_env_file(environment=environment)
    check_supabase_env_sync()
    generate_searxng_secret_key(check_only=True)
    check_and_fix_docker_compose_for_searxng(check_only=True)

    git_path = shutil.which("git")
    if git_path:
        print(f"Git found: {git_path}")
    else:
        print("Error: git CLI not found on PATH.")
        hard_error = True

    docker_path = shutil.which("docker")
    if docker_path:
        print(f"Docker CLI found: {docker_path}")
    else:
        print("Error: docker CLI not found on PATH.")
        hard_error = True

    compose_cmd = get_compose_cmd()
    compose_check = subprocess.run(
        [*compose_cmd, "version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if compose_check.returncode == 0:
        print(f"Compose CLI ready ({' '.join(compose_cmd)}): {compose_check.stdout.strip()}")
    else:
        print(f"Error: Compose CLI unavailable ({' '.join(compose_cmd)}).")
        hard_error = True

    if docker_path:
        daemon_check = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            check=False,
        )
        if daemon_check.returncode == 0:
            print("Docker daemon is running and reachable.")
        else:
            print(
                "Warning: Docker daemon is not running yet (start Docker Desktop before launching containers)."
            )

    supabase_compose = os.path.join("supabase", "docker", "docker-compose.yml")
    if os.path.exists(supabase_compose):
        print(f"Supabase checkout present: {supabase_compose}")
    else:
        print("Supabase checkout not yet cloned (will be sparse-cloned on first start).")

    if hard_error:
        sys.exit(1)
    print("Preflight checks completed.")


def refresh_optional_services_state():
    """
    Refresh dashboard/state/services-state.json (read-only Docker inspect) without
    starting, stopping, or failing the main bootstrap sequence.

    """
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "manage_services.py")
    if not os.path.exists(script_path):
        return
    try:
        result = subprocess.run(
            [sys.executable, script_path, "sync", "--updated-by", "start_services"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=30,
        )
        if result.returncode == 0:
            print("Refreshed optional services state snapshot for dashboard.")
        else:
            detail = (result.stderr or result.stdout).strip()
            print(f"Warning: Could not refresh optional services state snapshot: {detail}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Warning: Could not refresh optional services state snapshot: {exc}")


def main():
    parser = argparse.ArgumentParser(description="Start the local AI and Supabase services.")
    parser.add_argument(
        "--profile",
        choices=["cpu", "gpu-nvidia", "gpu-amd", "none"],
        default="cpu",
        help="Profile to use for Docker Compose (default: cpu)",
    )
    parser.add_argument(
        "--environment",
        choices=["private", "public"],
        default="private",
        help="Environment to use for Docker Compose (default: private)",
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
        "--check",
        action="store_true",
        help="Validate .env, SearXNG settings, and host prerequisites without cloning or starting containers",
    )
    args = parser.parse_args()

    if args.check:
        run_preflight_checks(environment=args.environment)
        return

    validate_env_file(environment=args.environment)
    clone_supabase_repo(update_supabase=args.update_supabase)
    fix_windows_line_endings()
    check_supabase_env_sync()
    prepare_supabase_env()

    # Generate SearXNG secret key and check docker-compose.yml
    generate_searxng_secret_key()
    check_and_fix_docker_compose_for_searxng(check_only=False)

    if args.upgrade:
        pull_images(args.profile, args.environment)

    stop_existing_containers(args.profile, args.environment)

    # Start Supabase first
    start_supabase(args.environment)

    # Give Supabase some time to initialize
    print("Waiting for Supabase to initialize...")
    time.sleep(10)

    # Then start the local AI services
    start_local_ai(args.profile, args.environment)

    # Read-only snapshot refresh for dashboard optional-services state (never blocks boot)
    refresh_optional_services_state()

    env = parse_env_file(".env")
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
    print(f"Dashboard available at: {dashboard_url}")


if __name__ == "__main__":
    main()
