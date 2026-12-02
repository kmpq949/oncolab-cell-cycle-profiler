#!/usr/bin/env bash
set -euo pipefail

export ONCOLAB_HOST="${ONCOLAB_HOST:-127.0.0.1}"
export ONCOLAB_PORT="${ONCOLAB_PORT:-8000}"

echo "Starting OncoLab Studio — Cell Cycle & Apoptosis Profiler v0.1.0 on http://${ONCOLAB_HOST}:${ONCOLAB_PORT}"
exec uv run python -m backend.api.main
