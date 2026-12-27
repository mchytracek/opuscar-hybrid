#!/usr/bin/env bash
# Startet comfy-mcp mit der ComfyUI-Adresse dieses Repos (für .mcp.json)
set -euo pipefail
cd "$(dirname "$0")/.."
url=$(python3 tools/_common.py comfy-url 2>/dev/null || echo "http://127.0.0.1:8188")
if [[ "$url" != "http://127.0.0.1:8188" ]]; then export COMFYUI_URL="$url" COMFY_LOCAL_URL="$url"; fi
exec comfy-mcp "$@"
