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


def validate_env_file():
    """
    Ensure root .env exists before running Supabase or Docker Compose commands.

    """
    if not os.path.exists(".env"):
        print("Error: .env file not found in repository root.")
        print("Copy .env.example to .env and configure your secrets before starting services.")
        sys.exit(1)
    print("Found root .env file.")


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
        run_command([
            "git", "clone", "--filter=blob:none", "--no-checkout",
            "https://github.com/supabase/supabase.git",
        ])
        run_command(["git", "sparse-checkout", "init", "--cone"], cwd="supabase")
        run_command(["git", "sparse-checkout", "set", "docker"], cwd="supabase")
        run_command(["git", "checkout", "master"], cwd="supabase")
    elif update_supabase:
        print("Updating Supabase repository (--update-supabase)...")
        pooler_rel = os.path.join("docker", "volumes", "pooler", "pooler.exs")
        run_command(["git", "checkout", "--", pooler_rel], cwd="supabase", check=False)
        run_command(["git", "pull"], cwd="supabase")
    else:
        print("Supabase repository already exists (skipping git pull; pass --update-supabase to update).")


def fix_windows_line_endings():
    """
    Fix CRLF line endings in Supabase config files on Windows.

    """
    if platform.system() != "Windows":
        return

    pooler_path = os.path.join("supabase", "docker", "volumes", "pooler", "pooler.exs")
    if not os.path.exists(pooler_path):
        return

    print("Fixing Windows line endings in pooler.exs...")
    try:
        with open(pooler_path, "rb") as f:
            content = f.read()
        if b"\r\n" in content:
            content = content.replace(b"\r\n", b"\n")
            with open(pooler_path, "wb") as f:
                f.write(content)
            print("Fixed line endings in pooler.exs")
        else:
            print("pooler.exs already uses LF line endings.")
    except Exception as e:
        print(f"Warning: Could not fix line endings in pooler.exs: {e}")


def check_supabase_env_sync():
    """
    Warn if supabase/docker/.env.example defines active keys missing from root .env.

    """
    supa_example = os.path.join("supabase", "docker", ".env.example")
    if not os.path.exists(supa_example) or not os.path.exists(".env"):
        return

    def parse_keys(path):
        keys = set()
        with open(path, "r", encoding="utf-8") as f:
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


def generate_searxng_secret_key():
    """
    Ensure searxng/settings.yml exists and replace the placeholder secret key using Python secrets.

    """
    print("Checking SearXNG settings...")

    settings_path = os.path.join("searxng", "settings.yml")
    settings_base_path = os.path.join("searxng", "settings-base.yml")

    if not os.path.exists(settings_base_path):
        print(f"Warning: SearXNG base settings file not found at {settings_base_path}")
        return

    if not os.path.exists(settings_path):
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
        with open(settings_path, "r", encoding="utf-8") as f:
            content = f.read()

        if "ultrasecretkey" in content:
            print("Generating SearXNG secret key...")
            random_key = secrets.token_hex(32)
            updated = content.replace("ultrasecretkey", random_key)
            with open(settings_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(updated)
            print("SearXNG secret key generated successfully.")
        else:
            print("SearXNG secret key is already configured.")
    except Exception as e:
        print(f"Error generating SearXNG secret key: {e}")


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
        with open(docker_compose_path, "r", encoding="utf-8") as file:
            content = file.read()

        uwsgi_path = os.path.join("searxng", "uwsgi.ini")
        is_first_run = not os.path.exists(uwsgi_path)

        searxng_block_re = re.compile(
            r"(^  searxng:\r?\n(?:^(?!  [a-zA-Z0-9_-]+:).*\r?\n)*)",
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
            state = "first run (no searxng/uwsgi.ini)" if is_first_run else "initialized (searxng/uwsgi.ini present)"
            cap_state = "active" if active_cap_re.search(block) else ("commented" if commented_cap_re.search(block) else "custom")
            print(f"SearXNG state: {state}; cap_drop: {cap_state}.")
            return

        new_block = block
        if is_first_run and active_cap_re.search(block):
            print("First run detected for SearXNG (searxng/uwsgi.ini missing). Temporarily commenting out SearXNG 'cap_drop: - ALL'...")
            new_block = active_cap_re.sub(
                "    # cap_drop: # Temporarily commented out for SearXNG first run\n    #   - ALL",
                block,
                count=1,
            )
            print("Note: After the first run generates searxng/uwsgi.ini, re-running start_services.py will re-enable 'cap_drop'.")
        elif not is_first_run and commented_cap_re.search(block):
            print("SearXNG has been initialized (searxng/uwsgi.ini found). Re-enabling SearXNG 'cap_drop: - ALL'...")
            new_block = commented_cap_re.sub(
                "    cap_drop:\n      - ALL",
                block,
                count=1,
            )

        if new_block != block:
            modified_content = content[:match.start(1)] + new_block + content[match.end(1):]
            with open(docker_compose_path, "w", encoding="utf-8", newline="\n") as file:
                file.write(modified_content)
    except Exception as e:
        print(f"Error checking/modifying docker-compose.yml for SearXNG: {e}")


def run_preflight_checks():
    """
    Validate prerequisites without cloning Supabase or starting any containers.

    """
    print("Running preflight prerequisite checks (--check)...")
    hard_error = False

    validate_env_file()
    generate_searxng_secret_key()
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
            print("Warning: Docker daemon is not running yet (start Docker Desktop before launching containers).")

    supabase_compose = os.path.join("supabase", "docker", "docker-compose.yml")
    if os.path.exists(supabase_compose):
        print(f"Supabase checkout present: {supabase_compose}")
    else:
        print("Supabase checkout not yet cloned (will be sparse-cloned on first start).")

    if hard_error:
        sys.exit(1)
    print("Preflight checks completed.")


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
        run_preflight_checks()
        return

    validate_env_file()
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


if __name__ == "__main__":
    main()
