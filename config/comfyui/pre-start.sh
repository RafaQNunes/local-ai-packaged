#!/usr/bin/env bash
# Idempotent pre-start hook for ComfyUI in MyHub (localai).
# Installs ComfyUI-MultiGPU into /root/ComfyUI/custom_nodes when enabled.

TARGET_DIR="/root/ComfyUI/custom_nodes/ComfyUI-MultiGPU"
REPO_URL="https://github.com/pollockjj/ComfyUI-MultiGPU.git"

install_multigpu="$(printf '%s' "${COMFYUI_INSTALL_MULTIGPU:-false}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
if [ "${install_multigpu}" = "true" ]; then
  if [ -d "${TARGET_DIR}/.git" ] || [ -f "${TARGET_DIR}/__init__.py" ]; then
    echo "[myhub-comfyui] ComfyUI-MultiGPU already installed at ${TARGET_DIR}; skipping."
  elif [ -d "${TARGET_DIR}" ] && [ -n "$(ls -A "${TARGET_DIR}" 2>/dev/null)" ]; then
    echo "[myhub-comfyui] Warning: ${TARGET_DIR} exists and is non-empty without .git or __init__.py; skipping clone to avoid overwriting files." >&2
  else
    rmdir "${TARGET_DIR}" 2>/dev/null || true
    mkdir -p "$(dirname "${TARGET_DIR}")"
    if command -v git >/dev/null 2>&1; then
      echo "[myhub-comfyui] Cloning ComfyUI-MultiGPU into ${TARGET_DIR}..."
      if ! GIT_TERMINAL_PROMPT=0 git clone --depth 1 "${REPO_URL}" "${TARGET_DIR}"; then
        echo "[myhub-comfyui] Warning: Failed to clone ComfyUI-MultiGPU (offline or network error). Continuing startup." >&2
        rm -rf "${TARGET_DIR}"
      fi
    else
      echo "[myhub-comfyui] Warning: git is not available; skipping ComfyUI-MultiGPU installation." >&2
    fi
  fi
fi
