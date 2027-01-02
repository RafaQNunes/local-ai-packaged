#!/usr/bin/env bash
# Entrypoint wrapper for ComfyUI in MyHub (localai).
# - Forwards COMFYUI_CUDA_VISIBLE_DEVICES to CUDA_VISIBLE_DEVICES only when non-empty.
# - Appends MyHub extra_model_paths.yaml to CLI_ARGS if present and not already set.
# - Delegates startup to yanwk/comfyui-boot's standard entrypoint.

set -euo pipefail

raw_cuda="${COMFYUI_CUDA_VISIBLE_DEVICES:-}"
trimmed_cuda="$(printf '%s' "${raw_cuda}" | tr -d '[:space:]')"
if [ -n "${trimmed_cuda}" ]; then
  export CUDA_VISIBLE_DEVICES="${trimmed_cuda}"
else
  unset CUDA_VISIBLE_DEVICES || true
fi

EXTRA_MODEL_PATHS="/etc/myhub-comfyui/extra_model_paths.yaml"
if [ -f "${EXTRA_MODEL_PATHS}" ]; then
  case " ${CLI_ARGS:-} " in
    *" --extra-model-paths-config "*) ;;
    *" --extra-model-paths-config="*) ;;
    *)
      if [ -n "${CLI_ARGS:-}" ]; then
        CLI_ARGS="${CLI_ARGS} --extra-model-paths-config ${EXTRA_MODEL_PATHS}"
      else
        CLI_ARGS="--extra-model-paths-config ${EXTRA_MODEL_PATHS}"
      fi
      export CLI_ARGS
      ;;
  esac
fi

exec bash /runner-scripts/entrypoint.sh "$@"
